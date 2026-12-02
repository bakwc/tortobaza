import uuid
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework import serializers
from rest_framework.test import APIClient

from accounts.permissions import ORDER_PARTY_CODES, grant
from crm.models import CrmOrder, FinancialAccount, FinancialTransaction
from tortobaza.finance_db import use_finance_db

_TB = ZoneInfo("Asia/Tbilisi")


def _tx(
    account: FinancialAccount,
    day: date,
    amount: Decimal,
    kind: str,
    income_type: str = "",
    expense_type: str = "",
    counterparty: str = "",
    description: str = "",
) -> FinancialTransaction:
    return FinancialTransaction.objects.create(
        account=account,
        date=day,
        amount=amount,
        kind=kind,
        income_type=income_type,
        expense_type=expense_type,
        counterparty_name=counterparty,
        description=description,
    )


class _BusinessScopeClient:
    def __init__(self, client: APIClient):
        self._client = client

    def force_authenticate(self, user):
        self._client.force_authenticate(user=user)

    def get(self, path, data=None, **kwargs):
        params = {"scope": "business"}
        if data:
            params.update(data)
        return self._client.get(path, params, **kwargs)

    def post(self, path, data=None, **kwargs):
        return self._client.post(f"{path}?scope=business", data, **kwargs)

    def put(self, path, data=None, **kwargs):
        return self._client.put(f"{path}?scope=business", data, **kwargs)

    def delete(self, path, data=None, **kwargs):
        return self._client.delete(f"{path}?scope=business", data, **kwargs)


class FinanceTransactionsApiTests(TestCase):
    databases = {"default", "personal"}

    def setUp(self):
        self.client = _BusinessScopeClient(APIClient())
        self.worker = User.objects.create_user(username="worker", password="password")
        self.admin = User.objects.create_user(username="admin", password="password", is_staff=True)
        self.staff = User.objects.create_user(username="staff", password="password", is_staff=True)
        grant(self.admin, "edit_finance", *ORDER_PARTY_CODES)
        self.account = FinancialAccount.objects.create(name="Liberty", kind=FinancialAccount.KIND_BANK)
        self.day = date(2026, 6, 15)

    def test_unauthenticated_access_denied(self):
        response = self.client.get("/api/crm/finance/transactions/")
        self.assertEqual(response.status_code, 403)

    def test_non_staff_access_denied(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get("/api/crm/finance/transactions/")
        self.assertEqual(response.status_code, 403)

    def test_staff_without_finance_admin_denied(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.get("/api/crm/finance/transactions/")
        self.assertEqual(response.status_code, 403)

    def test_day_filter(self):
        inside = _tx(
            self.account,
            self.day,
            Decimal("120.50"),
            FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_ONLINE,
            counterparty="Client",
            description="Cake",
        )
        _tx(self.account, date(2026, 6, 16), Decimal("10.00"), FinancialTransaction.KIND_EXPENSE)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        inside.refresh_from_db()
        self.assertEqual(
            response.json(),
            {
                "date": "2026-06-15",
                "month": None,
                "transactions": [
                    {
                        "id": inside.pk,
                        "date": "2026-06-15",
                        "amount": "120.50",
                        "kind": "income",
                        "income_type": "online",
                        "expense_type": "",
                        "account": {
                            "id": self.account.pk,
                            "name": "Liberty",
                            "kind": "bank",
                            "bank_name": "",
                            "iban": "",
                            "currency": "GEL",
                        },
                        "counterparty_name": "Client",
                        "counterparty_iban": "",
                        "description": "Cake",
                        "external_id": "",
                        "transfer_id": None,
                        "flowwow_order_number": None,
                        "crm_orders": [],
                        "waybills": [],
                        "invoices": [],
                        "matched_account": None,
                        "matched_transaction": None,
                        "created_at": serializers.DateTimeField().to_representation(inside.created_at),
                        "updated_at": serializers.DateTimeField().to_representation(inside.updated_at),
                    }
                ],
            },
        )

    def test_detail_fields(self):
        account = FinancialAccount.objects.create(
            name="TBC",
            kind=FinancialAccount.KIND_BANK,
            bank_name="TBC Bank",
            iban="GE00TB0000000000000001",
            currency="USD",
        )
        transfer_id = uuid.uuid4()
        tx = FinancialTransaction.objects.create(
            account=account,
            date=self.day,
            amount=Decimal("-15.00"),
            kind=FinancialTransaction.KIND_TRANSFER,
            counterparty_name="Supplier",
            counterparty_iban="GE00BG0000000000000002",
            description="Payment",
            external_id="ext-1",
            transfer_id=transfer_id,
        )
        other = _tx(
            self.account,
            self.day,
            Decimal("15.00"),
            FinancialTransaction.KIND_TRANSFER,
            counterparty="TBC",
            description="Incoming",
        )
        tx.matched_transaction = other
        tx.save(update_fields=["matched_transaction"])
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        row = {row["id"]: row for row in response.json()["transactions"]}[tx.pk]
        self.assertEqual(
            row["account"],
            {
                "id": account.pk,
                "name": "TBC",
                "kind": "bank",
                "bank_name": "TBC Bank",
                "iban": "GE00TB0000000000000001",
                "currency": "USD",
            },
        )
        self.assertEqual(row["counterparty_iban"], "GE00BG0000000000000002")
        self.assertEqual(row["external_id"], "ext-1")
        self.assertEqual(row["transfer_id"], str(transfer_id))
        self.assertEqual(
            row["matched_transaction"],
            {
                "id": other.pk,
                "date": "2026-06-15",
                "amount": "15.00",
                "account": {"id": self.account.pk, "name": "Liberty", "currency": "GEL"},
                "counterparty_name": "TBC",
                "description": "Incoming",
            },
        )

    def test_month_filter(self):
        june = _tx(
            self.account,
            self.day,
            Decimal("-40.00"),
            FinancialTransaction.KIND_EXPENSE,
        )
        _tx(self.account, date(2026, 7, 1), Decimal("5.00"), FinancialTransaction.KIND_INCOME)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/", {"month": "2026-06"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data["date"])
        self.assertEqual(data["month"], "2026-06")
        self.assertEqual([row["id"] for row in data["transactions"]], [june.pk])
        self.assertEqual(data["transactions"][0]["amount"], "-40.00")
        self.assertEqual(data["transactions"][0]["kind"], "expense")
        self.assertEqual(data["transactions"][0]["account"]["name"], "Liberty")
        self.assertIsNone(data["transactions"][0]["flowwow_order_number"])
        self.assertEqual(data["transactions"][0]["crm_orders"], [])

    def test_range_filter(self):
        inside = _tx(
            self.account,
            date(2026, 6, 10),
            Decimal("-40.00"),
            FinancialTransaction.KIND_EXPENSE,
        )
        _tx(self.account, date(2026, 6, 9), Decimal("-5.00"), FinancialTransaction.KIND_EXPENSE)
        _tx(self.account, date(2026, 6, 20), Decimal("-5.00"), FinancialTransaction.KIND_EXPENSE)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(
            "/api/crm/finance/transactions/",
            {"start": "2026-06-10", "end": "2026-06-15"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data["date"])
        self.assertIsNone(data["month"])
        self.assertEqual([row["id"] for row in data["transactions"]], [inside.pk])

    def test_flowwow_order_number_and_linked_crm_order(self):
        flowwow = FinancialAccount.objects.create(name="Flowwow", kind=FinancialAccount.KIND_VIRTUAL)
        order = CrmOrder.objects.create(
            date=date(2026, 10, 7),
            contact="Customer",
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("85.00"),
        )
        linked = FinancialTransaction.objects.create(
            account=flowwow,
            date=self.day,
            amount=Decimal("75.00"),
            kind=FinancialTransaction.KIND_INCOME,
            counterparty_name="Flowwow",
            description="Paid by customer",
            external_id="26136332|Paid by customer|2026-06-15 13:00:24|75.00",
        )
        linked.crm_orders.add(order)
        other_account = FinancialTransaction.objects.create(
            account=self.account,
            date=self.day,
            amount=Decimal("10.00"),
            kind=FinancialTransaction.KIND_INCOME,
            external_id="26136332|Paid by customer|2026-06-15 13:00:24|10.00",
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.json()["transactions"]}
        self.assertEqual(rows[linked.pk]["flowwow_order_number"], 26136332)
        self.assertEqual(
            rows[linked.pk]["crm_orders"],
            [
                {
                    "id": order.pk,
                    "date": "2026-10-07",
                    "contact": "Customer",
                    "weight": "1kg",
                    "filling": "Vanilla",
                    "cake_price": "85.00",
                    "delivery_price": "0.00",
                    "prepayment": "0.00",
                }
            ],
        )
        self.assertIsNone(rows[other_account.pk]["flowwow_order_number"])
        self.assertEqual(rows[other_account.pk]["crm_orders"], [])

    def test_linked_crm_order_hides_contact_without_permission(self):
        limited = User.objects.create_user(username="limited", password="password")
        grant(limited, "edit_finance")
        order = CrmOrder.objects.create(
            date=date(2026, 10, 7),
            contact="Customer",
            weight="1kg",
            filling="Vanilla",
            cake_price=Decimal("85.00"),
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
        )
        linked = FinancialTransaction.objects.create(
            account=self.account,
            date=self.day,
            amount=Decimal("75.00"),
            kind=FinancialTransaction.KIND_INCOME,
        )
        linked.crm_orders.add(order)
        self.client.force_authenticate(user=limited)
        response = self.client.get("/api/crm/finance/transactions/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.json()["transactions"]}
        self.assertEqual(rows[linked.pk]["crm_orders"][0]["contact"], "")

    def test_matched_transfer_returns_other_side_account(self):
        bog = FinancialAccount.objects.create(name="BOG", kind=FinancialAccount.KIND_BANK)
        outgoing = _tx(self.account, self.day, Decimal("-50.00"), FinancialTransaction.KIND_TRANSFER)
        incoming = _tx(bog, self.day, Decimal("50.00"), FinancialTransaction.KIND_TRANSFER)
        outgoing.matched_transaction = incoming
        outgoing.save(update_fields=["matched_transaction"])
        incoming.matched_transaction = outgoing
        incoming.save(update_fields=["matched_transaction"])
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.json()["transactions"]}
        self.assertEqual(
            rows[outgoing.pk]["matched_account"],
            {"id": bog.pk, "name": "BOG", "currency": "GEL"},
        )
        self.assertEqual(
            rows[incoming.pk]["matched_account"],
            {"id": self.account.pk, "name": "Liberty", "currency": "GEL"},
        )

    def test_default_today_tbilisi(self):
        today = timezone.now().astimezone(_TB).date()
        today_tx = _tx(self.account, today, Decimal("1.00"), FinancialTransaction.KIND_INCOME)
        _tx(self.account, date(2020, 1, 1), Decimal("9.00"), FinancialTransaction.KIND_INCOME)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/transactions/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["date"], today.isoformat())
        self.assertIsNone(data["month"])
        self.assertEqual([row["id"] for row in data["transactions"]], [today_tx.pk])

    def test_create_unauthenticated_access_denied(self):
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "income", "10.00", "cash", "", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_create_non_staff_access_denied(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "income", "10.00", "cash", "", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_create_income(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "income", "120.50", "online", "", "none", None, None, "Client", "", "Cake"),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        tx = FinancialTransaction.objects.get()
        self.assertEqual(response.json()["id"], tx.pk)
        self.assertEqual(response.json()["amount"], "120.50")
        self.assertEqual(response.json()["kind"], "income")
        self.assertEqual(response.json()["income_type"], "online")
        self.assertEqual(response.json()["expense_type"], "")
        self.assertEqual(response.json()["counterparty_name"], "Client")
        self.assertEqual(response.json()["description"], "Cake")
        self.assertEqual(response.json()["external_id"], "")
        self.assertIsNone(response.json()["transfer_id"])
        self.assertIsNone(response.json()["matched_transaction"])

    def test_create_expense(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "expense", "-40.00", "", "rent", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["kind"], "expense")
        self.assertEqual(response.json()["expense_type"], "rent")
        self.assertEqual(response.json()["income_type"], "")
        self.assertEqual(response.json()["amount"], "-40.00")

    def test_reject_income_type_on_expense(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "expense", "-40.00", "cash", "rent", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_create_transfer_without_pair(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(self.account.pk, "transfer", "-15.00", "", "", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        tx = FinancialTransaction.objects.get()
        self.assertEqual(tx.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertIsNone(tx.matched_transaction_id)
        self.assertIsNone(response.json()["matched_transaction"])

    def test_create_transfer_with_counterpart(self):
        other = FinancialAccount.objects.create(name="Cash", kind=FinancialAccount.KIND_CASH)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(
                self.account.pk,
                "transfer",
                "-20.00",
                "",
                "",
                "create",
                None,
                {"account_id": other.pk, "date": "2026-06-16", "amount": "18.00"},
                "",
                "",
                "Move",
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        tx = FinancialTransaction.objects.get(pk=response.json()["id"])
        counterpart = tx.matched_transaction
        self.assertEqual(counterpart.account_id, other.pk)
        self.assertEqual(counterpart.date, date(2026, 6, 16))
        self.assertEqual(counterpart.amount, Decimal("18.00"))
        self.assertEqual(counterpart.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertEqual(counterpart.description, "Move")
        self.assertEqual(counterpart.counterparty_name, "")
        self.assertEqual(counterpart.income_type, "")
        self.assertEqual(counterpart.expense_type, "")
        self.assertEqual(counterpart.matched_transaction_id, tx.pk)
        self.assertEqual(response.json()["matched_transaction"]["id"], counterpart.pk)
        self.assertEqual(response.json()["matched_account"]["id"], other.pk)

    def test_create_transfer_rejects_same_account(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(
                self.account.pk,
                "transfer",
                "-20.00",
                "",
                "",
                "create",
                None,
                {"account_id": self.account.pk, "date": "2026-06-15", "amount": "20.00"},
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_create_transfer_links_existing(self):
        other = _tx(
            self.account,
            self.day,
            Decimal("15.00"),
            FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_CASH,
        )
        cash = FinancialAccount.objects.create(name="Cash", kind=FinancialAccount.KIND_CASH)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(cash.pk, "transfer", "-15.00", "", "", "link", other.pk, None),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        tx = FinancialTransaction.objects.get(pk=response.json()["id"])
        other.refresh_from_db()
        self.assertEqual(tx.matched_transaction_id, other.pk)
        self.assertEqual(other.matched_transaction_id, tx.pk)
        self.assertEqual(other.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertEqual(other.income_type, "")
        self.assertEqual(other.expense_type, "")

    def test_update_fields(self):
        tx = FinancialTransaction.objects.create(
            account=self.account,
            date=self.day,
            amount=Decimal("10.00"),
            kind=FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_CASH,
            external_id="ext-keep",
            description="Old",
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(self.account.pk, "expense", "-8.00", "", "taxi", "none", None, None, "Driver", "", "Taxi"),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        tx.refresh_from_db()
        self.assertEqual(tx.amount, Decimal("-8.00"))
        self.assertEqual(tx.kind, FinancialTransaction.KIND_EXPENSE)
        self.assertEqual(tx.expense_type, FinancialTransaction.EXPENSE_TAXI)
        self.assertEqual(tx.income_type, "")
        self.assertEqual(tx.description, "Taxi")
        self.assertEqual(tx.counterparty_name, "Driver")
        self.assertEqual(tx.external_id, "ext-keep")
        self.assertIsNone(tx.transfer_id)

    def test_update_unlinks_pair(self):
        other_account = FinancialAccount.objects.create(name="Cash", kind=FinancialAccount.KIND_CASH)
        tx = _tx(self.account, self.day, Decimal("-50.00"), FinancialTransaction.KIND_TRANSFER)
        other = _tx(other_account, self.day, Decimal("50.00"), FinancialTransaction.KIND_TRANSFER)
        tx.matched_transaction = other
        other.matched_transaction = tx
        tx.save(update_fields=["matched_transaction"])
        other.save(update_fields=["matched_transaction"])
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(self.account.pk, "expense", "-50.00", "", "fees", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        tx.refresh_from_db()
        other.refresh_from_db()
        self.assertIsNone(tx.matched_transaction_id)
        self.assertIsNone(other.matched_transaction_id)
        self.assertEqual(other.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertTrue(FinancialTransaction.objects.filter(pk=other.pk).exists())

    def test_update_relinks_pair(self):
        cash = FinancialAccount.objects.create(name="Cash", kind=FinancialAccount.KIND_CASH)
        bog = FinancialAccount.objects.create(name="BOG", kind=FinancialAccount.KIND_BANK)
        tx = _tx(self.account, self.day, Decimal("-50.00"), FinancialTransaction.KIND_TRANSFER)
        previous = _tx(cash, self.day, Decimal("50.00"), FinancialTransaction.KIND_TRANSFER)
        nxt = _tx(
            bog,
            self.day,
            Decimal("40.00"),
            FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_TRANSFER,
        )
        tx.matched_transaction = previous
        previous.matched_transaction = tx
        tx.save(update_fields=["matched_transaction"])
        previous.save(update_fields=["matched_transaction"])
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(self.account.pk, "transfer", "-50.00", "", "", "link", nxt.pk, None),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        tx.refresh_from_db()
        previous.refresh_from_db()
        nxt.refresh_from_db()
        self.assertEqual(tx.matched_transaction_id, nxt.pk)
        self.assertEqual(nxt.matched_transaction_id, tx.pk)
        self.assertIsNone(previous.matched_transaction_id)
        self.assertEqual(nxt.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertEqual(nxt.income_type, "")

    def test_delete_removes_transaction_and_unlinks_pair(self):
        other_account = FinancialAccount.objects.create(name="Cash", kind=FinancialAccount.KIND_CASH)
        tx = _tx(self.account, self.day, Decimal("-50.00"), FinancialTransaction.KIND_TRANSFER)
        other = _tx(other_account, self.day, Decimal("50.00"), FinancialTransaction.KIND_TRANSFER)
        tx.matched_transaction = other
        other.matched_transaction = tx
        tx.save(update_fields=["matched_transaction"])
        other.save(update_fields=["matched_transaction"])
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f"/api/crm/finance/transactions/{tx.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(FinancialTransaction.objects.filter(pk=tx.pk).exists())
        other.refresh_from_db()
        self.assertIsNone(other.matched_transaction_id)

    def test_update_rejects_self_link(self):
        tx = _tx(self.account, self.day, Decimal("-50.00"), FinancialTransaction.KIND_TRANSFER)
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(self.account.pk, "transfer", "-50.00", "", "", "link", tx.pk, None),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        tx.refresh_from_db()
        self.assertIsNone(tx.matched_transaction_id)
        self.assertEqual(tx.kind, FinancialTransaction.KIND_TRANSFER)

    def test_order_search_by_number_prefix(self):
        match = CrmOrder.objects.create(
            pk=150,
            date=date(2026, 10, 7),
            contact="Ann\n555",
            cake_price=Decimal("40.00"),
            delivery_price=Decimal("10.00"),
            prepayment=Decimal("5.00"),
        )
        CrmOrder.objects.create(
            pk=250,
            date=date(2026, 10, 8),
            contact="Other",
            cake_price=Decimal("1.00"),
        )
        CrmOrder.objects.create(
            pk=151,
            date=date(2026, 10, 9),
            contact="Gone",
            cake_price=Decimal("2.00"),
            deleted=True,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/finance/orders/search/", {"q": "15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [
                {
                    "id": match.pk,
                    "date": "2026-10-07",
                    "contact": "Ann\n555",
                    "cake_price": "40.00",
                    "delivery_price": "10.00",
                    "prepayment": "5.00",
                }
            ],
        )
        blank = self.client.get("/api/crm/finance/orders/search/", {"q": "abc"})
        self.assertEqual(blank.status_code, 200)
        self.assertEqual(blank.json(), [])

    def test_order_search_hides_contact_without_permission(self):
        limited = User.objects.create_user(username="limited-search", password="password")
        grant(limited, "edit_finance")
        CrmOrder.objects.create(
            pk=160,
            date=date(2026, 10, 7),
            contact="Secret",
            cake_price=Decimal("40.00"),
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
        )
        self.client.force_authenticate(user=limited)
        response = self.client.get("/api/crm/finance/orders/search/", {"q": "160"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["contact"], "")

    def test_create_links_orders(self):
        first = CrmOrder.objects.create(
            pk=170,
            date=date(2026, 10, 1),
            contact="A",
            cake_price=Decimal("10.00"),
        )
        second = CrmOrder.objects.create(
            pk=171,
            date=date(2026, 10, 2),
            contact="B",
            cake_price=Decimal("20.00"),
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(
                self.account.pk,
                "income",
                "30.00",
                "cash",
                "",
                "none",
                None,
                None,
                crm_order_ids=[first.pk, first.pk, second.pk],
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        tx = FinancialTransaction.objects.get(pk=response.json()["id"])
        self.assertEqual(set(tx.crm_orders.values_list("pk", flat=True)), {first.pk, second.pk})
        self.assertEqual(tx.crm_orders.count(), 2)

    def test_update_sets_and_clears_orders(self):
        kept = CrmOrder.objects.create(
            pk=180,
            date=date(2026, 10, 1),
            contact="Kept",
            cake_price=Decimal("10.00"),
        )
        dropped = CrmOrder.objects.create(
            pk=181,
            date=date(2026, 10, 2),
            contact="Dropped",
            cake_price=Decimal("11.00"),
        )
        added = CrmOrder.objects.create(
            pk=182,
            date=date(2026, 10, 3),
            contact="Added",
            cake_price=Decimal("12.00"),
        )
        tx = _tx(self.account, self.day, Decimal("10.00"), FinancialTransaction.KIND_INCOME)
        tx.crm_orders.add(kept, dropped)
        self.client.force_authenticate(user=self.admin)
        response = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(
                self.account.pk,
                "income",
                "10.00",
                "cash",
                "",
                "none",
                None,
                None,
                crm_order_ids=[kept.pk, added.pk],
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(tx.crm_orders.values_list("pk", flat=True)), {kept.pk, added.pk})
        cleared = self.client.put(
            f"/api/crm/finance/transactions/{tx.pk}/",
            _body(self.account.pk, "income", "10.00", "cash", "", "none", None, None, crm_order_ids=[]),
            format="json",
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(tx.crm_orders.count(), 0)

    def test_write_rejects_unknown_order(self):
        deleted = CrmOrder.objects.create(
            pk=190,
            date=date(2026, 10, 1),
            contact="Gone",
            cake_price=Decimal("10.00"),
            deleted=True,
        )
        self.client.force_authenticate(user=self.admin)
        deleted_response = self.client.post(
            "/api/crm/finance/transactions/",
            _body(
                self.account.pk,
                "income",
                "10.00",
                "cash",
                "",
                "none",
                None,
                None,
                crm_order_ids=[deleted.pk],
            ),
            format="json",
        )
        self.assertEqual(deleted_response.status_code, 400)
        missing = self.client.post(
            "/api/crm/finance/transactions/",
            _body(
                self.account.pk,
                "income",
                "10.00",
                "cash",
                "",
                "none",
                None,
                None,
                crm_order_ids=[999999],
            ),
            format="json",
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(FinancialTransaction.objects.count(), 0)


def _body(
    account_id: int,
    kind: str,
    amount: str,
    income_type: str,
    expense_type: str,
    transfer_pair: str,
    matched_transaction_id: int | None,
    counterpart: dict | None,
    counterparty_name: str = "",
    counterparty_iban: str = "",
    description: str = "",
    day: str = "2026-06-15",
    crm_order_ids: list[int] | None = None,
) -> dict:
    return {
        "date": day,
        "account_id": account_id,
        "amount": amount,
        "kind": kind,
        "income_type": income_type,
        "expense_type": expense_type,
        "counterparty_name": counterparty_name,
        "counterparty_iban": counterparty_iban,
        "description": description,
        "crm_order_ids": [] if crm_order_ids is None else crm_order_ids,
        "transfer_pair": transfer_pair,
        "matched_transaction_id": matched_transaction_id,
        "counterpart": counterpart,
    }


class FinanceScopeIsolationTests(TestCase):
    databases = {"default", "personal"}

    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username="admin", password="password", is_staff=True)
        grant(self.admin, "edit_finance")
        self.client.force_authenticate(user=self.admin)
        self.business_account = FinancialAccount.objects.create(
            name="Business",
            kind=FinancialAccount.KIND_BANK,
        )
        self.business_tx = FinancialTransaction.objects.create(
            account=self.business_account,
            date=date(2026, 6, 15),
            amount=Decimal("9.00"),
            kind=FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_CASH,
        )
        with use_finance_db("personal"):
            self.personal_account = FinancialAccount.objects.create(
                name="Personal",
                kind=FinancialAccount.KIND_CASH,
            )
            self.personal_tx = FinancialTransaction.objects.create(
                account=self.personal_account,
                date=date(2026, 6, 15),
                amount=Decimal("5.00"),
                kind=FinancialTransaction.KIND_EXPENSE,
                expense_type=FinancialTransaction.EXPENSE_RENT,
            )

    def test_business_hides_personal(self):
        response = self.client.get(
            "/api/crm/finance/transactions/",
            {"date": "2026-06-15", "scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["account"]["name"] for row in response.json()["transactions"]],
            ["Business"],
        )

    def test_personal_hides_business(self):
        response = self.client.get(
            "/api/crm/finance/transactions/",
            {"date": "2026-06-15", "scope": "personal"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["account"]["name"] for row in response.json()["transactions"]],
            ["Personal"],
        )

    def test_accounts_are_isolated(self):
        self.business_account.opening_balance = Decimal("100.00")
        self.business_account.save(update_fields=["opening_balance"])
        FinancialTransaction.objects.create(
            account=self.business_account,
            date=date(2026, 6, 16),
            amount=Decimal("-3.00"),
            kind=FinancialTransaction.KIND_EXPENSE,
            expense_type=FinancialTransaction.EXPENSE_RENT,
        )
        business = self.client.get("/api/crm/finance/accounts/", {"scope": "business"})
        personal = self.client.get("/api/crm/finance/accounts/", {"scope": "personal"})
        self.assertEqual(business.status_code, 200)
        self.assertEqual(personal.status_code, 200)
        self.assertEqual([row["name"] for row in business.json()], ["Business"])
        self.assertEqual([row["name"] for row in personal.json()], ["Personal"])
        self.assertEqual(business.json()[0]["expected_balance"], "106.00")

    def test_create_personal_not_visible_in_business(self):
        response = self.client.post(
            "/api/crm/finance/transactions/?scope=personal",
            _body(self.personal_account.pk, "expense", "-3.00", "", "rent", "none", None, None),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        business = self.client.get(
            "/api/crm/finance/transactions/",
            {"date": "2026-06-15", "scope": "business"},
        )
        personal = self.client.get(
            "/api/crm/finance/transactions/",
            {"date": "2026-06-15", "scope": "personal"},
        )
        self.assertEqual(
            [row["amount"] for row in business.json()["transactions"]],
            ["9.00"],
        )
        self.assertEqual(
            sorted(row["amount"] for row in personal.json()["transactions"]),
            ["-3.00", "5.00"],
        )

    def test_missing_scope(self):
        response = self.client.get("/api/crm/finance/transactions/")
        self.assertEqual(response.status_code, 400)

    def test_invalid_scope(self):
        response = self.client.get("/api/crm/finance/transactions/", {"scope": "other"})
        self.assertEqual(response.status_code, 400)
