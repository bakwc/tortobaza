from datetime import date, time
from decimal import Decimal

from django.test import TestCase

from crm.models import CrmOrder, FinancialAccount, FinancialTransaction
from crm.wolt_order_links import sync_wolt_order_links

WOLT_ID = "6b22b0ed075c1c36218d96ad"


def _account(name: str = "Wolt") -> FinancialAccount:
    return FinancialAccount.objects.create(name=name, kind=FinancialAccount.KIND_VIRTUAL)


def _order(**kwargs) -> CrmOrder:
    fields = {
        "date": date(2026, 12, 16),
        "time_start": time(20, 47),
        "contact": "Wolt #325",
        "cake_price": Decimal("32.00"),
        "is_paid": True,
        "payment_type": CrmOrder.PAYMENT_WOLT,
        "wolt_order_id": 325,
    }
    fields.update(kwargs)
    return CrmOrder.objects.create(**fields)


def _tx(external_id: str, amount: Decimal, kind: str, account: FinancialAccount | None = None) -> FinancialTransaction:
    return FinancialTransaction.objects.create(
        account=_account() if account is None else account,
        date=date(2026, 12, 16),
        amount=amount,
        kind=kind,
        counterparty_name="Wolt",
        external_id=external_id,
    )


class SyncWoltOrderLinksTests(TestCase):
    def test_links_by_order_number_with_commission(self):
        order = _order()
        income = _tx(f"{WOLT_ID}|325|2026-12-16 20:47|income", Decimal("32.00"), FinancialTransaction.KIND_INCOME)
        fee = _tx(f"{WOLT_ID}|fee", Decimal("-12.08"), FinancialTransaction.KIND_EXPENSE)

        sync_wolt_order_links()

        self.assertEqual(set(order.financial_transactions.values_list("pk", flat=True)), {income.pk, fee.pk})

    def test_links_by_date_minute_and_amount_without_order_number(self):
        order = _order(wolt_order_id=317, date=date(2026, 12, 5), time_start=time(19, 25), cake_price=Decimal("35.00"))
        income = _tx(
            "6b141bac37e7d5dc07724453||2026-12-05 19:25|income",
            Decimal("35.00"),
            FinancialTransaction.KIND_INCOME,
        )
        other_minute = _order(
            wolt_order_id=318,
            date=date(2026, 12, 5),
            time_start=time(19, 26),
            cake_price=Decimal("35.00"),
        )

        sync_wolt_order_links()

        self.assertEqual(income.crm_orders.get().pk, order.pk)
        self.assertEqual(other_minute.financial_transactions.count(), 0)

    def test_skips_ambiguous_time_match(self):
        _order(wolt_order_id=317)
        _order(wolt_order_id=318)
        income = _tx(f"{WOLT_ID}||2026-12-16 20:47|income", Decimal("32.00"), FinancialTransaction.KIND_INCOME)

        sync_wolt_order_links()

        self.assertEqual(income.crm_orders.count(), 0)

    def test_links_order_uploaded_after_the_report(self):
        income = _tx(f"{WOLT_ID}|325|2026-12-16 20:47|income", Decimal("32.00"), FinancialTransaction.KIND_INCOME)
        fee = _tx(f"{WOLT_ID}|fee", Decimal("-12.08"), FinancialTransaction.KIND_EXPENSE)
        late = _tx(
            "6b27e1c442952b712e89c779|2026-12-21|2026-12-26|late",
            Decimal("-3.60"),
            FinancialTransaction.KIND_EXPENSE,
        )
        sync_wolt_order_links()
        self.assertEqual(income.crm_orders.count(), 0)

        order = _order()
        late_order = _order(wolt_order_id=327, cake_price=Decimal("64.00"))
        late_income = _tx(
            "6b27e1c442952b712e89c779|327|2026-12-20 19:24|income",
            Decimal("64.00"),
            FinancialTransaction.KIND_INCOME,
        )
        sync_wolt_order_links()
        sync_wolt_order_links()

        self.assertEqual(set(order.financial_transactions.values_list("pk", flat=True)), {income.pk, fee.pk})
        self.assertEqual(
            set(late_order.financial_transactions.values_list("pk", flat=True)),
            {late_income.pk, late.pk},
        )
        self.assertEqual(FinancialTransaction.crm_orders.through.objects.count(), 4)

    def test_skips_deleted_other_payment_type_payout_and_other_accounts(self):
        deleted = _order(deleted=True)
        income = _tx(f"{WOLT_ID}|325|2026-12-16 20:47|income", Decimal("32.00"), FinancialTransaction.KIND_INCOME)
        other_type = _order(wolt_order_id=326, payment_type=CrmOrder.PAYMENT_BOG)
        other_income = _tx(
            "6b25460aef4b155f352cfea4|326|2026-12-18 19:10|income",
            Decimal("25.00"),
            FinancialTransaction.KIND_INCOME,
        )
        payout = _tx("2026-12-16|2026-12-21|payout", Decimal("-113.51"), FinancialTransaction.KIND_TRANSFER)
        bog_income = _tx(
            f"{WOLT_ID}|325|2026-12-16 20:47|income",
            Decimal("32.00"),
            FinancialTransaction.KIND_INCOME,
            account=_account("BOG business GEL"),
        )

        sync_wolt_order_links()

        self.assertEqual(income.crm_orders.count(), 0)
        self.assertEqual(deleted.financial_transactions.count(), 0)
        self.assertEqual(other_income.crm_orders.count(), 0)
        self.assertEqual(other_type.financial_transactions.count(), 0)
        self.assertEqual(payout.crm_orders.count(), 0)
        self.assertEqual(bog_income.crm_orders.count(), 0)
