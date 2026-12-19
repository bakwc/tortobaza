from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from crm.models import CrmOrder
from delivery.reminders import send_courier_reminders
from delivery.tasks import assign_order, sync_order
from delivery.tests.helpers import make_courier, make_order


class CourierReminderTests(TestCase):
    def setUp(self):
        self.send_patcher = patch("delivery.reminders.send_to_user")
        self.send = self.send_patcher.start()
        self.addCleanup(self.send_patcher.stop)
        self.task_send = patch("delivery.tasks.send_to_user")
        self.task_send.start()
        self.addCleanup(self.task_send.stop)
        self.manager = User.objects.create_user(username="manager", password="password")
        self.courier = make_courier("courier")
        self.order = make_order()
        self.task = assign_order(self.order.pk, self.courier.id, self.manager)
        self.pickup = self.task.pickup_at

    def test_slots_from_thirty_minutes_before_pickup(self):
        send_courier_reminders(self.pickup - timedelta(minutes=31))
        self.send.assert_not_called()
        send_courier_reminders(self.pickup - timedelta(minutes=30))
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.send.call_args.args[1]["type"], "reminder")
        send_courier_reminders(self.pickup - timedelta(minutes=30))
        self.assertEqual(self.send.call_count, 1)
        send_courier_reminders(self.pickup - timedelta(minutes=20))
        self.assertEqual(self.send.call_count, 2)
        send_courier_reminders(self.pickup - timedelta(minutes=10))
        self.assertEqual(self.send.call_count, 3)
        send_courier_reminders(self.pickup)
        self.assertEqual(self.send.call_count, 4)
        send_courier_reminders(self.pickup + timedelta(minutes=10))
        self.assertEqual(self.send.call_count, 5)

    def test_pickup_change_resets_and_delivered_stops(self):
        send_courier_reminders(self.pickup - timedelta(minutes=30))
        self.assertEqual(self.send.call_count, 1)
        self.order.time_start = self.order.time_start.replace(hour=15)
        self.order.save(update_fields=["time_start", "updated_at"])
        sync_order(self.order.pk)
        self.task.refresh_from_db()
        send_courier_reminders(self.task.pickup_at - timedelta(minutes=30))
        self.assertEqual(self.send.call_count, 2)
        self.order.status = CrmOrder.STATUS_DELIVERED
        self.order.save(update_fields=["status", "updated_at"])
        sync_order(self.order.pk)
        send_courier_reminders(self.task.pickup_at + timedelta(minutes=40))
        self.assertEqual(self.send.call_count, 2)
