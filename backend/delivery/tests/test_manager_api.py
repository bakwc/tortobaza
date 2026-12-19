from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from crm.models import CrmOrder
from delivery.models import DeliveryTask
from delivery.tests.helpers import make_courier, make_order


class ManagerDeliveryApiTests(TestCase):
    def setUp(self):
        self.send_patcher = patch("delivery.tasks.send_to_user")
        self.send_patcher.start()
        self.addCleanup(self.send_patcher.stop)
        self.client = APIClient()
        self.manager = User.objects.create_user(username="manager", password="password")
        grant(self.manager, "edit_delivery", "edit_orders")
        self.courier = make_courier("courier")
        UserProfile.objects.create(user=self.manager, is_active_courier=False, internal_name="Manager")
        self.order = make_order(status=CrmOrder.STATUS_CLIENT_APPROVED)

    def test_assign_list_reassign_unassign(self):
        self.client.force_authenticate(user=self.manager)
        assigned = self.client.post(
            f"/api/delivery/orders/{self.order.id}/assign/",
            {"courier_id": self.courier.id},
            format="json",
        )
        self.assertEqual(assigned.status_code, 200)
        task_id = assigned.json()["id"]
        listed = self.client.get("/api/delivery/tasks/", {"date": "2026-10-24"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["tasks"]), 1)
        other = make_courier("other")
        patched = self.client.patch(
            f"/api/delivery/tasks/{task_id}/",
            {"courier_id": other.id},
            format="json",
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["courier_id"], other.id)
        cleared = self.client.patch(
            f"/api/delivery/tasks/{task_id}/",
            {"courier_id": None},
            format="json",
        )
        self.assertEqual(cleared.status_code, 204)
        self.assertFalse(DeliveryTask.objects.filter(order=self.order).exists())
        self.order.refresh_from_db()
        self.assertIsNone(self.order.delivered_by_id)

    def test_couriers_list_puts_active_couriers_first(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.get("/api/delivery/couriers/", {"date": "2026-10-24"})
        self.assertEqual(response.status_code, 200)
        rows = response.json()["couriers"]
        self.assertTrue(rows[0]["is_active_courier"])
        self.assertFalse(rows[-1]["is_active_courier"])

    def test_patch_in_delivery_by_active_courier_assigns_self(self):
        UserProfile.objects.filter(user=self.courier).update(is_active_courier=True)
        grant(self.courier, "view_orders", "set_order_delivery_status_in_delivery")
        self.client.force_authenticate(user=self.courier)
        response = self.client.patch(
            f"/api/crm/orders/{self.order.id}/",
            {"status": CrmOrder.STATUS_IN_DELIVERY},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.delivered_by_id, self.courier.id)
        from delivery.tasks import sync_order

        sync_order(self.order.pk)
        self.assertTrue(DeliveryTask.objects.filter(order=self.order, courier=self.courier).exists())

    def test_patch_in_delivery_by_non_courier_without_assignment_is_400(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.patch(
            f"/api/crm/orders/{self.order.id}/",
            {"status": CrmOrder.STATUS_IN_DELIVERY},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, CrmOrder.STATUS_CLIENT_APPROVED)
