from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from crm.flowwow_order_links import _order_number
from crm.flowwow_statement import ACCOUNT_NAME as FLOWWOW_ACCOUNT_NAME
from crm.internal_transfers import BOG_BANK_NAME
from crm.liberty_online_links import _payment_details
from crm.liberty_statement import ONLINE_PREFIX, TERMINAL_PREFIX
from crm.liberty_terminal_links import _sales_date
from crm.models import CrmOrder, ExchangeRateSnapshot, FinancialAccount, FinancialTransaction
from crm.paypal_order_links import ACCOUNT_NAME as PAYPAL_ACCOUNT_NAME
from crm.tbank_order_links import BANK_NAME as TBANK_BANK_NAME
from crm.tbc_statement import BANK_NAME as TBC_BANK_NAME
from crm.wolt_reports import ACCOUNT_NAME as WOLT_ACCOUNT_NAME
from crm.wolt_reports import INCOME_SUFFIX

WINDOW_DAYS = 14
CANDIDATE_LIMIT = 10
TOLERANCE_NEAR = Decimal("0.05")
TOLERANCE_WIDE = Decimal("0.10")
AMOUNT_IDENTIFIER = 0
AMOUNT_EXACT = 1
AMOUNT_NEAR = 2
AMOUNT_WIDE = 3
AMOUNT_TERMINAL = 4
_PRECISION = {
    AMOUNT_IDENTIFIER: "identifier",
    AMOUNT_EXACT: "exact",
    AMOUNT_NEAR: "near",
    AMOUNT_WIDE: "wide",
    AMOUNT_TERMINAL: "terminal",
}


def order_link_candidates(order: CrmOrder) -> list[dict]:
    snapshots = list(ExchangeRateSnapshot.objects.all())
    rows = []
    for transaction in FinancialTransaction.objects.select_related("account").filter(
        kind=FinancialTransaction.KIND_INCOME,
        crm_orders__isnull=True,
    ):
        row = _candidate(order, transaction, snapshots)
        if row is None:
            continue
        rows.append(row)
    rows.sort(
        key=lambda row: (
            0 if row["identifier_match"] else 1,
            row["_amount_rank"],
            0 if row["account_match"] else 1,
            row["day_distance"],
            row["date"],
            row["id"],
        )
    )
    result = []
    for row in rows[:CANDIDATE_LIMIT]:
        row.pop("_amount_rank")
        result.append(row)
    return result


def link_order_transactions(order: CrmOrder, transaction_ids: list[int]) -> None:
    ids = []
    for transaction_id in transaction_ids:
        if transaction_id not in ids:
            ids.append(transaction_id)
    if not ids:
        raise ValidationError({"transaction_ids": "Select at least one transaction."})
    found = {
        transaction.pk: transaction
        for transaction in FinancialTransaction.objects.filter(pk__in=ids).prefetch_related("crm_orders")
    }
    if any(transaction_id not in found for transaction_id in ids):
        raise ValidationError({"transaction_ids": "Unknown transaction."})
    for transaction_id in ids:
        transaction = found[transaction_id]
        if transaction.kind != FinancialTransaction.KIND_INCOME:
            raise ValidationError({"transaction_ids": "Transaction is not income."})
        if transaction.crm_orders.exists():
            raise ValidationError({"transaction_ids": "Transaction is already linked."})
    FinancialTransaction.crm_orders.through.objects.bulk_create(
        [
            FinancialTransaction.crm_orders.through(
                financialtransaction_id=transaction_id,
                crmorder_id=order.pk,
            )
            for transaction_id in ids
        ]
    )


def _candidate(
    order: CrmOrder,
    transaction: FinancialTransaction,
    snapshots: list[ExchangeRateSnapshot],
) -> dict | None:
    identifier = _identifier_match(order, transaction)
    distance = _distance(order, transaction.date)
    amount_rank, amount_target = _amount_match(order, transaction, snapshots)
    terminal_batch = _terminal_batch(order, transaction)
    if not identifier:
        if distance > WINDOW_DAYS and not terminal_batch:
            return None
        if amount_rank is None and not terminal_batch:
            return None
        if amount_rank is None:
            amount_rank = AMOUNT_TERMINAL
            amount_target = "terminal"
    elif amount_rank is None:
        amount_rank = AMOUNT_IDENTIFIER
        amount_target = "identifier"
    return {
        "id": transaction.pk,
        "date": transaction.date,
        "amount": transaction.amount,
        "account_name": transaction.account.name,
        "account_currency": transaction.account.currency,
        "counterparty_name": transaction.counterparty_name,
        "description": transaction.description,
        "identifier_match": identifier,
        "amount_target": amount_target,
        "amount_precision": _PRECISION[amount_rank],
        "day_distance": distance,
        "account_match": _account_match(order, transaction),
        "_amount_rank": amount_rank,
    }


def _identifier_match(order: CrmOrder, transaction: FinancialTransaction) -> bool:
    if (
        order.flowwow_order_id is not None
        and transaction.account.name == FLOWWOW_ACCOUNT_NAME
        and _order_number(transaction.external_id) == order.flowwow_order_id
    ):
        return True
    if order.wolt_order_id is None or transaction.account.name != WOLT_ACCOUNT_NAME:
        return False
    parts = transaction.external_id.split("|")
    if len(parts) != 4 or parts[3] != INCOME_SUFFIX or parts[1] == "" or not parts[1].isdigit():
        return False
    return int(parts[1]) == order.wolt_order_id


def _distance(order: CrmOrder, tx_date: date) -> int:
    anchors = [order.date, timezone.localtime(order.created_at).date()]
    if order.payment_date is not None:
        anchors.append(order.payment_date)
    return min(abs((tx_date - anchor).days) for anchor in anchors)


def _amount_match(
    order: CrmOrder,
    transaction: FinancialTransaction,
    snapshots: list[ExchangeRateSnapshot],
) -> tuple[int | None, str]:
    compared = _compared_amount(transaction)
    best_rank = None
    best_target = ""
    for target, expected in _amount_targets(order, transaction, snapshots):
        rank = _precision(compared, expected)
        if rank is None:
            continue
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_target = target
    return best_rank, best_target


def _compared_amount(transaction: FinancialTransaction) -> Decimal:
    if transaction.description.startswith(ONLINE_PREFIX):
        parsed = _payment_details(transaction.description)
        if parsed is not None:
            return parsed[1]
    return transaction.amount


def _amount_targets(
    order: CrmOrder,
    transaction: FinancialTransaction,
    snapshots: list[ExchangeRateSnapshot],
) -> list[tuple[str, Decimal]]:
    targets = [("total", order.total_price)]
    if order.prepayment > 0:
        targets.append(("prepayment", order.prepayment))
        remainder = order.total_price - order.prepayment
        if remainder > 0:
            targets.append(("remainder", remainder))
    if (
        transaction.account.name == PAYPAL_ACCOUNT_NAME
        and order.paypal_amount_usd is not None
    ):
        converted = [("total", order.paypal_amount_usd)]
        if order.prepayment > 0:
            converted.append(
                ("prepayment", _to_currency(order.prepayment, transaction, snapshots))
            )
            remainder = order.total_price - order.prepayment
            if remainder > 0:
                converted.append(
                    ("remainder", _to_currency(remainder, transaction, snapshots))
                )
        return converted
    if transaction.account.currency == "GEL" or transaction.description.startswith(ONLINE_PREFIX):
        return targets
    return [(target, _to_currency(amount, transaction, snapshots)) for target, amount in targets]


def _to_currency(
    gel_amount: Decimal,
    transaction: FinancialTransaction,
    snapshots: list[ExchangeRateSnapshot],
) -> Decimal:
    rate = _rate(snapshots, transaction.date, transaction.account.currency)
    return (gel_amount / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _rate(snapshots: list[ExchangeRateSnapshot], tx_date: date, currency: str) -> Decimal:
    if len(snapshots) == 0:
        raise ExchangeRateSnapshot.DoesNotExist
    closest = min(
        snapshots,
        key=lambda snapshot: (
            abs((snapshot.rates_date - tx_date).days),
            snapshot.rates_date.toordinal(),
            snapshot.pk,
        ),
    )
    return Decimal(closest.rates[currency])


def _precision(actual: Decimal, expected: Decimal) -> int | None:
    if actual == expected:
        return AMOUNT_EXACT
    if expected == 0:
        return None
    delta = abs(actual - expected) / expected
    if delta <= TOLERANCE_NEAR:
        return AMOUNT_NEAR
    if delta <= TOLERANCE_WIDE:
        return AMOUNT_WIDE
    return None


def _terminal_batch(order: CrmOrder, transaction: FinancialTransaction) -> bool:
    if order.payment_type != CrmOrder.PAYMENT_TERMINAL:
        return False
    if (
        transaction.income_type != FinancialTransaction.INCOME_TERMINAL
        and not transaction.description.startswith(TERMINAL_PREFIX)
    ):
        return False
    sales_date = _sales_date(transaction.description)
    if sales_date is None:
        return False
    if sales_date != order.date and sales_date != order.date + timedelta(days=1):
        return False
    return transaction.amount > order.total_price


def _account_match(order: CrmOrder, transaction: FinancialTransaction) -> bool:
    payment = order.payment_type
    account = transaction.account
    if payment == CrmOrder.PAYMENT_CASH:
        return account.kind == FinancialAccount.KIND_CASH
    if payment == CrmOrder.PAYMENT_TERMINAL:
        return (
            transaction.income_type == FinancialTransaction.INCOME_TERMINAL
            or transaction.description.startswith(TERMINAL_PREFIX)
        )
    if payment == CrmOrder.PAYMENT_TBC:
        return account.bank_name == TBC_BANK_NAME
    if payment == CrmOrder.PAYMENT_BOG:
        return account.bank_name == BOG_BANK_NAME
    if payment == CrmOrder.PAYMENT_TBANK:
        return account.bank_name == TBANK_BANK_NAME
    if payment == CrmOrder.PAYMENT_FLOWWOW:
        return account.name == FLOWWOW_ACCOUNT_NAME
    if payment == CrmOrder.PAYMENT_WOLT:
        return account.name == WOLT_ACCOUNT_NAME
    if payment == CrmOrder.PAYMENT_PAYPAL:
        return account.name == PAYPAL_ACCOUNT_NAME
    if payment == CrmOrder.PAYMENT_ONLINE:
        return (
            transaction.income_type == FinancialTransaction.INCOME_ONLINE
            or transaction.description.startswith(ONLINE_PREFIX)
        )
    if payment == CrmOrder.PAYMENT_CRYPTO:
        return account.kind == FinancialAccount.KIND_CRYPTO
    return False
