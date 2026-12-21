from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderSms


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
            {"lat": 41.7151, "lng": 44.8271},
            format="json",
        )

    @patch("crm.views.send_sms", return_value="ok")
    def test_sends_to_georgian_recipient(self, send_sms):
        response = self.notify()
        self.assertEqual(response.status_code, 200)
        send_sms.assert_called_once_with(
            "599875273",
            "Курьер прибыл maps.google.com/?q=41.7151,44.8271 машина CW260CW",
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
