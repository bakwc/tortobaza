from django.db import transaction

from crm.bog_order_links import ACCOUNT_NAME as BOG_ACCOUNT_NAME
from crm.models import FinancialTransaction
from crm.wolt_reports import ACCOUNT_NAME as WOLT_ACCOUNT_NAME

WINDOW_DAYS = 14
_MARKERS = ("wolt", "volt jorjia")


def sync_wolt_bog_transfers() -> None:
    payouts = list(
        FinancialTransaction.objects.filter(
            account__name=WOLT_ACCOUNT_NAME,
            kind=FinancialTransaction.KIND_TRANSFER,
            amount__lt=0,
            matched_transaction__isnull=True,
        )
    )
    incomes = [
        income
        for income in FinancialTransaction.objects.filter(
            account__name=BOG_ACCOUNT_NAME,
            kind=FinancialTransaction.KIND_INCOME,
            amount__gt=0,
            matched_transaction__isnull=True,
        )
        if _is_wolt(income)
    ]
    payout_matches: dict[int, list[FinancialTransaction]] = {}
    income_matches: dict[int, list[FinancialTransaction]] = {}
    for payout in payouts:
        for income in incomes:
            if income.amount != -payout.amount:
                continue
            delay = (income.date - payout.date).days
            if delay < 0 or delay > WINDOW_DAYS:
                continue
            payout_matches.setdefault(payout.pk, []).append(income)
            income_matches.setdefault(income.pk, []).append(payout)
    pairs: list[tuple[FinancialTransaction, FinancialTransaction]] = []
    for payout in payouts:
        matches = payout_matches.get(payout.pk, [])
        if len(matches) != 1:
            continue
        income = matches[0]
        if len(income_matches[income.pk]) != 1:
            continue
        pairs.append((payout, income))
    if not pairs:
        return
    with transaction.atomic():
        for payout, income in pairs:
            payout.matched_transaction = income
            income.kind = FinancialTransaction.KIND_TRANSFER
            income.income_type = ""
            income.matched_transaction = payout
            payout.save(update_fields=["matched_transaction", "updated_at"])
            income.save(update_fields=["kind", "income_type", "matched_transaction", "updated_at"])


def _is_wolt(income: FinancialTransaction) -> bool:
    blob = f"{income.counterparty_name}\n{income.description}".lower()
    return any(marker in blob for marker in _MARKERS)
