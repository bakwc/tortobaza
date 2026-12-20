from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderItem, ResolvedGoogleAddress, ResolvedYandexAddress
from delivery.models import CourierDevice, CourierLocation, DeliveryTask
from delivery.tasks import assign_order, sync_order
from delivery.tests.helpers import make_courier, make_order
from menu.models import TechCard

_TB = ZoneInfo("Asia/Tbilisi")


class CourierApiTests(TestCase):
    def setUp(self):
        self.send_patcher = patch("delivery.tasks.send_to_user")
        self.send_patcher.start()
        self.addCleanup(self.send_patcher.stop)
        self.client = APIClient()
        self.manager = User.objects.create_user(username="manager", password="password")
        self.courier = make_courier("courier")
        self.other = make_courier("other")
        self.order = make_order(status=CrmOrder.STATUS_CLIENT_APPROVED)
        self.task = assign_order(self.order.pk, self.courier.id, self.manager)

    def _login(self, username: str) -> str:
        response = self.client.post(
            "/api/delivery/courier/login/",
            {"username": username, "password": "password"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["token"]

    def _auth(self, token: str) -> None:
        self.client.credentials(HTTP_AUTHORIZATION=f"Courier {token}")

    def test_login_rejects_non_courier(self):
        User.objects.create_user(username="cook", password="password")
        response = self.client.post(
            "/api/delivery/courier/login/",
            {"username": "cook", "password": "password"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_lists_only_own_tasks(self):
        token = self._login("courier")
        self._auth(token)
        response = self.client.get("/api/delivery/courier/tasks/", {"date": "2026-10-24"})
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.json()["tasks"]]
        self.assertEqual(ids, [self.task.id])
        payload = response.json()["tasks"][0]
        self.assertEqual(payload["order_id"], self.order.id)
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["total_price"], "120.00")
        self.assertNotIn("weight", payload)
        self.assertNotIn("filling", payload)
        self.assertEqual(payload["nickname"], "")
        self.assertFalse(payload["is_gift"])
        self.assertEqual(payload["phones"], [])
        self.assertIsNone(payload["map_url"])
        self.assertIsNone(payload["yandex_map_url"])
        self.assertIsNone(payload["delivery_duration_seconds"])
        self.assertEqual(payload["time_start"], "13:00:00")
        self.assertEqual(payload["time_end"], "14:00:00")
        self.assertNotIn("deliver_by", payload)
        other_token = self._login("other")
        self._auth(other_token)
        foreign = self.client.post(f"/api/delivery/courier/tasks/{self.task.id}/in_delivery/")
        self.assertEqual(foreign.status_code, 404)

    def test_status_transitions_and_repeat_sync(self):
        token = self._login("courier")
        self._auth(token)
        waiting = self.client.post(f"/api/delivery/courier/tasks/{self.task.id}/delivered/")
        self.assertEqual(waiting.status_code, 400)
        moved = self.client.post(f"/api/delivery/courier/tasks/{self.task.id}/in_delivery/")
        self.assertEqual(moved.status_code, 200)
        self.order.refresh_from_db()
        self.task.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_IN_DELIVERY)
        self.assertEqual(self.task.status, DeliveryTask.STATUS_IN_DELIVERY)
        again = self.client.post(f"/api/delivery/courier/tasks/{self.task.id}/in_delivery/")
        self.assertEqual(again.status_code, 400)
        delivered = self.client.post(f"/api/delivery/courier/tasks/{self.task.id}/delivered/")
        self.assertEqual(delivered.status_code, 200)
        self.order.refresh_from_db()
        self.task.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_DELIVERED)
        self.assertEqual(self.task.status, DeliveryTask.STATUS_DELIVERED)
        event = CrmOrderEvent.objects.filter(order=self.order, source=CrmOrderEvent.SOURCE_COURIER).latest("id")
        self.assertEqual(event.actor_id, self.courier.id)
        before_status = self.order.status
        before_hash = self.task.synced_hash
        sync_order(self.order.pk)
        self.order.refresh_from_db()
        self.task.refresh_from_db()
        self.assertEqual(self.order.status, before_status)
        self.assertEqual(self.task.synced_hash, before_hash)

    def test_payment_marks_order_paid(self):
        token = self._login("courier")
        self._auth(token)
        response = self.client.post(
            f"/api/delivery/courier/tasks/{self.task.id}/payment/",
            {"payment_type": "cash"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertTrue(self.order.is_paid)
        self.assertEqual(self.order.payment_type, CrmOrder.PAYMENT_CASH)

    def test_locations_merge_within_twenty_seconds(self):
        token = self._login("courier")
        self._auth(token)
        start = datetime(2026, 10, 24, 12, 0, tzinfo=_TB)
        response = self.client.post(
            "/api/delivery/courier/locations/",
            {
                "points": [
                    {
                        "lat": "41.620000",
                        "lng": "41.610000",
                        "accuracy_meters": 5,
                        "recorded_at": start.isoformat(),
                    },
                    {
                        "lat": "41.621000",
                        "lng": "41.611000",
                        "accuracy_meters": 4,
                        "recorded_at": (start + timedelta(seconds=10)).isoformat(),
                    },
                    {
                        "lat": "41.622000",
                        "lng": "41.612000",
                        "accuracy_meters": 3,
                        "recorded_at": (start + timedelta(seconds=40)).isoformat(),
                    },
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 204)
        points = list(CourierLocation.objects.filter(user=self.courier).order_by("recorded_at"))
        self.assertEqual(len(points), 2)
        self.assertEqual(str(points[0].lat), "41.621000")
        self.assertEqual(str(points[1].lat), "41.622000")

    def test_lists_item_names_without_prices(self):
        cake = TechCard.objects.create(name="Honey cake", kind=TechCard.KIND_PIECE, basis_quantity=1)
        CrmOrderItem.objects.create(
            order=self.order,
            tech_card=cake,
            quantity=2,
            price=Decimal("80.00"),
            position=0,
        )
        CrmOrderItem.objects.create(
            order=self.order,
            tech_card=None,
            quantity=1,
            price=None,
            position=1,
        )
        token = self._login("courier")
        self._auth(token)
        response = self.client.get("/api/delivery/courier/tasks/", {"date": "2026-10-24"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()["tasks"][0]
        self.assertEqual(
            payload["items"],
            [
                {"name": "2 × Honey cake"},
                {"name": ""},
            ],
        )
        self.assertEqual(payload["total_price"], "120.00")
        self.assertNotIn("cake_price", payload)
        self.assertNotIn("delivery_price", payload)

    def test_lists_recipient_sender_phones_and_map_urls(self):
        self.order.contact = "Анна +995555111222"
        self.order.nickname = "555333444"
        self.order.is_gift = True
        self.order.save()
        ResolvedGoogleAddress.objects.create(
            address="Rustaveli 1",
            google_url="https://maps.google.com/example",
        )
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.ru/maps/example",
        )
        token = self._login("courier")
        self._auth(token)
        response = self.client.get("/api/delivery/courier/tasks/", {"date": "2026-10-24"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()["tasks"][0]
        self.assertEqual(payload["contact"], "Анна +995555111222")
        self.assertEqual(payload["nickname"], "555333444")
        self.assertTrue(payload["is_gift"])
        self.assertEqual(
            payload["phones"],
            [
                {
                    "e164": "+995555111222",
                    "tel": "tel:+995555111222",
                    "whatsapp": "https://wa.me/995555111222",
                    "telegram": "https://t.me/+995555111222",
                    "party": "recipient",
                },
                {
                    "e164": "+995555333444",
                    "tel": "tel:+995555333444",
                    "whatsapp": "https://wa.me/995555333444",
                    "telegram": "https://t.me/+995555333444",
                    "party": "sender",
                },
            ],
        )
        self.assertEqual(payload["map_url"], "https://maps.google.com/example")
        self.assertEqual(payload["yandex_map_url"], "https://yandex.ru/maps/example")

    def test_lists_delivery_duration_seconds(self):
        self.order.delivery_duration_seconds = 165
        self.order.save(update_fields=["delivery_duration_seconds", "updated_at"])
        token = self._login("courier")
        self._auth(token)
        response = self.client.get("/api/delivery/courier/tasks/", {"date": "2026-10-24"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tasks"][0]["delivery_duration_seconds"], 165)

    @patch("delivery.courier_views.resolve_yandex_maps_url")
    def test_resolve_yandex_address(self, resolve_yandex):
        resolve_yandex.return_value = "https://yandex.ru/maps/resolved"
        token = self._login("courier")
        self._auth(token)
        response = self.client.post(
            "/api/delivery/courier/resolve-yandex-address/",
            {"address": "Rustaveli 1"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["url"], "https://yandex.ru/maps/resolved")
        resolve_yandex.assert_called_once_with("Rustaveli 1")

    def test_device_update(self):
        token = self._login("courier")
        self._auth(token)
        response = self.client.put(
            "/api/delivery/courier/device/",
            {"fcm_token": "abc", "app_version": "1.0"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        device = CourierDevice.objects.get(token=token)
        self.assertEqual(device.fcm_token, "abc")
