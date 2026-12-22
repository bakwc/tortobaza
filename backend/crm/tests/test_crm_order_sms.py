from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderSms
from delivery.models import DeliveryTask
from delivery.tasks import assign_order
from delivery.tests.helpers import make_courier


class CrmOrderSmsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        grant(self.user, "view_orders", "edit_orders")
        self.courier = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(user=self.courier, car_number="CW260CW")
        self.order = CrmOrder.objects.create(
            date=timezone.now().date(),
            contact="+995599875273 +995555111222",
            nickname="+995555333444",
            delivery_address="Rustaveli 12",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            cake_price=Decimal("80.00"),
            status=CrmOrder.STATUS_IN_DELIVERY,
            delivered_by=self.courier,
        )
        self.client.force_authenticate(user=self.user)

    def notify(self):
        return self.client.post(
            f"/api/crm/orders/{self.order.pk}/notify-client/",
            {"lat": 41.62125412853894, "lng": 41.59096827150203},
            format="json",
        )

    @patch("crm.views.send_sms", return_value="ok")
    def test_sends_to_georgian_recipient(self, send_sms):
        response = self.notify()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_called_once_with(
            "599875273",
            "Курьер прибыл maps.google.com/?q=41.62125,41.59097 машина CW260CW",
        )
        sms = CrmOrderSms.objects.get(order=self.order)
        self.assertEqual(sms.destination, "599875273")
        self.assertEqual(sms.sent_by, self.user)
        self.assertEqual(sms.response, "ok")
        self.assertIn("sent_at", response.json())

    @patch("crm.views.send_sms", return_value="ok")
    def test_rejects_order_not_in_delivery(self, send_sms):
        self.order.status = CrmOrder.STATUS_READY
        self.order.save(update_fields=["status", "updated_at"])
        response = self.notify()
        self.assertEqual(response.status_code, 400)
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)

    @patch("crm.views.send_sms", return_value="ok")
    def test_repeat_within_30_seconds_returns_429(self, send_sms):
        first = self.notify()
        self.assertEqual(first.status_code, 200)
        second = self.notify()
        self.assertEqual(second.status_code, 429)
        self.assertIn("retry_after", second.json())
        self.assertEqual(send_sms.call_count, 1)
        self.assertEqual(CrmOrderSms.objects.filter(order=self.order).count(), 1)

    @patch("crm.views.send_sms", side_effect=RuntimeError("gateway down"))
    def test_failed_send_keeps_reservation_and_blocks_repeat(self, send_sms):
        with self.assertRaises(RuntimeError):
            self.notify()
        sms = CrmOrderSms.objects.get(order=self.order)
        self.assertEqual(sms.response, "")
        second = self.notify()
        self.assertEqual(second.status_code, 429)
        self.assertEqual(send_sms.call_count, 1)
        self.assertEqual(CrmOrderSms.objects.filter(order=self.order).count(), 1)

    @patch("crm.views.send_sms", return_value="ok")
    def test_rejects_missing_car_number(self, send_sms):
        profile = self.courier.profile
        profile.car_number = ""
        profile.save(update_fields=["car_number"])
        response = self.notify()
        self.assertEqual(response.status_code, 400)
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)


class CrmOrderInDeliverySmsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        grant(self.user, "view_orders", "edit_orders")
        self.courier = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(
            user=self.courier,
            car_number="CW260CW",
            phone="+995555000111",
            is_active_courier=True,
        )
        self.order = CrmOrder.objects.create(
            date=timezone.now().date(),
            contact="+995599875273 +995555111222",
            nickname="+995555333444",
            delivery_address="Rustaveli 12",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            cake_price=Decimal("80.00"),
            status=CrmOrder.STATUS_CLIENT_APPROVED,
            delivered_by=self.courier,
        )
        self.client.force_authenticate(user=self.user)

    def patch_in_delivery(self):
        return self.client.patch(
            f"/api/crm/orders/{self.order.pk}/",
            {"status": CrmOrder.STATUS_IN_DELIVERY},
            format="json",
        )

    @patch("crm.sms.send_sms", return_value="ok")
    def test_crm_patch_sends_courier_phone_to_recipient(self, send_sms):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_in_delivery()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_called_once_with(
            "599875273",
            "Ваш заказ доставляется, телефон курьера +995555000111",
        )
        sms = CrmOrderSms.objects.get(order=self.order)
        self.assertEqual(sms.destination, "599875273")
        self.assertIsNone(sms.sent_by)
        self.assertEqual(sms.response, "ok")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_IN_DELIVERY)

    @patch("crm.sms.send_sms", return_value="ok")
    def test_courier_in_delivery_sends_courier_phone_to_recipient(self, send_sms):
        courier = make_courier("app-courier")
        courier.profile.phone = "+995555000222"
        courier.profile.save(update_fields=["phone"])
        order = CrmOrder.objects.create(
            date=timezone.now().date(),
            contact="+995599875273",
            delivery_address="Rustaveli 12",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            cake_price=Decimal("80.00"),
            status=CrmOrder.STATUS_CLIENT_APPROVED,
        )
        task = assign_order(order.pk, courier.id, self.user)
        order.refresh_from_db()
        courier_client = APIClient()
        login = courier_client.post(
            "/api/delivery/courier/login/",
            {"username": "app-courier", "password": "password"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        courier_client.credentials(HTTP_AUTHORIZATION=f"Courier {login.json()['token']}")
        with self.captureOnCommitCallbacks(execute=True):
            response = courier_client.post(f"/api/delivery/courier/tasks/{task.id}/in_delivery/")
        self.assertEqual(response.status_code, 200)
        send_sms.assert_called_once_with(
            "599875273",
            "Ваш заказ доставляется, телефон курьера +995555000222",
        )
        sms = CrmOrderSms.objects.get(order=order)
        self.assertEqual(sms.destination, "599875273")
        self.assertIsNone(sms.sent_by)
        self.assertEqual(sms.response, "ok")
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_IN_DELIVERY)
        task.refresh_from_db()
        self.assertEqual(task.status, DeliveryTask.STATUS_IN_DELIVERY)

    @patch("crm.sms.send_sms", return_value="ok")
    def test_skips_when_courier_phone_empty(self, send_sms):
        profile = self.courier.profile
        profile.phone = ""
        profile.save(update_fields=["phone"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_in_delivery()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_IN_DELIVERY)

    @patch("crm.sms.send_sms", return_value="ok")
    def test_skips_when_recipient_phone_missing(self, send_sms):
        self.order.contact = "Customer"
        self.order.save(update_fields=["contact", "updated_at"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_in_delivery()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_IN_DELIVERY)

    @patch("crm.sms.send_sms", return_value="ok")
    def test_skips_pickup_in_delivery(self, send_sms):
        self.order.fulfillment_type = CrmOrder.FULFILLMENT_PICKUP
        self.order.save(update_fields=["fulfillment_type", "updated_at"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.patch_in_delivery()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_IN_DELIVERY)
