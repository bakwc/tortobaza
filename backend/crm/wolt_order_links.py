from datetime import datetime

from crm.models import CrmOrder, FinancialTransaction
from crm.wolt_reports import ACCOUNT_NAME, FEE_SUFFIX, INCOME_SUFFIX, LATE_SUFFIX


def sync_wolt_order_links() -> None:
    incomes = list(
        FinancialTransaction.objects.filter(
            account__name=ACCOUNT_NAME,
            kind=FinancialTransaction.KIND_INCOME,
            external_id__endswith=f"|{INCOME_SUFFIX}",
        ).prefetch_related("crm_orders")
    )
    orders = list(
        CrmOrder.objects.filter(
            payment_type=CrmOrder.PAYMENT_WOLT,
            deleted=False,
            wolt_order_id__isnull=False,
        )
    )
    taken = set(
        FinancialTransaction.crm_orders.through.objects.filter(
            financialtransaction__account__name=ACCOUNT_NAME,
            financialtransaction__kind=FinancialTransaction.KIND_INCOME,
        ).values_list("crmorder_id", flat=True)
    )
    order_by_wolt_id: dict[str, CrmOrder] = {}
    links = []
    for income in incomes:
        linked = list(income.crm_orders.all())
        if len(linked) == 1:
            order_by_wolt_id[_wolt_id(income.external_id)] = linked[0]
            continue
        if len(linked) > 1:
            continue
        order = _match_order(income, orders, taken)
        if order is None:
            continue
        taken.add(order.pk)
        order_by_wolt_id[_wolt_id(income.external_id)] = order
        links.append(_link(income, order))
    fees = FinancialTransaction.objects.filter(
        account__name=ACCOUNT_NAME,
        kind=FinancialTransaction.KIND_EXPENSE,
        crm_orders__isnull=True,
    )
    for fee in fees:
        if not _is_order_fee(fee.external_id):
            continue
        order = order_by_wolt_id.get(_wolt_id(fee.external_id))
        if order is None:
            continue
        links.append(_link(fee, order))
    if links:
        FinancialTransaction.crm_orders.through.objects.bulk_create(links)


def _match_order(
    income: FinancialTransaction,
    orders: list[CrmOrder],
    taken: set[int],
) -> CrmOrder | None:
    _wolt, number, stamp, _suffix = income.external_id.split("|")
    free = [order for order in orders if order.pk not in taken]
    if number != "":
        matched = [order for order in free if order.wolt_order_id == int(number)]
    else:
        ordered_at = datetime.strptime(stamp, "%Y-%m-%d %H:%M")
        matched = [
            order
            for order in free
            if order.date == ordered_at.date()
            and order.time_start is not None
            and order.time_start.hour == ordered_at.hour
            and order.time_start.minute == ordered_at.minute
            and order.cake_price + order.delivery_price == income.amount
        ]
    if len(matched) != 1:
        return None
    return matched[0]


def _is_order_fee(external_id: str) -> bool:
    parts = external_id.split("|")
    if len(parts) == 2:
        return parts[1] == FEE_SUFFIX
    if len(parts) == 4:
        return parts[3] == LATE_SUFFIX
    return False


def _wolt_id(external_id: str) -> str:
    return external_id.split("|", 1)[0]


def _link(transaction: FinancialTransaction, order: CrmOrder):
    return FinancialTransaction.crm_orders.through(
        financialtransaction_id=transaction.pk,
        crmorder_id=order.pk,
    )
