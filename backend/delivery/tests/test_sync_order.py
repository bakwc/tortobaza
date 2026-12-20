from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderItem
from crm.order_status import set_order_status
from delivery.models import DeliveryTask
from delivery.tasks import assign_order, sync_order, unassign_task
from delivery.tests.helpers import make_courier, make_order, make_work_day
from menu.models import TechCard

_TB = ZoneInfo("Asia/Tbilisi")


class SyncOrderTests(TestCase):
    def setUp(self):
        self.send_patcher = patch("delivery.tasks.send_to_user")
        self.send = self.send_patcher.start()
        self.addCleanup(self.send_patcher.stop)

    def test_unassigned_order_creates_no_task(self):
        order = make_order()
        sync_order(order.pk)
        self.assertFalse(DeliveryTask.objects.filter(order=order).exists())
        order.refresh_from_db()
        self.assertIsNone(order.delivered_by_id)
        self.send.assert_not_called()

    def test_auto_assign_creates_task_for_single_working_courier(self):
        courier = make_courier("courier")
        make_work_day(courier, date(2026, 10, 24))
        order = make_order()
        with self.captureOnCommitCallbacks(execute=True):
            sync_order(order.pk)
        task = DeliveryTask.objects.get(order=order)
        self.assertEqual(task.courier_id, courier.id)
        self.assertEqual(task.status, DeliveryTask.STATUS_WAITING)
        self.assertIsNone(task.assigned_by_id)
        order.refresh_from_db()
        self.assertEqual(order.delivered_by_id, courier.id)
        self.send.assert_called_with(courier.id, {"type": "sync"})

    def test_auto_assign_skips_when_two_working_couriers(self):
        first = make_courier("one")
        second = make_courier("two")
        make_work_day(first, date(2026, 10, 24))
        make_work_day(second, date(2026, 10, 24))
        order = make_order()
        sync_order(order.pk)
        self.assertFalse(DeliveryTask.objects.filter(order=order).exists())

    def test_manager_assign_creates_task_and_delivered_by(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order()
        task = assign_order(order.pk, courier.id, manager)
        self.assertEqual(task.courier_id, courier.id)
        self.assertEqual(task.assigned_by_id, manager.id)
        order.refresh_from_db()
        self.assertEqual(order.delivered_by_id, courier.id)

    def test_unassign_deletes_task_and_clears_delivered_by(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order()
        task = assign_order(order.pk, courier.id, manager)
        self.send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            unassign_task(task.pk)
        self.assertFalse(DeliveryTask.objects.filter(order=order).exists())
        order.refresh_from_db()
        self.assertIsNone(order.delivered_by_id)
        self.send.assert_called_with(courier.id, {"type": "sync"})
        sync_order(order.pk)
        self.assertFalse(DeliveryTask.objects.filter(order=order).exists())

    def test_status_mapping_and_rollback(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order(status=CrmOrder.STATUS_READY)
        assign_order(order.pk, courier.id, manager)
        task = DeliveryTask.objects.get(order=order)
        self.assertEqual(task.status, DeliveryTask.STATUS_WAITING)
        order.status = CrmOrder.STATUS_CLIENT_APPROVED
        order.save(update_fields=["status", "updated_at"])
        sync_order(order.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, DeliveryTask.STATUS_TO_DELIVER)
        order.status = CrmOrder.STATUS_IN_DELIVERY
        order.save(update_fields=["status", "updated_at"])
        sync_order(order.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, DeliveryTask.STATUS_IN_DELIVERY)
        order.status = CrmOrder.STATUS_READY
        order.save(update_fields=["status", "updated_at"])
        sync_order(order.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, DeliveryTask.STATUS_WAITING)
        order.refresh_from_db()
        self.assertEqual(order.delivered_by_id, courier.id)

    def test_pickup_at_change_resets_reminders(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order()
        task = assign_order(order.pk, courier.id, manager)
        task.last_reminder_slot = 2
        task.save(update_fields=["last_reminder_slot"])
        order.time_start = time(15, 0)
        order.time_end = time(16, 0)
        order.delivery_duration_seconds = None
        order.save(update_fields=["time_start", "time_end", "delivery_duration_seconds", "updated_at"])
        sync_order(order.pk)
        task.refresh_from_db()
        self.assertIsNone(task.last_reminder_slot)

    def test_repeat_sync_does_not_push_when_hash_unchanged(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order()
        assign_order(order.pk, courier.id, manager)
        self.send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            sync_order(order.pk)
        self.send.assert_not_called()

    def test_item_change_pushes_sync(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order()
        assign_order(order.pk, courier.id, manager)
        self.send.reset_mock()
        cake = TechCard.objects.create(name="Honey cake", kind=TechCard.KIND_PIECE, basis_quantity=1)
        CrmOrderItem.objects.create(
            order=order,
            tech_card=cake,
            quantity=1,
            price=Decimal("120.00"),
        )
        with self.captureOnCommitCallbacks(execute=True):
            sync_order(order.pk)
        self.send.assert_called_with(courier.id, {"type": "sync"})

    def test_reassign_pushes_both_couriers(self):
        manager = User.objects.create_user(username="manager", password="password")
        first = make_courier("one")
        second = make_courier("two")
        order = make_order()
        assign_order(order.pk, first.id, manager)
        self.send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            assign_order(order.pk, second.id, manager)
        notified = {call.args[0] for call in self.send.call_args_list}
        self.assertEqual(notified, {first.id, second.id})

    def test_crm_status_change_updates_only_task(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        order = make_order(status=CrmOrder.STATUS_CLIENT_APPROVED)
        assign_order(order.pk, courier.id, manager)
        set_order_status(order.pk, CrmOrder.STATUS_IN_DELIVERY, courier, "crm")
        sync_order(order.pk)
        order.refresh_from_db()
        self.assertEqual(order.status, CrmOrder.STATUS_IN_DELIVERY)
        self.assertEqual(order.delivered_by_id, courier.id)
        task = DeliveryTask.objects.get(order=order)
        self.assertEqual(task.status, DeliveryTask.STATUS_IN_DELIVERY)

    def test_delivered_keeps_assigned_courier(self):
        manager = User.objects.create_user(username="manager", password="password")
        courier = make_courier("courier")
        other = make_courier("other")
        order = make_order(status=CrmOrder.STATUS_IN_DELIVERY)
        assign_order(order.pk, courier.id, manager)
        set_order_status(order.pk, CrmOrder.STATUS_DELIVERED, other, "crm")
        sync_order(order.pk)
        order.refresh_from_db()
        self.assertEqual(order.delivered_by_id, courier.id)
        task = DeliveryTask.objects.get(order=order)
        self.assertEqual(task.status, DeliveryTask.STATUS_DELIVERED)
        self.assertEqual(task.courier_id, courier.id)


class CrmScheduleOrderSyncTests(TestCase):
    def setUp(self):
        self.send_patcher = patch("delivery.tasks.send_to_user")
        self.send = self.send_patcher.start()
        self.addCleanup(self.send_patcher.stop)
        self.client = APIClient()
        self.user = User.objects.create_user(username="editor", password="password")
        grant(self.user, "edit_orders")
        self.client.force_authenticate(user=self.user)

    def test_patch_client_approved_updates_task_before_response(self):
        courier = make_courier("courier")
        order = make_order(status=CrmOrder.STATUS_READY)
        assign_order(order.pk, courier.id, self.user)
        response = self.client.patch(
            f"/api/crm/orders/{order.id}/",
            {"status": CrmOrder.STATUS_CLIENT_APPROVED},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        task = DeliveryTask.objects.get(order=order)
        self.assertEqual(task.status, DeliveryTask.STATUS_TO_DELIVER)

    def test_fcm_push_sent_only_after_commit(self):
        courier = make_courier("courier")
        order = make_order(status=CrmOrder.STATUS_READY)
        assign_order(order.pk, courier.id, self.user)
        self.send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                set_order_status(order.pk, CrmOrder.STATUS_CLIENT_APPROVED, self.user, "crm")
                self.send.assert_not_called()
            self.send.assert_not_called()
        self.send.assert_called_with(courier.id, {"type": "sync"})

    def test_create_update_delete_schedule_order_sync(self):
        with patch("crm.views.sync_order_delivery") as scheduled:
            created = self.client.post(
                "/api/crm/orders/",
                {
                    "date": "2026-10-24",
                    "time_start": "13:00",
                    "contact": "Customer",
                    "delivery_address": "Rustaveli 1",
                    "fulfillment_type": "delivery",
                    "weight": "2kg",
                    "filling": "Vanilla",
                    "cake_price": "120.00",
                },
            )
            self.assertEqual(created.status_code, 201)
            order_id = created.json()["id"]
            scheduled.assert_called_with(order_id)
            scheduled.reset_mock()
            patched = self.client.patch(
                f"/api/crm/orders/{order_id}/",
                {"is_paid": True, "payment_type": "cash"},
                format="json",
            )
            self.assertEqual(patched.status_code, 200)
            scheduled.assert_called_with(order_id)
            scheduled.reset_mock()
            deleted = self.client.delete(f"/api/crm/orders/{order_id}/")
            self.assertEqual(deleted.status_code, 204)
            scheduled.assert_called_with(order_id)
