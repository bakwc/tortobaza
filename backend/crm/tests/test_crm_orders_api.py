import io
from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import ORDER_PARTY_CODES, ORDER_STATUS_CODES, grant
from crm.models import (
    CrmOrder,
    CrmOrderImage,
    CrmOrderItem,
    CrmOrderReadyImage,
    ResolvedGoogleAddress,
    ResolvedTelegramPhone,
)
from delivery.models import DeliveryTask

_TB = ZoneInfo("Asia/Tbilisi")


class CrmOrdersApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        self.admin = User.objects.create_user(username="admin", password="password", is_staff=True)
        grant(self.user, "view_orders", *ORDER_PARTY_CODES, *ORDER_STATUS_CODES)
        grant(self.admin, "edit_orders")

    def test_unauthenticated_access_denied(self):
        response = self.client.get("/api/crm/orders/")
        self.assertEqual(response.status_code, 403)

        patch_response = self.client.patch("/api/crm/orders/1/", {"status": CrmOrder.STATUS_DELIVERED})
        self.assertEqual(patch_response.status_code, 403)

        post_response = self.client.post("/api/crm/orders/", {})
        self.assertEqual(post_response.status_code, 403)

        get_detail = self.client.get("/api/crm/orders/1/")
        self.assertEqual(get_detail.status_code, 403)

        put_response = self.client.put("/api/crm/orders/1/", {})
        self.assertEqual(put_response.status_code, 403)

        delete_response = self.client.delete("/api/crm/orders/1/")
        self.assertEqual(delete_response.status_code, 403)

    def test_get_orders_default_today_tbilisi(self):
        today = timezone.now().astimezone(_TB).date()
        yesterday = date(today.year, today.month, today.day - 1) if today.day > 1 else date(today.year, today.month - 1, 28)

        today_order = CrmOrder.objects.create(
            date=today,
            time_start=time(12, 0),
            contact="+995555111222",
            nickname="@cake_lover",
            delivery_address="Rustaveli 12, Batumi",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla Strawberry",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrder.objects.create(
            date=yesterday,
            time_start=time(14, 0),
            contact="+995555333444",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("70.00"),
            prepayment=Decimal("70.00"),
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_TBC,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["date"], today.isoformat())
        self.assertEqual(len(data["orders"]), 1)
        self.assertEqual(data["orders"][0]["id"], today_order.id)
        self.assertEqual(data["orders"][0]["contact"], "+995555111222")
        self.assertEqual(
            data["orders"][0]["phones"],
            [
                {
                    "e164": "+995555111222",
                    "tel": "tel:+995555111222",
                    "whatsapp": "https://wa.me/995555111222",
                    "telegram": "https://t.me/+995555111222",
                    "party": "recipient",
                },
                {
                    "e164": "@cake_lover",
                    "tel": None,
                    "whatsapp": None,
                    "telegram": "https://t.me/cake_lover",
                    "party": "sender",
                },
            ],
        )
        self.assertEqual(data["orders"][0]["nickname"], "@cake_lover")
        self.assertEqual(data["orders"][0]["delivery_address"], "Rustaveli 12, Batumi")

    def test_telegram_link_follows_resolved_phone(self):
        today = timezone.now().astimezone(_TB).date()
        ResolvedTelegramPhone.objects.create(number="995555333444", resolved=False)
        ResolvedTelegramPhone.objects.create(number="995555555666", resolved=True, user_id=42)
        CrmOrder.objects.create(
            date=today,
            time_start=time(12, 0),
            contact="+995555111222 +995555333444 +995555555666",
            nickname="@cake_lover",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("80.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["orders"][0]["phones"],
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
                    "telegram": None,
                    "party": "recipient",
                },
                {
                    "e164": "+995555555666",
                    "tel": "tel:+995555555666",
                    "whatsapp": "https://wa.me/995555555666",
                    "telegram": "https://t.me/+995555555666",
                    "party": "recipient",
                },
                {
                    "e164": "@cake_lover",
                    "tel": None,
                    "whatsapp": None,
                    "telegram": "https://t.me/cake_lover",
                    "party": "sender",
                },
            ],
        )

    def test_get_orders_by_date_and_ordering(self):
        target_date = date(2026, 8, 25)
        order_late = CrmOrder.objects.create(
            date=target_date,
            time_start=time(16, 30),
            time_end=time(18, 0),
            contact="Late Order",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="3kg",
            filling="Red Velvet",
            cake_price=Decimal("150.00"),
            prepayment=Decimal("50.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_BOG,
        )
        order_early = CrmOrder.objects.create(
            date=target_date,
            time_start=time(10, 0),
            contact="Early Order",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1.5kg",
            filling="Snickers",
            cake_price=Decimal("90.00"),
            prepayment=Decimal("90.00"),
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_TERMINAL,
        )

        dummy_file = SimpleUploadedFile("sample.jpg", b"dummy content", content_type="image/jpeg")
        CrmOrderImage.objects.create(order=order_early, image=dummy_file, position=0)

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "2026-08-25"})
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["date"], "2026-08-25")
        self.assertEqual(len(data["orders"]), 2)
        self.assertEqual(data["orders"][0]["id"], order_early.id)
        self.assertEqual(data["orders"][0]["time_start"], "10:00:00")
        self.assertIsNone(data["orders"][0]["time_end"])
        self.assertEqual(len(data["orders"][0]["images"]), 1)
        self.assertIn("src", data["orders"][0]["images"][0]["image"])
        self.assertIn("srcset", data["orders"][0]["images"][0]["image"])

        self.assertEqual(data["orders"][1]["id"], order_late.id)
        self.assertEqual(data["orders"][1]["time_start"], "16:30:00")
        self.assertEqual(data["orders"][1]["time_end"], "18:00:00")

    def test_day_orders_include_client_order_count(self):
        day = date(2026, 8, 25)
        earlier = date(2026, 8, 1)

        def make(when: date, contact: str, deleted: bool) -> CrmOrder:
            return CrmOrder.objects.create(
                date=when,
                contact=contact,
                fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
                weight="1kg",
                filling="Vanilla",
                cake_price=Decimal("80.00"),
                prepayment=Decimal("0.00"),
                is_paid=False,
                payment_type=CrmOrder.PAYMENT_CASH,
                deleted=deleted,
            )

        repeat = make(day, "+995555111222", False)
        make(earlier, "+995555111222", False)
        single = make(day, "+995555999888", False)
        make(earlier, "+995555777666", True)
        after_deleted = make(day, "+995555777666", False)
        unknown = make(day, "Ann", False)

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "2026-08-25"})
        self.assertEqual(response.status_code, 200)
        counts = {row["id"]: row["client_order_count"] for row in response.json()["orders"]}
        self.assertEqual(counts[repeat.id], 2)
        self.assertEqual(counts[single.id], 1)
        self.assertEqual(counts[after_deleted.id], 1)
        self.assertEqual(counts[unknown.id], 1)

        month_response = self.client.get("/api/crm/orders/", {"month": "2026-08"})
        self.assertEqual(month_response.status_code, 200)
        month_counts = {row["id"]: row["client_order_count"] for row in month_response.json()["orders"]}
        self.assertEqual(month_counts[repeat.id], 2)
        self.assertEqual(month_counts[single.id], 1)
        self.assertEqual(month_counts[after_deleted.id], 1)
        self.assertEqual(month_counts[unknown.id], 1)

    def test_client_orders_lists_linked_orders_newest_first(self):
        day = date(2026, 8, 25)
        earlier = date(2026, 8, 1)
        middle = date(2026, 8, 10)

        def make(when: date, contact: str, deleted: bool, filling: str) -> CrmOrder:
            return CrmOrder.objects.create(
                date=when,
                contact=contact,
                fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
                weight="1kg",
                filling=filling,
                cake_price=Decimal("80.00"),
                prepayment=Decimal("0.00"),
                is_paid=False,
                payment_type=CrmOrder.PAYMENT_CASH,
                deleted=deleted,
            )

        current = make(day, "+995555111222", False, "Vanilla")
        older = make(earlier, "+995555111222", False, "Chocolate")
        middle_order = make(middle, "+995555111222", False, "Berry")
        make(earlier, "+995555111222", True, "Deleted")
        other = make(day, "+995555999888", False, "Other")
        unknown = make(day, "Ann", False, "Unknown")

        self.client.force_authenticate(user=self.user)
        response = self.client.get(f"/api/crm/orders/{current.id}/client-orders/")
        self.assertEqual(response.status_code, 200)
        rows = response.json()["orders"]
        self.assertEqual([row["id"] for row in rows], [current.id, middle_order.id, older.id])
        self.assertEqual(rows[0]["date"], "2026-08-25")
        self.assertEqual(rows[0]["weight"], "1kg")
        self.assertEqual(rows[0]["filling"], "Vanilla")
        self.assertEqual(rows[0]["status"], CrmOrder.STATUS_NEW)
        self.assertEqual(rows[0]["total"], "80.00")
        self.assertIsNone(rows[0]["image"])

        other_response = self.client.get(f"/api/crm/orders/{other.id}/client-orders/")
        self.assertEqual(other_response.status_code, 200)
        self.assertEqual([row["id"] for row in other_response.json()["orders"]], [other.id])

        unknown_response = self.client.get(f"/api/crm/orders/{unknown.id}/client-orders/")
        self.assertEqual(unknown_response.status_code, 200)
        self.assertEqual([row["id"] for row in unknown_response.json()["orders"]], [unknown.id])

    def test_midnight_orders_sort_last(self):
        target_date = date(2026, 8, 25)
        midnight = CrmOrder.objects.create(
            date=target_date,
            time_start=time(0, 0),
            contact="Midnight",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        evening = CrmOrder.objects.create(
            date=target_date,
            time_start=time(23, 0),
            contact="Evening",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        morning = CrmOrder.objects.create(
            date=target_date,
            time_start=time(10, 0),
            contact="Morning",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("80.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "2026-08-25"})
        self.assertEqual(response.status_code, 200)
        ids = [order["id"] for order in response.json()["orders"]]
        self.assertEqual(ids, [morning.id, evening.id, midnight.id])

        month_response = self.client.get("/api/crm/orders/", {"month": "2026-08"})
        self.assertEqual(month_response.status_code, 200)
        month_ids = [order["id"] for order in month_response.json()["orders"]]
        self.assertEqual(month_ids, [morning.id, evening.id, midnight.id])

    def test_get_orders_by_month_and_ordering(self):
        in_month_late_day = CrmOrder.objects.create(
            date=date(2026, 8, 28),
            time_start=time(9, 0),
            contact="August 28",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("110.00"),
            prepayment=Decimal("10.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        in_month_early_day = CrmOrder.objects.create(
            date=date(2026, 8, 3),
            time_start=time(18, 0),
            contact="August 3",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("80.00"),
            prepayment=Decimal("80.00"),
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_TBC,
        )
        CrmOrder.objects.create(
            date=date(2026, 7, 31),
            time_start=time(12, 0),
            contact="July",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Honey",
            cake_price=Decimal("50.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrder.objects.create(
            date=date(2026, 9, 1),
            time_start=time(12, 0),
            contact="September",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="1kg",
            filling="Honey",
            cake_price=Decimal("50.00"),
            prepayment=Decimal("0.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"month": "2026-08"})
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data["month"], "2026-08")
        self.assertNotIn("date", data)
        self.assertEqual(len(data["orders"]), 2)
        self.assertEqual(data["orders"][0]["id"], in_month_early_day.id)
        self.assertEqual(data["orders"][1]["id"], in_month_late_day.id)

    def test_get_orders_rejects_date_and_month_together(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "2026-08-25", "month": "2026-08"})
        self.assertEqual(response.status_code, 400)

    def test_get_unconfirmed_orders_across_dates(self):
        later = CrmOrder.objects.create(
            date=date(2026, 9, 2),
            time_start=time(11, 0),
            contact="Later",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        earlier = CrmOrder.objects.create(
            date=date(2026, 7, 15),
            time_start=time(16, 0),
            contact="Earlier",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Honey",
            cake_price=Decimal("80.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrder.objects.create(
            date=date(2026, 8, 1),
            time_start=time(12, 0),
            contact="Confirmed",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("90.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrder.objects.create(
            date=date(2026, 8, 2),
            time_start=time(12, 0),
            contact="Deleted",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("90.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            deleted=True,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"status": "unconfirmed"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertNotIn("date", data)
        self.assertNotIn("month", data)
        self.assertEqual([order["id"] for order in data["orders"]], [earlier.id, later.id])

        with_date = self.client.get(
            "/api/crm/orders/",
            {"status": "unconfirmed", "date": "2026-08-25"},
        )
        self.assertEqual(with_date.status_code, 400)
        with_month = self.client.get(
            "/api/crm/orders/",
            {"status": "unconfirmed", "month": "2026-08"},
        )
        self.assertEqual(with_month.status_code, 400)

    def test_patch_order_status(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_DELIVERED},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_DELIVERED)
        self.assertFalse(order.is_paid)
        self.assertEqual(order.weight, "2kg")

    def _ready_order(self) -> CrmOrder:
        return CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_IN_WORK,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )

    def test_patch_ready_without_photo_is_rejected(self):
        grant(self.user, "require_ready_photo")
        order = self._ready_order()
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_READY},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_IN_WORK)

    def test_patch_ready_without_photo_when_not_required(self):
        order = self._ready_order()
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_READY},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_READY)

    def test_superuser_patch_ready_without_photo(self):
        root = User.objects.create_superuser(username="root", password="password")
        order = self._ready_order()
        self.client.force_authenticate(user=root)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_READY},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_READY)

    def test_superuser_in_group_patch_ready_without_photo_is_rejected(self):
        root = User.objects.create_superuser(username="root", password="password")
        grant(root, "require_ready_photo")
        order = self._ready_order()
        self.client.force_authenticate(user=root)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_READY},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_IN_WORK)

    def test_patch_ready_with_photo(self):
        order = self._ready_order()
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_READY, "ready_images": [self._jpeg("ready.jpg")]},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.content)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_READY)
        self.assertEqual(CrmOrderReadyImage.objects.filter(order=order).count(), 1)
        self.assertEqual(len(response.json()["ready_images"]), 1)

    def test_patch_later_status_without_photo(self):
        UserProfile.objects.create(user=self.user, is_active_courier=True)
        order = self._ready_order()
        self.client.force_authenticate(user=self.user)
        for status in (CrmOrder.STATUS_CLIENT_APPROVED, CrmOrder.STATUS_IN_DELIVERY):
            response = self.client.patch(
                f"/api/crm/orders/{order.id}/",
                {"status": status},
                format="json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            order.refresh_from_db()
            self.assertEqual(order.status, status)

    def test_create_ready_without_photo_is_rejected(self):
        grant(self.admin, "require_ready_photo")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/orders/",
            self._order_payload(status=CrmOrder.STATUS_READY),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(CrmOrder.objects.exists())

    def test_create_ready_without_photo_when_not_required(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/orders/",
            self._order_payload(status=CrmOrder.STATUS_READY),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        order = CrmOrder.objects.get()
        self.assertEqual(order.status, CrmOrder.STATUS_READY)

    def test_regular_user_can_take_in_work_with_telegram_nick(self):
        UserProfile.objects.create(user=self.user, telegram_username="chef_anna")
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["taken_by_name"], "chef_anna")
        self.assertEqual(data["taken_by_telegram_url"], "https://t.me/chef_anna")
        self.assertEqual(data["taken_by_gender"], "female")
        self.assertEqual(data["status"], CrmOrder.STATUS_IN_WORK)
        order.refresh_from_db()
        self.assertEqual(order.taken_by_id, self.user.id)
        self.assertEqual(order.status, CrmOrder.STATUS_IN_WORK)

    def test_take_in_work_uses_internal_name_and_gender(self):
        UserProfile.objects.create(
            user=self.user,
            telegram_username="chef_anna",
            internal_name="Енот Даша",
            gender=UserProfile.GENDER_MALE,
        )
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["taken_by_name"], "Енот Даша")
        self.assertEqual(data["taken_by_telegram_url"], "https://t.me/chef_anna")
        self.assertEqual(data["taken_by_gender"], "male")

    def test_take_in_work_reassigns_to_other_user(self):
        UserProfile.objects.create(user=self.user, telegram_username="chef_one")
        other = User.objects.create_user(username="other", password="password")
        grant(other, "view_orders")
        UserProfile.objects.create(user=other, telegram_username="chef_two")
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_IN_WORK,
            taken_by=self.user,
        )
        self.client.force_authenticate(user=other)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["taken_by_name"], "chef_two")
        self.assertEqual(data["taken_by_telegram_url"], "https://t.me/chef_two")
        order.refresh_from_db()
        self.assertEqual(order.taken_by_id, other.id)
        self.assertEqual(order.status, CrmOrder.STATUS_IN_WORK)

    def test_take_in_work_falls_back_to_site_username(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["taken_by_name"], "worker")
        self.assertIsNone(data["taken_by_telegram_url"])
        self.assertEqual(data["taken_by_gender"], "female")
        order.refresh_from_db()
        self.assertEqual(order.taken_by_id, self.user.id)

    def test_take_in_work_does_not_rollback_later_status(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_CLIENT_APPROVED,
            taken_by=self.user,
        )
        other = User.objects.create_user(username="other", password="password")
        grant(other, "view_orders")
        self.client.force_authenticate(user=other)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_CLIENT_APPROVED)
        self.assertEqual(order.taken_by_id, other.id)

    def test_patch_status_new_clears_taken_by(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_IN_WORK,
            taken_by=self.user,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_NEW},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)
        self.assertIsNone(order.taken_by_id)

    def test_patch_status_in_work_assigns_current_user_when_empty(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_NEW,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_IN_WORK},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_IN_WORK)
        self.assertEqual(order.taken_by_id, self.user.id)

    def test_patch_status_in_delivery_assigns_current_user(self):
        UserProfile.objects.create(
            user=self.user,
            telegram_username="courier_anna",
            gender=UserProfile.GENDER_MALE,
            is_active_courier=True,
        )
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_CLIENT_APPROVED,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_IN_DELIVERY},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["delivered_by_name"], "courier_anna")
        self.assertEqual(data["delivered_by_telegram_url"], "https://t.me/courier_anna")
        self.assertEqual(data["delivered_by_gender"], "male")
        self.assertEqual(data["status"], CrmOrder.STATUS_IN_DELIVERY)
        order.refresh_from_db()
        self.assertEqual(order.delivered_by_id, self.user.id)

    def test_patch_status_delivered_assigns_current_user_when_empty(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_CLIENT_APPROVED,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_DELIVERED},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["delivered_by_name"], "worker")
        self.assertIsNone(data["delivered_by_telegram_url"])
        self.assertEqual(data["delivered_by_gender"], "female")
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_DELIVERED)
        self.assertEqual(order.delivered_by_id, self.user.id)

    def test_patch_status_delivered_keeps_existing_delivered_by(self):
        UserProfile.objects.create(user=self.user, telegram_username="courier_one")
        other = User.objects.create_user(username="other", password="password")
        grant(other, "view_orders", *ORDER_STATUS_CODES)
        UserProfile.objects.create(
            user=other,
            telegram_username="courier_two",
            gender=UserProfile.GENDER_FEMALE,
        )
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_IN_DELIVERY,
            delivered_by=self.user,
        )
        self.client.force_authenticate(user=other)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_DELIVERED},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["delivered_by_name"], "courier_one")
        self.assertEqual(data["delivered_by_telegram_url"], "https://t.me/courier_one")
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_DELIVERED)
        self.assertEqual(order.delivered_by_id, self.user.id)

    def test_patch_status_before_delivery_keeps_delivered_by(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            status=CrmOrder.STATUS_IN_DELIVERY,
            delivered_by=self.user,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_CLIENT_APPROVED},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["delivered_by_name"], "worker")
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_CLIENT_APPROVED)
        self.assertEqual(order.delivered_by_id, self.user.id)

    def test_invalid_date_returns_400(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "invalid-date"})
        self.assertEqual(response.status_code, 400)

    def test_scaled_crm_order_image(self):
        buf = io.BytesIO()
        im = Image.new("RGB", (100, 100), color="pink")
        im.save(buf, format="JPEG")
        image_file = SimpleUploadedFile("test_cake.jpg", buf.getvalue(), content_type="image/jpeg")

        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(10, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("50.00"),
            prepayment=Decimal("50.00"),
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        crm_img = CrmOrderImage.objects.create(order=order, image=image_file, position=0)

        response = self.client.get(f"/api/img/{crm_img.image.name}?w=600")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/webp")

    def test_scaled_ready_image(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(10, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("50.00"),
            prepayment=Decimal("50.00"),
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        ready = CrmOrderReadyImage.objects.create(order=order, image=self._jpeg("ready.jpg"), position=0)
        response = self.client.get(f"/api/img/{ready.image.name}?w=1600")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/webp")

    def _jpeg(self, name: str) -> SimpleUploadedFile:
        buf = io.BytesIO()
        im = Image.new("RGB", (40, 40), color="pink")
        im.save(buf, format="JPEG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")

    def _order_payload(self, **overrides):
        payload = {
            "date": "2026-08-26",
            "time_start": "12:00:00",
            "contact": "Customer",
            "nickname": "@nick",
            "delivery_address": "Rustaveli 1",
            "fulfillment_type": CrmOrder.FULFILLMENT_DELIVERY,
            "status": CrmOrder.STATUS_NEW,
            "weight": "2kg",
            "filling": "Vanilla",
            "description": "Note",
            "internal_description": "Kitchen only",
            "cake_price": "120.00",
            "prepayment": "30.00",
            "is_paid": False,
            "payment_type": CrmOrder.PAYMENT_CASH,
        }
        payload.update(overrides)
        return payload

    def test_regular_user_cannot_create_or_edit_order(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        detail_url = f"/api/crm/orders/{order.id}/"

        post_response = self.client.post("/api/crm/orders/", self._order_payload(), format="multipart")
        self.assertEqual(post_response.status_code, 403)

        put_response = self.client.put(detail_url, self._order_payload(), format="multipart")
        self.assertEqual(put_response.status_code, 403)

        paid_response = self.client.patch(detail_url, {"is_paid": True}, format="json")
        self.assertEqual(paid_response.status_code, 403)

        mixed_response = self.client.patch(
            detail_url,
            {"status": CrmOrder.STATUS_DELIVERED, "is_paid": True},
            format="json",
        )
        self.assertEqual(mixed_response.status_code, 403)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 403)

        order.refresh_from_db()
        self.assertFalse(order.deleted)
        self.assertFalse(order.is_paid)
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)
        self.assertEqual(CrmOrder.objects.filter(deleted=False).count(), 1)

    def test_admin_can_patch_is_paid(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_DELIVERED, "is_paid": True, "weight": "99kg"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_DELIVERED)
        self.assertTrue(order.is_paid)
        self.assertEqual(order.weight, "2kg")

    def test_create_order(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post("/api/crm/orders/", self._order_payload(), format="multipart")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["contact"], "Customer")
        self.assertEqual(data["phones"], [])
        self.assertEqual(data["date"], "2026-08-26")
        self.assertEqual(data["time_start"], "12:00:00")
        self.assertEqual(data["nickname"], "@nick")
        self.assertEqual(data["description"], "Note")
        self.assertEqual(data["internal_description"], "Kitchen only")
        self.assertEqual(len(data["images"]), 0)
        self.assertTrue(CrmOrder.objects.filter(pk=data["id"]).exists())

    def test_create_order_without_status_defaults_to_new(self):
        self.client.force_authenticate(user=self.admin)
        payload = self._order_payload()
        del payload["status"]
        response = self.client.post("/api/crm/orders/", payload, format="multipart")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["status"], CrmOrder.STATUS_NEW)
        order = CrmOrder.objects.get(pk=data["id"])
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)

    def test_patch_is_paid_keeps_unconfirmed(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"is_paid": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertTrue(order.is_paid)
        self.assertEqual(order.status, CrmOrder.STATUS_UNCONFIRMED)

    def test_patch_unconfirmed_to_new_succeeds(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrderItem.objects.create(order=order)
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_NEW},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)
        self.assertEqual(order.created_by_id, self.user.id)

    def test_patch_unconfirmed_to_new_keeps_existing_created_by(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
            created_by=self.admin,
        )
        CrmOrderItem.objects.create(order=order)
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_NEW},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)
        self.assertEqual(order.created_by_id, self.admin.id)

    def test_put_unconfirmed_to_new_sets_created_by(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrderItem.objects.create(order=order)
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/orders/{order.id}/",
            self._order_payload(status=CrmOrder.STATUS_NEW),
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)
        self.assertEqual(order.created_by_id, self.admin.id)

    def test_patch_unconfirmed_to_in_work_is_rejected(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_IN_WORK},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_UNCONFIRMED)

    def test_patch_unconfirmed_to_in_delivery_is_rejected(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_IN_DELIVERY},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_UNCONFIRMED)

    def test_patch_take_in_work_on_unconfirmed_is_rejected(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"take_in_work": True},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_UNCONFIRMED)
        self.assertIsNone(order.taken_by_id)

    def test_put_unconfirmed_to_delivered_is_rejected(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_UNCONFIRMED,
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/orders/{order.id}/",
            self._order_payload(status=CrmOrder.STATUS_DELIVERED),
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_UNCONFIRMED)

    def test_patch_is_paid_false_does_not_change_status(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 25),
            time_start=time(11, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Mango",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            status=CrmOrder.STATUS_NEW,
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"is_paid": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertFalse(order.is_paid)
        self.assertEqual(order.status, CrmOrder.STATUS_NEW)

    def test_create_sets_created_by_from_request_user(self):
        UserProfile.objects.create(user=self.admin, telegram_username="staff_anna")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post("/api/crm/orders/", self._order_payload(), format="multipart")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["created_by_name"], "staff_anna")
        self.assertEqual(data["created_by_telegram_url"], "https://t.me/staff_anna")
        self.assertEqual(data["created_by_gender"], "female")
        order = CrmOrder.objects.get(pk=data["id"])
        self.assertEqual(order.created_by_id, self.admin.id)

    def test_put_does_not_change_created_by(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            created_by=self.user,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/orders/{order.id}/",
            self._order_payload(contact="Updated"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["contact"], "Updated")
        order.refresh_from_db()
        self.assertEqual(order.created_by_id, self.user.id)

    def test_create_order_with_unknown_time(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/orders/",
            self._order_payload(time_start="", time_end=""),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIsNone(data["time_start"])
        self.assertIsNone(data["time_end"])
        self.assertFalse(data["when_ready"])
        order = CrmOrder.objects.get(pk=data["id"])
        self.assertIsNone(order.time_start)
        self.assertIsNone(order.time_end)
        self.assertFalse(order.when_ready)

    def test_create_order_when_ready(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/orders/",
            self._order_payload(time_start="", time_end="", when_ready=True),
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIsNone(data["time_start"])
        self.assertIsNone(data["time_end"])
        self.assertTrue(data["when_ready"])
        order = CrmOrder.objects.get(pk=data["id"])
        self.assertIsNone(order.time_start)
        self.assertIsNone(order.time_end)
        self.assertTrue(order.when_ready)

    def test_create_order_with_multiple_images(self):
        self.client.force_authenticate(user=self.admin)
        payload = self._order_payload(images=[self._jpeg("one.jpg"), self._jpeg("two.jpg")])
        response = self.client.post("/api/crm/orders/", payload, format="multipart")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(len(data["images"]), 2)
        self.assertEqual(data["images"][0]["position"], 0)
        self.assertEqual(data["images"][1]["position"], 1)
        self.assertIn("src", data["images"][0]["image"])
        self.assertIn("srcset", data["images"][0]["image"])

    def test_get_order_detail(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f"/api/crm/orders/{order.id}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], order.id)
        self.assertEqual(data["contact"], "Customer")

    def test_put_order_fields_and_images(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        keep = CrmOrderImage.objects.create(order=order, image=self._jpeg("keep.jpg"), position=0)
        drop = CrmOrderImage.objects.create(order=order, image=self._jpeg("drop.jpg"), position=1)

        self.client.force_authenticate(user=self.admin)
        payload = self._order_payload(
            contact="Updated",
            weight="3kg",
            cake_price="150.00",
            time_end="14:00:00",
            delete_image_ids=str(drop.id),
            images=[self._jpeg("new.jpg")],
        )
        response = self.client.put(f"/api/crm/orders/{order.id}/", payload, format="multipart")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["contact"], "Updated")
        self.assertEqual(data["weight"], "3kg")
        self.assertEqual(data["cake_price"], "150.00")
        self.assertEqual(data["time_end"], "14:00:00")
        self.assertEqual(len(data["images"]), 2)
        image_ids = {img["id"] for img in data["images"]}
        self.assertIn(keep.id, image_ids)
        self.assertNotIn(drop.id, image_ids)
        self.assertFalse(CrmOrderImage.objects.filter(pk=drop.id).exists())

    def test_delete_marks_order_deleted(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f"/api/crm/orders/{order.id}/")
        self.assertEqual(response.status_code, 204)
        order.refresh_from_db()
        self.assertTrue(order.deleted)
        self.assertTrue(CrmOrder.objects.filter(pk=order.id).exists())

    def test_deleted_orders_excluded_from_date_and_month_lists(self):
        target_date = date(2026, 8, 26)
        live = CrmOrder.objects.create(
            date=target_date,
            time_start=time(10, 0),
            contact="Live",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        CrmOrder.objects.create(
            date=target_date,
            time_start=time(11, 0),
            contact="Deleted",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("70.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            deleted=True,
        )
        self.client.force_authenticate(user=self.user)

        by_date = self.client.get("/api/crm/orders/", {"date": "2026-08-26"})
        self.assertEqual(by_date.status_code, 200)
        date_ids = [item["id"] for item in by_date.json()["orders"]]
        self.assertEqual(date_ids, [live.id])

        by_month = self.client.get("/api/crm/orders/", {"month": "2026-08"})
        self.assertEqual(by_month.status_code, 200)
        month_ids = [item["id"] for item in by_month.json()["orders"]]
        self.assertEqual(month_ids, [live.id])

    def test_deleted_order_detail_methods_return_404(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Deleted",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            deleted=True,
        )
        self.client.force_authenticate(user=self.admin)
        detail_url = f"/api/crm/orders/{order.id}/"

        get_response = self.client.get(detail_url)
        self.assertEqual(get_response.status_code, 404)

        put_response = self.client.put(detail_url, self._order_payload(), format="multipart")
        self.assertEqual(put_response.status_code, 404)

        patch_response = self.client.patch(detail_url, {"is_paid": True}, format="json")
        self.assertEqual(patch_response.status_code, 404)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 404)
        order.refresh_from_db()
        self.assertTrue(order.deleted)

    def test_create_assigns_client_token(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        self.assertRegex(order.client_token, r"^[0-9a-f]{64}$")
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f"/api/crm/orders/{order.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["client_token"], order.client_token)

    def test_client_order_unauthenticated_ok(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="+995555111222",
            nickname="@cake",
            delivery_address="",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="2kg",
            filling="Vanilla",
            description="No nuts",
            internal_description="Allergen: kitchen note",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], order.id)
        self.assertEqual(data["status"], CrmOrder.STATUS_NEW)
        self.assertEqual(data["contact"], "+995555111222")
        self.assertEqual(data["nickname"], "@cake")
        self.assertEqual(data["weight"], "2kg")
        self.assertEqual(data["filling"], "Vanilla")
        self.assertEqual(data["description"], "No nuts")
        self.assertNotIn("internal_description", data)
        self.assertEqual(data["cake_price"], "120.00")
        self.assertEqual(data["prepayment"], "30.00")
        self.assertFalse(data["is_paid"])
        self.assertEqual(data["payment_type"], "cash")
        self.assertIsNone(data["google_maps_url"])
        self.assertNotIn("taken_by_name", data)
        self.assertNotIn("created_by_name", data)
        self.assertNotIn("delivered_by_name", data)
        self.assertNotIn("taken_by_gender", data)
        self.assertNotIn("created_by_gender", data)
        self.assertNotIn("delivered_by_gender", data)
        self.assertNotIn("client_token", data)
        self.assertEqual(response["Cache-Control"], "private, no-store, no-cache, must-revalidate")
        self.assertEqual(response["Pragma"], "no-cache")
        self.assertEqual(
            response["X-Robots-Tag"],
            "noindex, nofollow, noarchive, nosnippet, noimageindex",
        )

    def test_client_order_unknown_token_404(self):
        response = self.client.get(
            "/api/crm/orders/client/" + ("a" * 64) + "/"
        )
        self.assertEqual(response.status_code, 404)

    def test_client_order_deleted_404(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Deleted",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            deleted=True,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/")
        self.assertEqual(response.status_code, 404)

    @patch("crm.google_maps.resolve_google_maps_url")
    @patch("crm.yandex_maps.resolve_yandex_maps_url")
    def test_client_order_does_not_resolve_maps_on_get(self, resolve_yandex, resolve_google):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            delivery_address="Rustaveli 12, Batumi",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["google_maps_url"])
        resolve_yandex.assert_not_called()
        resolve_google.assert_not_called()

    def test_client_order_google_maps_url_from_cache(self):
        ResolvedGoogleAddress.objects.create(
            address="Rustaveli 12, Batumi",
            google_url="https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            delivery_address="Rustaveli 12, Batumi",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["google_maps_url"],
            "https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )

    @patch("crm.views.resolve_google_maps_url")
    @patch("crm.views.resolve_yandex_maps_url")
    def test_client_order_map(self, resolve_yandex, resolve_google):
        resolve_yandex.return_value = "https://yandex.com/maps/?text=Rustaveli"
        resolve_google.return_value = (
            "https://www.google.com/maps/search/?api=1&query=41.623987,41.645449"
        )
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            delivery_address="Rustaveli 12, Batumi",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/map/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["url"],
            "https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )
        self.assertEqual(response["Cache-Control"], "private, no-store, no-cache, must-revalidate")
        resolve_yandex.assert_called_once_with("Rustaveli 12, Batumi")
        resolve_google.assert_called_once_with(
            "Rustaveli 12, Batumi",
            "https://yandex.com/maps/?text=Rustaveli",
        )

    def test_client_order_map_unknown_token_404(self):
        response = self.client.get("/api/crm/orders/client/" + ("a" * 64) + "/map/")
        self.assertEqual(response.status_code, 404)

    def test_client_order_map_no_address_404(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            delivery_address="",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("120.00"),
            prepayment=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        response = self.client.get(f"/api/crm/orders/client/{order.client_token}/map/")
        self.assertEqual(response.status_code, 404)

    @override_settings(PAYPAL_ENABLED="1", SITE_URL="https://sweet-chill.ge")
    @patch("crm.paypal_link.nbg_usd_rate", return_value=Decimal("2.70"))
    @patch("orders.paypal.requests.put")
    @patch("orders.paypal.requests.post")
    def test_payment_link_is_created_once_and_listed(self, post, put, _rate):
        def paypal_post(url, **kwargs):
            response = MagicMock()
            if url.endswith("/v1/oauth2/token"):
                response.json.return_value = {"access_token": "token"}
            else:
                response.json.return_value = {
                    "id": "PLB-TEST",
                    "links": [
                        {
                            "rel": "payment_link",
                            "href": "https://www.paypal.com/ncp/payment/PLB-TEST",
                            "method": "GET",
                        }
                    ],
                }
            return response

        post.side_effect = paypal_post
        today = timezone.now().astimezone(_TB).date()
        order = CrmOrder.objects.create(
            date=today,
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("20.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        plain = CrmOrder.objects.create(
            date=today,
            time_start=time(13, 0),
            contact="Other",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Chocolate",
            cake_price=Decimal("50.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        denied = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(denied.status_code, 403)

        editor = User.objects.create_user(username="order-editor", password="password")
        grant(editor, "edit_orders")
        self.client.force_authenticate(user=editor)
        denied_editor = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(denied_editor.status_code, 403)
        order.paypal_payment_url = "https://www.paypal.com/ncp/payment/PLB-HIDDEN"
        order.save(update_fields=["paypal_payment_url"])
        hidden = self.client.get("/api/crm/orders/", {"date": today.isoformat()})
        hidden_by_id = {row["id"]: row for row in hidden.json()["orders"]}
        self.assertIsNone(hidden_by_id[order.id]["payment_url"])
        order.paypal_payment_url = ""
        order.save(update_fields=["paypal_payment_url"])

        grant(self.admin, "edit_order_payment_link")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["payment_url"], "https://www.paypal.com/ncp/payment/PLB-TEST")
        create_calls = [
            call
            for call in post.call_args_list
            if call.args[0].endswith("/v1/checkout/payment-resources")
        ]
        self.assertEqual(len(create_calls), 1)
        body = create_calls[0].kwargs["json"]
        self.assertEqual(body["reusable"], "MULTIPLE")
        self.assertEqual(body["return_url"], "https://sweet-chill.ge")
        self.assertEqual(body["line_items"][0]["name"], f"Sweet Chill #{order.id}")
        self.assertEqual(body["line_items"][0]["unit_amount"], {"currency_code": "USD", "value": "29.63"})
        self.assertIs(body["line_items"][0]["collect_shipping_address"], False)
        self.assertEqual(
            create_calls[0].kwargs["headers"]["PayPal-Request-Id"],
            f"crm-order-{order.id}-2963",
        )
        token_calls = [
            call for call in post.call_args_list if call.args[0].endswith("/v1/oauth2/token")
        ]
        self.assertEqual(
            token_calls[0].kwargs["data"]["scope"],
            "https://uri.paypal.com/services/checkout/payment-resources",
        )
        put.assert_not_called()

        post.reset_mock()
        again = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["payment_url"], "https://www.paypal.com/ncp/payment/PLB-TEST")
        post.assert_not_called()
        put.assert_not_called()

        listed = self.client.get("/api/crm/orders/", {"date": today.isoformat()})
        self.assertEqual(listed.status_code, 200)
        by_id = {row["id"]: row for row in listed.json()["orders"]}
        self.assertEqual(by_id[order.id]["payment_url"], "https://www.paypal.com/ncp/payment/PLB-TEST")
        self.assertIsNone(by_id[plain.id]["payment_url"])
        client_order = self.client.get(f"/api/crm/orders/client/{order.client_token}/")
        self.assertNotIn("payment_url", client_order.json())

        viewer = User.objects.create_user(username="link-viewer", password="password")
        grant(viewer, "view_orders", "view_order_payment_link")
        self.client.force_authenticate(user=viewer)
        seen = self.client.get("/api/crm/orders/", {"date": today.isoformat()})
        seen_by_id = {row["id"]: row for row in seen.json()["orders"]}
        self.assertEqual(seen_by_id[order.id]["payment_url"], "https://www.paypal.com/ncp/payment/PLB-TEST")
        forbidden = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(forbidden.status_code, 403)

    @override_settings(PAYPAL_ENABLED="")
    def test_payment_link_rejects_when_paypal_disabled(self):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        grant(self.admin, "edit_order_payment_link")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(response.status_code, 400)

    @override_settings(PAYPAL_ENABLED="1")
    @patch("crm.paypal_link.nbg_usd_rate")
    def test_payment_link_rejects_when_nothing_left_to_pay(self, rate):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("100.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        grant(self.admin, "edit_order_payment_link")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(f"/api/crm/orders/{order.id}/payment-link/")
        self.assertEqual(response.status_code, 400)
        rate.assert_not_called()

    @override_settings(SITE_URL="https://sweet-chill.ge")
    @patch("crm.paypal_link.update_payment_link")
    @patch("crm.paypal_link.nbg_usd_rate", return_value=Decimal("2.70"))
    def test_price_change_updates_paypal_link_amount(self, _rate, update_link):
        order = CrmOrder.objects.create(
            date=date(2026, 8, 26),
            time_start=time(12, 0),
            contact="Customer",
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            weight="2kg",
            filling="Vanilla",
            cake_price=Decimal("100.00"),
            prepayment=Decimal("20.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            paypal_link_id="PLB-TEST",
            paypal_payment_url="https://www.paypal.com/ncp/payment/PLB-TEST",
            paypal_amount_usd=Decimal("29.63"),
        )
        grant(self.admin, "view_order_payment_link")
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/orders/{order.id}/",
            self._order_payload(cake_price="130.00", prepayment="20.00"),
            format="multipart",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["payment_url"], "https://www.paypal.com/ncp/payment/PLB-TEST")
        update_link.assert_called_once_with(
            "PLB-TEST",
            order.id,
            Decimal("40.74"),
            "https://sweet-chill.ge",
        )
        order.refresh_from_db()
        self.assertEqual(order.paypal_amount_usd, Decimal("40.74"))


class CrmOrderMapApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        grant(self.user, "view_orders", *ORDER_PARTY_CODES)
        self.now = datetime(2026, 9, 17, 14, 0, tzinfo=_TB)
        self.address = "Rustaveli 12, Batumi"
        self.google_url = "https://www.google.com/maps/search/?api=1&query=41.623987,41.645449"
        ResolvedGoogleAddress.objects.create(address=self.address, google_url=self.google_url)

    def _order(self, **kwargs):
        payload = {
            "date": date(2026, 9, 17),
            "time_start": time(15, 0),
            "contact": "Customer",
            "delivery_address": self.address,
            "fulfillment_type": CrmOrder.FULFILLMENT_DELIVERY,
            "weight": "2kg",
            "filling": "Vanilla",
            "description": "Happy birthday",
            "cake_price": Decimal("100.00"),
            "prepayment": Decimal("0.00"),
            "is_paid": False,
            "payment_type": CrmOrder.PAYMENT_CASH,
        }
        payload.update(kwargs)
        return CrmOrder.objects.create(**payload)

    def test_unauthenticated_access_denied(self):
        response = self.client.get("/api/crm/orders/map/", {"range": "today"})
        self.assertEqual(response.status_code, 403)

    def test_range_required(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/")
        self.assertEqual(response.status_code, 400)

    def test_invalid_range_rejected(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "week"})
        self.assertEqual(response.status_code, 400)

    def test_range_and_date_rejected(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(
            "/api/crm/orders/map/",
            {"range": "today", "date": "2026-09-18"},
        )
        self.assertEqual(response.status_code, 400)

    @patch("crm.views._tbilisi_now")
    def test_today_includes_when_ready_midnight_and_skips_missing_coords(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        with_cache = self._order(time_start=time(10, 0), filling="Cached")
        from_url = self._order(
            time_start=time(11, 0),
            filling="FromUrl",
            delivery_address=(
                "Gorgiladze 15 https://www.google.com/maps/place/Pin/@41.61,41.63,17z"
            ),
        )
        when_ready = self._order(time_start=None, when_ready=True, filling="Ready")
        midnight = self._order(time_start=time(0, 0), filling="Midnight")
        self._order(
            time_start=time(12, 0),
            filling="NoCoords",
            delivery_address="Somewhere without a map",
        )
        self._order(date=date(2026, 9, 16), filling="Yesterday")
        deleted = self._order(filling="Deleted")
        deleted.deleted = True
        deleted.save(update_fields=["deleted"])

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "today"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["range"], "today")
        ids = [order["id"] for order in data["orders"]]
        self.assertEqual(set(ids), {with_cache.id, from_url.id, when_ready.id, midnight.id})
        by_id = {order["id"]: order for order in data["orders"]}
        self.assertEqual(by_id[with_cache.id]["lat"], 41.623987)
        self.assertEqual(by_id[with_cache.id]["lng"], 41.645449)
        self.assertEqual(by_id[from_url.id]["lat"], 41.61)
        self.assertEqual(by_id[from_url.id]["lng"], 41.63)
        self.assertEqual(by_id[with_cache.id]["filling"], "Cached")
        self.assertEqual(by_id[with_cache.id]["weight"], "2kg")
        self.assertEqual(by_id[with_cache.id]["description"], "Happy birthday")
        self.assertIsNone(by_id[with_cache.id]["image"])

    @patch("crm.views._tbilisi_now")
    def test_pickup_and_samovyvoz_use_bakery_coords(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        ResolvedGoogleAddress.objects.create(
            address="самовывоз",
            google_url="https://www.google.com/maps/search/?api=1&query=41.60,41.60",
        )
        samovyvoz = self._order(delivery_address="самовывоз", filling="PickupText")
        pickup = self._order(
            delivery_address="",
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            filling="PickupType",
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "today"})
        self.assertEqual(response.status_code, 200)
        by_id = {order["id"]: order for order in response.json()["orders"]}
        self.assertEqual(by_id[samovyvoz.id]["lat"], 41.6211876)
        self.assertEqual(by_id[samovyvoz.id]["lng"], 41.6142691)
        self.assertEqual(by_id[pickup.id]["lat"], 41.6211876)
        self.assertEqual(by_id[pickup.id]["lng"], 41.6142691)

    @patch("crm.views._tbilisi_now")
    def test_today_returns_first_image(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        order = self._order()
        buf = io.BytesIO()
        im = Image.new("RGB", (40, 40), color="pink")
        im.save(buf, format="JPEG")
        CrmOrderImage.objects.create(
            order=order,
            image=SimpleUploadedFile("cake.jpg", buf.getvalue(), content_type="image/jpeg"),
            position=0,
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "today"})
        self.assertEqual(response.status_code, 200)
        image = response.json()["orders"][0]["image"]
        self.assertIn("src", image)
        self.assertIn("srcset", image)

    @patch("crm.views._tbilisi_now")
    def test_next_3_hours_filters_slot_and_special_times(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        inside = self._order(time_start=time(15, 0), filling="Inside")
        overlapping = self._order(
            time_start=time(13, 0),
            time_end=time(14, 30),
            filling="Overlap",
        )
        self._order(time_start=time(18, 0), filling="Later")
        self._order(time_start=time(12, 0), time_end=time(13, 0), filling="Past")
        self._order(time_start=None, when_ready=True, filling="Ready")
        self._order(time_start=time(0, 0), filling="Midnight")
        self._order(time_start=None, filling="Unknown")
        tomorrow_inside = self._order(
            date=date(2026, 9, 18),
            time_start=time(1, 0),
            filling="TomorrowEarly",
        )
        self._order(
            date=date(2026, 9, 18),
            time_start=time(10, 0),
            filling="TomorrowLate",
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "next_3_hours"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["range"], "next_3_hours")
        ids = [order["id"] for order in data["orders"]]
        self.assertEqual(set(ids), {inside.id, overlapping.id})
        self.assertNotIn(tomorrow_inside.id, ids)

    @patch("crm.views._tbilisi_now")
    def test_next_3_hours_crosses_midnight(self, tbilisi_now):
        tbilisi_now.return_value = datetime(2026, 9, 17, 22, 30, tzinfo=_TB)
        evening = self._order(time_start=time(23, 0), filling="Evening")
        early = self._order(date=date(2026, 9, 18), time_start=time(1, 0), filling="Early")
        self._order(date=date(2026, 9, 18), time_start=time(2, 0), filling="TooLate")
        self._order(time_start=time(21, 0), time_end=time(22, 0), filling="Ended")

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "next_3_hours"})
        self.assertEqual(response.status_code, 200)
        ids = [order["id"] for order in response.json()["orders"]]
        self.assertEqual(set(ids), {evening.id, early.id})

    @patch("crm.views._tbilisi_now")
    def test_date_returns_that_days_orders(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        today_order = self._order(filling="Today")
        tomorrow_order = self._order(date=date(2026, 9, 18), filling="Tomorrow")
        self._order(date=date(2026, 9, 19), filling="Later")

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"date": "2026-09-18"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["range"], "today")
        ids = [order["id"] for order in data["orders"]]
        self.assertEqual(set(ids), {tomorrow_order.id})
        self.assertNotIn(today_order.id, ids)

    @patch("crm.views._tbilisi_now")
    def test_map_includes_courier_id(self, tbilisi_now):
        tbilisi_now.return_value = self.now
        courier = User.objects.create_user(username="courier", password="password")
        assigned = self._order(filling="Assigned")
        unassigned = self._order(filling="Unassigned")
        DeliveryTask.objects.create(
            order=assigned,
            status=DeliveryTask.STATUS_WAITING,
            courier=courier,
            assigned_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/map/", {"range": "today"})
        self.assertEqual(response.status_code, 200)
        by_id = {order["id"]: order for order in response.json()["orders"]}
        self.assertEqual(by_id[assigned.id]["courier_id"], courier.id)
        self.assertIsNone(by_id[unassigned.id]["courier_id"])
