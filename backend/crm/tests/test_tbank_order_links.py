from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import TestCase

from crm.models import CrmOrder, ExchangeRateSnapshot, FinancialAccount, FinancialTransaction
from crm.tbank_order_links import BANK_NAME, sync_tbank_order_links

_TB = ZoneInfo("Asia/Tbilisi")


def _at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, 0, tzinfo=_TB)


def _account() -> FinancialAccount:
    return FinancialAccount.objects.create(
        name="T-Bank Demon",
        kind=FinancialAccount.KIND_BANK,
        bank_name=BANK_NAME,
        currency="RUB",
    )


def _order(**kwargs) -> CrmOrder:
    fields = {
        "date": date(2026, 11, 7),
        "contact": "Customer",
        "weight": "1kg",
        "filling": "Vanilla",
        "cake_price": Decimal("82.00"),
        "is_paid": True,
        "payment_type": CrmOrder.PAYMENT_TBANK,
    }
    fields.update(kwargs)
    return CrmOrder.objects.create(**fields)


def _created(order: CrmOrder, day: date) -> None:
    CrmOrder.objects.filter(pk=order.pk).update(created_at=_at(day))


def _income(account: FinancialAccount, amount: Decimal, tx_date: date) -> FinancialTransaction:
    return FinancialTransaction.objects.create(
        account=account,
        date=tx_date,
        amount=amount,
        kind=FinancialTransaction.KIND_INCOME,
        income_type=FinancialTransaction.INCOME_TRANSFER,
    )


def _rate(day: date) -> None:
    ExchangeRateSnapshot.objects.create(rates_date=day, rates={"RUB": "0.031713"})


class SyncTbankOrderLinksTests(TestCase):
    def test_converted_amount_links_same_day(self):
        account = _account()
        _rate(date(2026, 11, 7))
        order = _order()
        transaction = _income(account, Decimal("2639.00"), date(2026, 11, 7))

        sync_tbank_order_links()
        sync_tbank_order_links()

        self.assertEqual(transaction.crm_orders.get().pk, order.pk)
        self.assertEqual(order.financial_transactions.count(), 1)

    def test_amount_outside_tolerance_stays_unlinked(self):
        account = _account()
        _rate(date(2026, 11, 7))
        order = _order()
        transaction = _income(account, Decimal("3000.00"), date(2026, 11, 7))

        sync_tbank_order_links()

        self.assertEqual(transaction.crm_orders.count(), 0)
        self.assertEqual(order.financial_transactions.count(), 0)

    def test_outside_window_stays_unlinked(self):
        account = _account()
        _rate(date(2026, 11, 1))
        order = _order(date=date(2026, 11, 10))
        _created(order, date(2026, 10, 1))
        transaction = _income(account, Decimal("2639.00"), date(2026, 11, 1))

        sync_tbank_order_links()

        self.assertEqual(transaction.crm_orders.count(), 0)
        self.assertEqual(order.financial_transactions.count(), 0)

    def test_equal_distance_to_two_orders_skips(self):
        account = _account()
        _rate(date(2026, 11, 7))
        earlier = _order(date=date(2026, 11, 5))
        later = _order(date=date(2026, 11, 9))
        _created(earlier, date(2026, 1, 1))
        _created(later, date(2026, 1, 1))
        transaction = _income(account, Decimal("2639.00"), date(2026, 11, 7))

        sync_tbank_order_links()

        self.assertEqual(transaction.crm_orders.count(), 0)
        self.assertEqual(earlier.financial_transactions.count(), 0)
        self.assertEqual(later.financial_transactions.count(), 0)

    def test_other_payment_type_and_deleted_stay_unlinked(self):
        account = _account()
        _rate(date(2026, 11, 7))
        other = _order(payment_type=CrmOrder.PAYMENT_TBC)
        deleted = _order(date=date(2026, 11, 8), deleted=True)
        other_tx = _income(account, Decimal("2639.00"), date(2026, 11, 7))
        deleted_tx = _income(account, Decimal("2639.00"), date(2026, 11, 8))

        sync_tbank_order_links()

        self.assertEqual(other_tx.crm_orders.count(), 0)
        self.assertEqual(deleted_tx.crm_orders.count(), 0)
        self.assertEqual(other.financial_transactions.count(), 0)
        self.assertEqual(deleted.financial_transactions.count(), 0)
