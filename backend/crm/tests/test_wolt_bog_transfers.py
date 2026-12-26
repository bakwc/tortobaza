from datetime import date
from decimal import Decimal

from django.test import TestCase

from crm.models import FinancialAccount, FinancialTransaction
from crm.wolt_bog_transfers import sync_wolt_bog_transfers


def _account(name: str, kind: str) -> FinancialAccount:
    return FinancialAccount.objects.create(name=name, kind=kind)


def _tx(
    account: FinancialAccount,
    day: date,
    amount: Decimal,
    kind: str,
    external_id: str,
    counterparty_name: str = "",
    income_type: str = "",
) -> FinancialTransaction:
    return FinancialTransaction.objects.create(
        account=account,
        date=day,
        amount=amount,
        kind=kind,
        income_type=income_type,
        counterparty_name=counterparty_name,
        description=counterparty_name,
        external_id=external_id,
    )


class SyncWoltBogTransfersTests(TestCase):
    def setUp(self):
        self.wolt = _account("Wolt", FinancialAccount.KIND_VIRTUAL)
        self.bog = _account("BOG business GEL", FinancialAccount.KIND_BANK)

    def _payout(self, day: date = date(2026, 12, 20), amount: Decimal = Decimal("-113.51")) -> FinancialTransaction:
        return _tx(self.wolt, day, amount, FinancialTransaction.KIND_TRANSFER, f"{day}|payout")

    def _income(
        self,
        day: date = date(2026, 12, 21),
        amount: Decimal = Decimal("113.51"),
        counterparty_name: str = "shps volt jorjia",
        external_id: str = "bog-1",
    ) -> FinancialTransaction:
        return _tx(
            self.bog,
            day,
            amount,
            FinancialTransaction.KIND_INCOME,
            external_id,
            counterparty_name,
            FinancialTransaction.INCOME_TRANSFER,
        )

    def test_matches_payout_with_bog_income(self):
        payout = self._payout()
        income = self._income()

        sync_wolt_bog_transfers()
        sync_wolt_bog_transfers()

        payout.refresh_from_db()
        income.refresh_from_db()
        self.assertEqual(payout.matched_transaction_id, income.pk)
        self.assertEqual(income.matched_transaction_id, payout.pk)
        self.assertEqual(income.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertEqual(income.income_type, "")

    def test_matches_on_day_fourteen_and_skips_day_fifteen(self):
        inside = self._payout(date(2026, 12, 1), Decimal("-10.00"))
        inside_income = self._income(date(2026, 12, 15), Decimal("10.00"), external_id="bog-in")
        outside = self._payout(date(2026, 12, 2), Decimal("-20.00"))
        outside_income = self._income(date(2026, 12, 17), Decimal("20.00"), external_id="bog-out")

        sync_wolt_bog_transfers()

        inside.refresh_from_db()
        outside.refresh_from_db()
        inside_income.refresh_from_db()
        outside_income.refresh_from_db()
        self.assertEqual(inside.matched_transaction_id, inside_income.pk)
        self.assertIsNone(outside.matched_transaction_id)
        self.assertEqual(outside_income.kind, FinancialTransaction.KIND_INCOME)

    def test_skips_other_counterparties_amounts_and_ambiguous_pairs(self):
        payout = self._payout()
        other = self._income(counterparty_name="Flowwow", external_id="bog-flowwow")
        different = self._income(amount=Decimal("113.50"), external_id="bog-diff")
        before = self._income(day=date(2026, 12, 19), external_id="bog-before")
        first = self._income(external_id="bog-first")
        second = self._income(external_id="bog-second")

        sync_wolt_bog_transfers()

        for tx in (payout, other, different, before, first, second):
            tx.refresh_from_db()
            self.assertIsNone(tx.matched_transaction_id)
        self.assertEqual(first.kind, FinancialTransaction.KIND_INCOME)
