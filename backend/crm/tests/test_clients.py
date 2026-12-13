from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import ORDER_PARTY_CODES, grant
from crm.models import Client, CrmOrder
from crm.views import CLIENTS_PAGE_SIZE


def _order(
    *,
    day: date,
    contact: str,
    nickname: str = "",
    cake_price: str = "80.00",
    deleted: bool = False,
) -> CrmOrder:
    return CrmOrder.objects.create(
        date=day,
        contact=contact,
        nickname=nickname,
        fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
        weight="1kg",
        filling="Vanilla",
        cake_price=Decimal(cake_price),
        delivery_price=Decimal("0.00"),
        prepayment=Decimal("0.00"),
        is_paid=False,
        payment_type=CrmOrder.PAYMENT_CASH,
        deleted=deleted,
    )


class CrmClientsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user(username="clients-view", password="password")
        self.editor = User.objects.create_user(username="clients-edit", password="password")
        self.stranger = User.objects.create_user(username="clients-none", password="password")
        grant(self.viewer, "view_clients")
        grant(self.editor, "edit_clients")

    def test_forbidden_without_permission(self):
        self.client.force_authenticate(user=self.stranger)
        response = self.client.get("/api/crm/clients/")
        self.assertEqual(response.status_code, 403)

    def test_view_cannot_patch(self):
        order = _order(day=date(2026, 8, 1), contact="Anna +995555111222")
        self.client.force_authenticate(user=self.viewer)
        response = self.client.patch(
            f"/api/crm/clients/{order.client_id}/",
            {"notes": "secret"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_auto_create_and_expand_without_losing_fields(self):
        first = _order(day=date(2026, 8, 1), contact="Anna Petrova +995555111222", nickname="anny")
        client = Client.objects.get(pk=first.client_id)
        self.assertEqual(client.name, "Anna Petrova")
        self.assertEqual(client.nickname, "anny")
        self.assertIn("anny", client.nicknames)
        client.name = "Anna P."
        client.notes = "VIP"
        client.save(update_fields=["name", "notes", "updated_at"])
        second = _order(
            day=date(2026, 8, 10),
            contact="Anna Petrova +995555111222",
            nickname="anna.p",
        )
        self.assertEqual(second.client_id, first.client_id)
        client.refresh_from_db()
        self.assertEqual(client.name, "Anna P.")
        self.assertEqual(client.nickname, "anny")
        self.assertEqual(client.notes, "VIP")
        self.assertIn("Anna Petrova", client.names)
        self.assertIn("anna.p", client.nicknames)

    def test_merge_clients_sharing_phone(self):
        first = _order(day=date(2026, 8, 1), contact="Anna +995555111222")
        second = _order(day=date(2026, 8, 2), contact="Boris +995555333444")
        self.assertNotEqual(first.client_id, second.client_id)
        bridge = _order(
            day=date(2026, 8, 3),
            contact="Anna +995555111222",
            nickname="Boris +995555333444",
        )
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.client_id, second.client_id)
        self.assertEqual(bridge.client_id, first.client_id)
        self.assertEqual(Client.objects.count(), 1)
        client = Client.objects.get()
        phones = "".join(client.phones)
        self.assertIn("995555111222", phones)
        self.assertIn("995555333444", phones)

    def test_list_filters_sorting_and_pagination(self):
        anna = _order(day=date(2026, 7, 1), contact="Anna Petrova +995555111222")
        _order(day=date(2026, 8, 20), contact="Anna Petrova +995555111222")
        boris = _order(day=date(2026, 8, 5), contact="Boris Ivanov +995555333444", nickname="borya")
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get("/api/crm/clients/", {"name": "Anna"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()["results"]], [anna.client_id])
        phone_response = self.client.get("/api/crm/clients/", {"phone": "555333444"})
        self.assertEqual([row["id"] for row in phone_response.json()["results"]], [boris.client_id])
        orders_response = self.client.get("/api/crm/clients/", {"orders_min": 2})
        self.assertEqual([row["id"] for row in orders_response.json()["results"]], [anna.client_id])
        last_response = self.client.get("/api/crm/clients/", {"last_from": "2026-08-10"})
        self.assertEqual([row["id"] for row in last_response.json()["results"]], [anna.client_id])
        sorted_response = self.client.get("/api/crm/clients/", {"ordering": "name"})
        names = [row["name"] for row in sorted_response.json()["results"]]
        self.assertEqual(names, sorted(names))
        for index in range(CLIENTS_PAGE_SIZE):
            _order(day=date(2026, 9, 1), contact=f"Guest{index:03d}Name +995555{index:06d}")
        page_one = self.client.get("/api/crm/clients/")
        self.assertEqual(page_one.json()["page"], 1)
        self.assertGreater(page_one.json()["pages"], 1)
        self.assertEqual(len(page_one.json()["results"]), CLIENTS_PAGE_SIZE)
        page_two = self.client.get("/api/crm/clients/", {"page": 2})
        self.assertEqual(page_two.json()["page"], 2)
        self.assertGreater(len(page_two.json()["results"]), 0)

    def test_order_payload_includes_client_for_viewers(self):
        order = _order(day=date(2026, 8, 1), contact="Anna Petrova +995555111222")
        grant(self.viewer, "view_orders", *ORDER_PARTY_CODES)
        self.client.force_authenticate(user=self.stranger)
        grant(self.stranger, "view_orders", *ORDER_PARTY_CODES)
        hidden = self.client.get(f"/api/crm/orders/{order.id}/")
        self.assertEqual(hidden.status_code, 200)
        self.assertIsNone(hidden.json()["client_id"])
        self.assertIsNone(hidden.json()["client_name"])
        self.client.force_authenticate(user=self.viewer)
        visible = self.client.get(f"/api/crm/orders/{order.id}/")
        self.assertEqual(visible.status_code, 200)
        self.assertEqual(visible.json()["client_id"], order.client_id)
        self.assertEqual(visible.json()["client_name"], "Anna Petrova")

    def test_detail_and_patch(self):
        order = _order(day=date(2026, 8, 1), contact="Anna Petrova +995555111222", nickname="anny")
        self.client.force_authenticate(user=self.viewer)
        detail = self.client.get(f"/api/crm/clients/{order.client_id}/")
        self.assertEqual(detail.status_code, 200)
        body = detail.json()
        self.assertEqual(body["name"], "Anna Petrova")
        self.assertEqual(body["orders"][0]["id"], order.id)
        self.client.force_authenticate(user=self.editor)
        patched = self.client.patch(
            f"/api/crm/clients/{order.client_id}/",
            {"name": "Anna P.", "notes": "VIP", "phones": ["995555111222", "995555000111"]},
            format="json",
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["name"], "Anna P.")
        self.assertEqual(patched.json()["notes"], "VIP")
        self.assertEqual(patched.json()["phones"], ["995555111222", "995555000111"])
        order.refresh_from_db()
        self.assertEqual(order.contact, "Anna Petrova +995555111222")
