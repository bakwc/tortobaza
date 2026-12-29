from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.internal_transfers import BOG_BANK_NAME
from crm.liberty_statement import TERMINAL_PREFIX
from crm.models import CrmOrder, ExchangeRateSnapshot, FinancialAccount, FinancialTransaction
from crm.tbank_order_links import BANK_NAME as TBANK_BANK_NAME
from tortobaza.finance_db import use_finance_db

_TB = ZoneInfo("Asia/Tbilisi")


def _order(**kwargs) -> CrmOrder:
    fields = {
        "date": date(2026, 6, 2),
        "contact": "Recipient",
        "cake_price": Decimal("80.00"),
        "delivery_price": Decimal("10.00"),
        "prepayment": Decimal("0.00"),
        "is_paid": True,
        "payment_type": CrmOrder.PAYMENT_BOG,
        "payment_date": date(2026, 6, 1),
        "time_start": time(14, 0),
        "time_end": time(16, 0),
    }
    fields.update(kwargs)
    return CrmOrder.objects.create(**fields)


def _income(account: FinancialAccount, day: date, amount: str) -> FinancialTransaction:
    return FinancialTransaction.objects.create(
        account=account,
        date=day,
        amount=Decimal(amount),
        kind=FinancialTransaction.KIND_INCOME,
        income_type=FinancialTransaction.INCOME_TRANSFER,
    )


def _created(order: CrmOrder, day: date) -> None:
    CrmOrder.objects.filter(pk=order.pk).update(
        created_at=datetime(day.year, day.month, day.day, 12, 0, tzinfo=_TB)
    )
    order.refresh_from_db()


class FinanceOrderLinksApiTests(TestCase):
    databases = {"default", "personal"}

    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username="admin", password="password")
        grant(self.admin, "view_finance", "view_order_delivery_contacts")
        self.client.force_authenticate(user=self.admin)
        self.account = FinancialAccount.objects.create(name="BOG", kind=FinancialAccount.KIND_BANK)

    def test_without_permission_is_denied(self):
        stranger = User.objects.create_user(username="stranger", password="password")
        self.client.force_authenticate(user=stranger)
        response = self.client.get("/api/crm/finance/order-links/", {"month": "2026-06", "scope": "business"})
        self.assertEqual(response.status_code, 403)

    def test_month_lists_linked_and_unlinked_and_hides_deleted(self):
        linked = _order()
        tx = _income(self.account, date(2026, 6, 1), "90.00")
        tx.crm_orders.add(linked)
        unlinked = _order(
            date=date(2026, 6, 10),
            contact="Later",
            is_paid=False,
            payment_type=CrmOrder.PAYMENT_CASH,
            payment_date=None,
            time_start=None,
            time_end=None,
            when_ready=True,
        )
        _order(date=date(2026, 6, 5), deleted=True)
        _order(date=date(2026, 5, 31))
        response = self.client.get(
            "/api/crm/finance/order-links/",
            {"month": "2026-06", "scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "month": "2026-06",
                "orders": [
                    {
                        "id": linked.pk,
                        "date": "2026-06-02",
                        "time_start": "14:00:00",
                        "time_end": "16:00:00",
                        "when_ready": False,
                        "contact": "Recipient",
                        "cake_price": "80.00",
                        "delivery_price": "10.00",
                        "prepayment": "0.00",
                        "is_paid": True,
                        "payment_type": "bog",
                        "payment_date": "2026-06-01",
                        "transactions": [
                            {
                                "id": tx.pk,
                                "date": "2026-06-01",
                                "amount": "90.00",
                                "account_name": "BOG",
                                "account_currency": "GEL",
                                "income_type": "transfer",
                            }
                        ],
                    },
                    {
                        "id": unlinked.pk,
                        "date": "2026-06-10",
                        "time_start": None,
                        "time_end": None,
                        "when_ready": True,
                        "contact": "Later",
                        "cake_price": "80.00",
                        "delivery_price": "10.00",
                        "prepayment": "0.00",
                        "is_paid": False,
                        "payment_type": "cash",
                        "payment_date": None,
                        "transactions": [],
                    },
                ],
            },
        )

    def test_contact_hidden_without_permission(self):
        limited = User.objects.create_user(username="limited", password="password")
        grant(limited, "view_finance")
        _order()
        self.client.force_authenticate(user=limited)
        response = self.client.get(
            "/api/crm/finance/order-links/",
            {"month": "2026-06", "scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["orders"][0]["contact"], "")

    def test_personal_scope_uses_personal_links(self):
        order = _order()
        business_tx = _income(self.account, date(2026, 6, 1), "90.00")
        business_tx.crm_orders.add(order)
        CrmOrder.objects.using("personal").create(
            id=order.pk,
            date=order.date,
            contact=order.contact,
            cake_price=order.cake_price,
            delivery_price=order.delivery_price,
            prepayment=order.prepayment,
            is_paid=order.is_paid,
            payment_type=order.payment_type,
            payment_date=order.payment_date,
            time_start=order.time_start,
            time_end=order.time_end,
        )
        with use_finance_db("personal"):
            personal_account = FinancialAccount.objects.create(
                name="Personal BOG",
                kind=FinancialAccount.KIND_BANK,
            )
            personal_tx = _income(personal_account, date(2026, 6, 3), "40.00")
            personal_tx.crm_orders.add(order)
        business = self.client.get(
            "/api/crm/finance/order-links/",
            {"month": "2026-06", "scope": "business"},
        )
        personal = self.client.get(
            "/api/crm/finance/order-links/",
            {"month": "2026-06", "scope": "personal"},
        )
        self.assertEqual(business.status_code, 200)
        self.assertEqual(personal.status_code, 200)
        self.assertEqual(
            [row["id"] for row in business.json()["orders"][0]["transactions"]],
            [business_tx.pk],
        )
        self.assertEqual(
            [row["account_name"] for row in personal.json()["orders"][0]["transactions"]],
            ["Personal BOG"],
        )


class FinanceOrderLinkCandidatesApiTests(TestCase):
    databases = {"default", "personal"}

    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username="admin", password="password")
        grant(self.admin, "view_finance", "edit_finance", "view_order_delivery_contacts")
        self.client.force_authenticate(user=self.admin)
        self.account = FinancialAccount.objects.create(
            name="BOG",
            kind=FinancialAccount.KIND_BANK,
            bank_name=BOG_BANK_NAME,
        )

    def test_candidates_without_permission_is_denied(self):
        stranger = User.objects.create_user(username="stranger", password="password")
        self.client.force_authenticate(user=stranger)
        order = _order()
        response = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        self.assertEqual(response.status_code, 403)

    def test_ranks_exact_matching_account_ahead_of_near_and_other_account(self):
        order = _order()
        _created(order, date(2026, 6, 2))
        other = FinancialAccount.objects.create(
            name="TBC",
            kind=FinancialAccount.KIND_BANK,
            bank_name="TBC",
        )
        exact_other = _income(other, date(2026, 6, 1), "90.00")
        near = _income(self.account, date(2026, 6, 1), "93.00")
        exact = _income(self.account, date(2026, 6, 1), "90.00")
        _income(self.account, date(2026, 5, 1), "90.00")
        linked = _income(self.account, date(2026, 6, 1), "90.00")
        linked.crm_orders.add(_order(date=date(2026, 6, 3), contact="Other"))
        response = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.json()["candidates"]]
        self.assertEqual(ids, [exact.pk, exact_other.pk, near.pk])
        self.assertEqual(response.json()["candidates"][0]["amount_target"], "total")
        self.assertEqual(response.json()["candidates"][0]["amount_precision"], "exact")
        self.assertEqual(response.json()["candidates"][0]["account_match"], True)
        self.assertEqual(response.json()["candidates"][1]["account_match"], False)
        self.assertEqual(response.json()["candidates"][2]["amount_precision"], "near")

    def test_prepayment_and_remainder_are_candidates(self):
        order = _order(prepayment=Decimal("30.00"))
        _created(order, date(2026, 6, 2))
        prepayment = _income(self.account, date(2026, 6, 1), "30.00")
        remainder = _income(self.account, date(2026, 6, 2), "60.00")
        response = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        by_id = {row["id"]: row for row in response.json()["candidates"]}
        self.assertEqual(by_id[prepayment.pk]["amount_target"], "prepayment")
        self.assertEqual(by_id[remainder.pk]["amount_target"], "remainder")

    def test_foreign_currency_uses_exchange_rate(self):
        ExchangeRateSnapshot.objects.create(rates_date=date(2026, 6, 1), rates={"RUB": "0.031713"})
        account = FinancialAccount.objects.create(
            name="T-Bank",
            kind=FinancialAccount.KIND_BANK,
            bank_name=TBANK_BANK_NAME,
            currency="RUB",
        )
        order = _order(
            cake_price=Decimal("82.00"),
            delivery_price=Decimal("0.00"),
            payment_type=CrmOrder.PAYMENT_TBANK,
        )
        _created(order, date(2026, 6, 2))
        expected = (Decimal("82.00") / Decimal("0.031713")).quantize(Decimal("0.01"))
        matched = FinancialTransaction.objects.create(
            account=account,
            date=date(2026, 6, 1),
            amount=expected,
            kind=FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_TRANSFER,
        )
        FinancialTransaction.objects.create(
            account=account,
            date=date(2026, 6, 1),
            amount=Decimal("10.00"),
            kind=FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_TRANSFER,
        )
        response = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()["candidates"]], [matched.pk])
        self.assertEqual(response.json()["candidates"][0]["account_currency"], "RUB")

    def test_terminal_batch_deposit_is_candidate(self):
        order = _order(
            payment_type=CrmOrder.PAYMENT_TERMINAL,
            cake_price=Decimal("80.00"),
            delivery_price=Decimal("0.00"),
        )
        _created(order, date(2026, 6, 2))
        batch = FinancialTransaction.objects.create(
            account=self.account,
            date=date(2026, 6, 3),
            amount=Decimal("250.00"),
            kind=FinancialTransaction.KIND_INCOME,
            income_type=FinancialTransaction.INCOME_TERMINAL,
            description=f"{TERMINAL_PREFIX} 3.06.2026",
        )
        response = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()["candidates"]], [batch.pk])
        self.assertEqual(response.json()["candidates"][0]["amount_target"], "terminal")
        self.assertEqual(response.json()["candidates"][0]["amount_precision"], "terminal")

    def test_personal_scope_uses_personal_transactions(self):
        order = _order()
        _created(order, date(2026, 6, 2))
        business_tx = _income(self.account, date(2026, 6, 1), "90.00")
        CrmOrder.objects.using("personal").create(
            id=order.pk,
            date=order.date,
            contact=order.contact,
            cake_price=order.cake_price,
            delivery_price=order.delivery_price,
            prepayment=order.prepayment,
            is_paid=order.is_paid,
            payment_type=order.payment_type,
            payment_date=order.payment_date,
            time_start=order.time_start,
            time_end=order.time_end,
        )
        with use_finance_db("personal"):
            personal_account = FinancialAccount.objects.create(
                name="Personal BOG",
                kind=FinancialAccount.KIND_BANK,
                bank_name=BOG_BANK_NAME,
            )
            personal_tx = _income(personal_account, date(2026, 6, 1), "90.00")
        business = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "business"},
        )
        personal = self.client.get(
            f"/api/crm/finance/order-links/{order.pk}/candidates/",
            {"scope": "personal"},
        )
        self.assertEqual(business.status_code, 200)
        self.assertEqual(personal.status_code, 200)
        self.assertEqual([row["id"] for row in business.json()["candidates"]], [business_tx.pk])
        self.assertEqual([row["id"] for row in personal.json()["candidates"]], [personal_tx.pk])

    def test_link_requires_edit_permission(self):
        viewer = User.objects.create_user(username="viewer", password="password")
        grant(viewer, "view_finance")
        self.client.force_authenticate(user=viewer)
        order = _order()
        tx = _income(self.account, date(2026, 6, 1), "90.00")
        response = self.client.post(
            f"/api/crm/finance/order-links/{order.pk}/?scope=business",
            {"transaction_ids": [tx.pk]},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(tx.crm_orders.count(), 0)

    def test_links_several_transactions(self):
        order = _order(prepayment=Decimal("30.00"))
        prepayment = _income(self.account, date(2026, 6, 1), "30.00")
        remainder = _income(self.account, date(2026, 6, 2), "60.00")
        response = self.client.post(
            f"/api/crm/finance/order-links/{order.pk}/?scope=business",
            {"transaction_ids": [prepayment.pk, remainder.pk]},
            format="json",
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(
            set(order.financial_transactions.values_list("pk", flat=True)),
            {prepayment.pk, remainder.pk},
        )

    def test_link_fails_entirely_when_one_transaction_is_invalid(self):
        order = _order()
        good = _income(self.account, date(2026, 6, 1), "90.00")
        expense = FinancialTransaction.objects.create(
            account=self.account,
            date=date(2026, 6, 1),
            amount=Decimal("-10.00"),
            kind=FinancialTransaction.KIND_EXPENSE,
        )
        response = self.client.post(
            f"/api/crm/finance/order-links/{order.pk}/?scope=business",
            {"transaction_ids": [good.pk, expense.pk]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(order.financial_transactions.count(), 0)
        self.assertEqual(good.crm_orders.count(), 0)
