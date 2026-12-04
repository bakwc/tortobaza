from collections.abc import Callable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from crm.bog_order_links import _created_date, _estimated_payment_date
from crm.models import CrmOrder, ExchangeRateSnapshot, FinancialTransaction

BANK_NAME = "T-Bank"
WINDOW_DAYS = 2
AMOUNT_TOLERANCE = Decimal("0.05")


def sync_tbank_order_links() -> None:
    transactions = list(
        FinancialTransaction.objects.filter(
            kind=FinancialTransaction.KIND_INCOME,
            account__bank_name=BANK_NAME,
            crm_orders__isnull=True,
        )
        .select_related("account")
        .order_by("date", "pk")
    )
    orders = list(
        CrmOrder.objects.filter(
            is_paid=True,
            payment_type=CrmOrder.PAYMENT_TBANK,
            deleted=False,
            financial_transactions__isnull=True,
        ).prefetch_related("events")
    )
    snapshots = list(ExchangeRateSnapshot.objects.all())
    by_payment, orders, transactions = _assign(orders, transactions, snapshots, _estimated_payment_date)
    by_created, _orders, _transactions = _assign(orders, transactions, snapshots, _created_date)
    links = [
        FinancialTransaction.crm_orders.through(
            financialtransaction_id=transaction.pk,
            crmorder_id=order.pk,
        )
        for transaction, order in by_payment + by_created
    ]
    if links:
        FinancialTransaction.crm_orders.through.objects.bulk_create(links)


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


def _amounts_match(
    order: CrmOrder,
    transaction: FinancialTransaction,
    snapshots: list[ExchangeRateSnapshot],
) -> bool:
    rate = _rate(snapshots, transaction.date, transaction.account.currency)
    expected = (order.total_price / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return abs(transaction.amount - expected) <= expected * AMOUNT_TOLERANCE


def _assign(
    orders: list[CrmOrder],
    transactions: list[FinancialTransaction],
    snapshots: list[ExchangeRateSnapshot],
    center: Callable[[CrmOrder], date],
) -> tuple[list[tuple[FinancialTransaction, CrmOrder]], list[CrmOrder], list[FinancialTransaction]]:
    preferences: list[tuple[int, FinancialTransaction, CrmOrder]] = []
    for transaction in transactions:
        candidates: list[tuple[int, CrmOrder]] = []
        for order in orders:
            if not _amounts_match(order, transaction, snapshots):
                continue
            distance = abs((transaction.date - center(order)).days)
            if distance <= WINDOW_DAYS:
                candidates.append((distance, order))
        if not candidates:
            continue
        best_distance = min(distance for distance, _order in candidates)
        closest = [order for distance, order in candidates if distance == best_distance]
        if len(closest) != 1:
            continue
        preferences.append((best_distance, transaction, closest[0]))
    grouped: dict[int, list[tuple[int, FinancialTransaction, CrmOrder]]] = {}
    for distance, transaction, order in preferences:
        grouped.setdefault(order.pk, []).append((distance, transaction, order))
    linked: list[tuple[FinancialTransaction, CrmOrder]] = []
    used_transactions: set[int] = set()
    used_orders: set[int] = set()
    for group in grouped.values():
        group.sort(key=lambda item: (item[0], item[1].date, item[1].pk))
        if len(group) > 1 and group[0][0] == group[1][0]:
            continue
        _distance, transaction, order = group[0]
        linked.append((transaction, order))
        used_transactions.add(transaction.pk)
        used_orders.add(order.pk)
    remaining_orders = [order for order in orders if order.pk not in used_orders]
    remaining_transactions = [
        transaction for transaction in transactions if transaction.pk not in used_transactions
    ]
    return linked, remaining_orders, remaining_transactions
