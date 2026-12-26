import calendar
import imaplib
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from email import message_from_bytes
from email.header import decode_header, make_header
from io import BytesIO

from django.conf import settings
from django.db import transaction
from pypdf import PdfReader

from audit.record import record_created
from crm.card_sms import _header_text
from crm.models import FinancialAccount, FinancialTransaction
from tortobaza.finance_db import current_finance_db

ACCOUNT_NAME = "Wolt"
COUNTERPARTY_NAME = "Wolt"
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
MAILBOX = '"[Gmail]/All Mail"'
SENDER = "info@wolt.com"
SUBJECT = "Wolt payout report"
PAYOUT_SUFFIX = "payout"
FEE_SUFFIX = "fee"
LATE_SUFFIX = "late"
INCOME_SUFFIX = "income"
CORRECTION_SUFFIX = "correction"
SERVICES_SUFFIX = "services"
_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")
_MONEY = r"(-?\d+\.\d{2})"
_SUBJECT_RE = re.compile(r"Wolt payout report (\d{2}/\d{2}/\d{4}) - (\d{2}/\d{2}/\d{4})$")
_INVOICE_NUMBER_RE = re.compile(r"^(GEO/\S+)$", re.MULTILINE)
_ISSUE_DATE_RE = re.compile(r"^Date of issue\s+(\d{2}\.\d{2}\.\d{4})$", re.MULTILINE)
_GOODS_RE = re.compile(rf"^Total goods sold\s+{_MONEY}\s+{_MONEY}\s+{_MONEY}$", re.MULTILINE)
_SERVICES_RE = re.compile(
    rf"^Total deliveries and services sold\s+{_MONEY}\s+{_MONEY}\s+{_MONEY}$",
    re.MULTILINE,
)
_CORRECTIONS_RE = re.compile(rf"^Payout corrections\s+{_MONEY}$", re.MULTILINE)
_INVOICE_TOTAL_RE = re.compile(rf"^Invoice from Wolt to merchant total\s+{_MONEY}$", re.MULTILINE)
_PAYOUT_RE = re.compile(rf"^Payout amount\s+{_MONEY}$", re.MULTILINE)
_SALES_HEADER_RE = re.compile(r"^Date # (Wolt\+ )?ID (Order ID )?Value VAT 0% Delivery", re.MULTILINE)
_SALES_ROW_RE = re.compile(
    r"^(\d{2}\.\d{2}\.\d{4}) (\d{2})\x00(\d{2})\x00\d{2} \d+ (.*?) (\d+\.\d{2})  \d+\.\d{2} Delivery(?:  \d+\.\d{2})?$"
)
_SALES_REST_RE = re.compile(r"^(Yes|No) ([0-9a-f]{24})(?: (\d+))?$|^([0-9a-f]{24})(?: (\d+))?$")
_SALES_TOTAL_RE = re.compile(rf"^Total\s+{_MONEY}\s+{_MONEY}\s+{_MONEY}$", re.MULTILINE)
_LATE_ROW_RE = re.compile(
    rf"^Venue Late \d+ minutes for purchase ([0-9a-f]{{24}}) \1\s+{_MONEY} \d+  {_MONEY}  {_MONEY}$"
)
_COMMISSION_RE = re.compile(
    rf"^Commission, (Wolt\+ )?delivery (\d+)%\s+{_MONEY}\s+{_MONEY} (\d+\.\d{{2}})%\s+{_MONEY}\s+{_MONEY}$"
)
_ADDITIONAL_FEE_RE = re.compile(
    rf"^Venue lateness \d+\s+{_MONEY} (\d+\.\d{{2}})%\s+{_MONEY}\s+{_MONEY}$"
)
_INVOICE_AMOUNT_RE = re.compile(rf"^Invoice amount\s+{_MONEY}$", re.MULTILINE)
_SECTION_ENDS = ("Total ", "Product sales", "Additional fees", "VAT %", "Invoice amount")


@dataclass(frozen=True)
class PayoutReport:
    invoice_number: str
    issue_date: date
    goods: Decimal
    services: Decimal
    corrections: Decimal
    invoice_total: Decimal
    payout: Decimal


@dataclass(frozen=True)
class SalesOrder:
    wolt_id: str
    order_number: int | None
    ordered_at: datetime
    wolt_plus: bool
    amount: Decimal


@dataclass(frozen=True)
class LateFee:
    wolt_id: str
    amount: Decimal


@dataclass(frozen=True)
class SalesReport:
    invoice_number: str
    orders: tuple[SalesOrder, ...]
    total: Decimal
    late_fees: tuple[LateFee, ...]


@dataclass(frozen=True)
class CommissionRate:
    wolt_plus: bool
    percent: Decimal
    vat_percent: Decimal
    sales: Decimal
    fee: Decimal


@dataclass(frozen=True)
class Invoice:
    invoice_number: str
    rates: tuple[CommissionRate, ...]
    late_fees: Decimal
    amount: Decimal


@dataclass(frozen=True)
class WoltReport:
    start: date
    end: date
    payout: PayoutReport
    sales: SalesReport
    invoice: Invoice


@dataclass(frozen=True)
class ReportRow:
    date: date
    amount: Decimal
    kind: str
    income_type: str
    expense_type: str
    description: str
    external_id: str


def import_wolt_reports() -> None:
    account = _wolt_account()
    client = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
    client.login(settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD)
    client.select(MAILBOX, readonly=True)
    typ, data = client.search(None, "FROM", SENDER, "SUBJECT", f'"{SUBJECT}"')
    if typ != "OK":
        raise RuntimeError(typ)
    numbers = [] if not data[0] else data[0].split()
    for number in numbers:
        period = _report_period(client, number)
        if period is None or _imported(account, period):
            continue
        report = _read_report(client, number, period)
        _store_report(account, report)
    client.logout()


def parse_report(start: date, end: date, payout_pdf: bytes, sales_pdf: bytes, invoice_pdf: bytes) -> WoltReport:
    payout = parse_payout_report(pdf_text(payout_pdf))
    sales = parse_sales_report(pdf_text(sales_pdf))
    invoice = parse_invoice(pdf_text(invoice_pdf))
    if sales.invoice_number != payout.invoice_number or invoice.invoice_number != payout.invoice_number:
        raise ValueError(f"Wolt report {payout.invoice_number}: invoice numbers differ")
    orders_total = sum((order.amount for order in sales.orders), Decimal("0"))
    if orders_total != sales.total or sales.total != payout.goods:
        raise ValueError(f"Wolt report {payout.invoice_number}: sales do not match the payout report")
    rows = report_rows(start, end, payout, sales, invoice)
    rows_total = sum((row.amount for row in rows), Decimal("0"))
    if rows_total != 0:
        raise ValueError(f"Wolt report {payout.invoice_number}: operations sum to {rows_total}")
    return WoltReport(start=start, end=end, payout=payout, sales=sales, invoice=invoice)


def pdf_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() for page in reader.pages)


def parse_payout_report(text: str) -> PayoutReport:
    goods = _one(_GOODS_RE, text, "Total goods sold")
    services = _one(_SERVICES_RE, text, "Total deliveries and services sold")
    corrections = _one(_CORRECTIONS_RE, text, "Payout corrections")
    invoice_total = _one(_INVOICE_TOTAL_RE, text, "Invoice from Wolt to merchant total")
    payout = _one(_PAYOUT_RE, text, "Payout amount")
    report = PayoutReport(
        invoice_number=_invoice_number(text),
        issue_date=_issue_date(text),
        goods=Decimal(goods[2]),
        services=Decimal(services[2]),
        corrections=Decimal(corrections[0]),
        invoice_total=Decimal(invoice_total[0]),
        payout=Decimal(payout[0]),
    )
    total = report.goods + report.services + report.corrections + report.invoice_total
    if total != report.payout:
        raise ValueError(f"Wolt payout report {report.invoice_number}: amounts do not add up to the payout")
    return report


def parse_sales_report(text: str) -> SalesReport:
    header = _SALES_HEADER_RE.search(text)
    if header is None:
        raise ValueError("Wolt sales report: table header not found")
    has_wolt_plus = header.group(1) is not None
    has_order_number = header.group(2) is not None
    orders: list[SalesOrder] = []
    late_fees: list[LateFee] = []
    in_late_fees = False
    for line in text.splitlines():
        if line.startswith("Additional fees"):
            in_late_fees = True
            continue
        if in_late_fees:
            if line.startswith("Total "):
                in_late_fees = False
                continue
            late = _LATE_ROW_RE.match(line)
            if late is None:
                raise ValueError(f"Wolt sales report: unknown additional fee {line}")
            late_fees.append(LateFee(wolt_id=late.group(1), amount=Decimal(late.group(4))))
            continue
        row = _SALES_ROW_RE.match(line)
        if row is None:
            continue
        orders.append(_sales_order(row, has_wolt_plus, has_order_number))
    if len(orders) == 0:
        raise ValueError("Wolt sales report: no orders")
    total = _SALES_TOTAL_RE.search(text)
    if total is None:
        raise ValueError("Wolt sales report: total not found")
    return SalesReport(
        invoice_number=_invoice_number(text),
        orders=tuple(orders),
        total=Decimal(total.group(1)),
        late_fees=tuple(late_fees),
    )


def parse_invoice(text: str) -> Invoice:
    rates: list[CommissionRate] = []
    late_fees = Decimal("0")
    section = ""
    for line in text.splitlines():
        if line.startswith("Wolt commission"):
            section = "commission"
            continue
        if line.startswith("Additional fees"):
            section = "additional"
            continue
        if line.startswith(_SECTION_ENDS):
            section = ""
            continue
        if section == "commission":
            rates.append(_commission_rate(line))
        elif section == "additional":
            fee = _ADDITIONAL_FEE_RE.match(line)
            if fee is None:
                raise ValueError(f"Wolt invoice: unknown additional fee {line}")
            late_fees += Decimal(fee.group(4))
    if len(rates) == 0:
        raise ValueError("Wolt invoice: no commission lines")
    amount = _one(_INVOICE_AMOUNT_RE, text, "Invoice amount")
    return Invoice(
        invoice_number=_invoice_number(text),
        rates=tuple(rates),
        late_fees=late_fees,
        amount=Decimal(amount[0]),
    )


def report_rows(
    start: date,
    end: date,
    payout: PayoutReport,
    sales: SalesReport,
    invoice: Invoice,
) -> list[ReportRow]:
    period = f"{start.isoformat()}|{end.isoformat()}"
    rates = {rate.wolt_plus: rate for rate in invoice.rates}
    rows: list[ReportRow] = []
    fees = Decimal("0")
    sales_by_rate = {False: Decimal("0"), True: Decimal("0")}
    for order in sales.orders:
        rate = rates.get(order.wolt_plus)
        if rate is None:
            raise ValueError(f"Wolt invoice {invoice.invoice_number}: no rate for order {order.wolt_id}")
        sales_by_rate[order.wolt_plus] += order.amount
        fee = _commission(order.amount, rate)
        fees += fee
        number = "" if order.order_number is None else str(order.order_number)
        stamp = order.ordered_at.strftime("%Y-%m-%d %H:%M")
        label = f"Wolt {order.wolt_id}" if order.order_number is None else f"Wolt #{order.order_number}"
        rows.append(
            ReportRow(
                date=order.ordered_at.date(),
                amount=order.amount,
                kind=FinancialTransaction.KIND_INCOME,
                income_type=FinancialTransaction.INCOME_ONLINE,
                expense_type="",
                description=f"{label} sale",
                external_id=f"{order.wolt_id}|{number}|{stamp}|{INCOME_SUFFIX}",
            )
        )
        rows.append(
            ReportRow(
                date=order.ordered_at.date(),
                amount=-fee,
                kind=FinancialTransaction.KIND_EXPENSE,
                income_type="",
                expense_type=FinancialTransaction.EXPENSE_FEES,
                description=f"{label} commission {rate.percent}% + VAT {rate.vat_percent}%",
                external_id=f"{order.wolt_id}|{FEE_SUFFIX}",
            )
        )
    for rate in invoice.rates:
        if sales_by_rate[rate.wolt_plus] != rate.sales:
            raise ValueError(f"Wolt invoice {invoice.invoice_number}: commission base does not match sales")
    late_total = Decimal("0")
    for late in sales.late_fees:
        late_total += late.amount
        rows.append(
            ReportRow(
                date=payout.issue_date,
                amount=-late.amount,
                kind=FinancialTransaction.KIND_EXPENSE,
                income_type="",
                expense_type=FinancialTransaction.EXPENSE_FEES,
                description=f"Wolt {late.wolt_id} venue lateness",
                external_id=f"{late.wolt_id}|{period}|{LATE_SUFFIX}",
            )
        )
    if late_total != invoice.late_fees or fees + late_total != invoice.amount:
        raise ValueError(f"Wolt invoice {invoice.invoice_number}: fees do not match the invoice amount")
    if -invoice.amount != payout.invoice_total:
        raise ValueError(f"Wolt report {payout.invoice_number}: invoice amount does not match the payout report")
    if payout.services != 0:
        rows.append(_period_row(payout.issue_date, payout.services, "Wolt deliveries and services", period, SERVICES_SUFFIX))
    if payout.corrections != 0:
        rows.append(_period_row(payout.issue_date, payout.corrections, "Wolt payout correction", period, CORRECTION_SUFFIX))
    rows.append(
        ReportRow(
            date=payout.issue_date,
            amount=-payout.payout,
            kind=FinancialTransaction.KIND_TRANSFER,
            income_type="",
            expense_type="",
            description=f"Wolt payout {payout.invoice_number}",
            external_id=f"{period}|{PAYOUT_SUFFIX}",
        )
    )
    return rows


def payout_external_id(start: date, end: date) -> str:
    return f"{start.isoformat()}|{end.isoformat()}|{PAYOUT_SUFFIX}"


def _wolt_account() -> FinancialAccount:
    accounts = list(FinancialAccount.objects.filter(name=ACCOUNT_NAME))
    if len(accounts) == 0:
        raise FinancialAccount.DoesNotExist
    if len(accounts) > 1:
        raise ValueError("Wolt account matched more than once")
    return accounts[0]


def _report_period(client, number: bytes) -> tuple[date, date] | None:
    typ, data = client.fetch(number, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
    if typ != "OK":
        raise RuntimeError(typ)
    message = message_from_bytes(data[0][1])
    if SENDER not in _header_text(message, "From").lower():
        return None
    match = _SUBJECT_RE.search(_header_text(message, "Subject"))
    if match is None:
        return None
    return _slash_date(match.group(1)), _slash_date(match.group(2))


def _imported(account: FinancialAccount, period: tuple[date, date]) -> bool:
    return FinancialTransaction.objects.filter(
        account=account,
        external_id=payout_external_id(period[0], period[1]),
    ).exists()


def _read_report(client, number: bytes, period: tuple[date, date]) -> WoltReport:
    typ, data = client.fetch(number, "(BODY.PEEK[])")
    if typ != "OK":
        raise RuntimeError(typ)
    message = message_from_bytes(data[0][1])
    pdfs: dict[str, bytes] = {}
    for part in message.walk():
        filename = part.get_filename()
        if filename is None:
            continue
        name = str(make_header(decode_header(filename)))
        if "__payout_report__" in name:
            pdfs["payout"] = part.get_payload(decode=True)
        elif "__sales_report__" in name:
            pdfs["sales"] = part.get_payload(decode=True)
        elif "__" not in name:
            pdfs["invoice"] = part.get_payload(decode=True)
    if set(pdfs) != {"payout", "sales", "invoice"}:
        raise ValueError(f"Wolt report {period[0]} - {period[1]}: expected three PDF attachments")
    return parse_report(period[0], period[1], pdfs["payout"], pdfs["sales"], pdfs["invoice"])


def _store_report(account: FinancialAccount, report: WoltReport) -> None:
    rows = report_rows(report.start, report.end, report.payout, report.sales, report.invoice)
    with transaction.atomic(using=current_finance_db()):
        existing = set(
            FinancialTransaction.objects.filter(
                account=account,
                external_id__in=[row.external_id for row in rows],
            ).values_list("external_id", flat=True)
        )
        created = FinancialTransaction.objects.bulk_create(
            [
                FinancialTransaction(
                    account=account,
                    date=row.date,
                    amount=row.amount,
                    kind=row.kind,
                    income_type=row.income_type,
                    expense_type=row.expense_type,
                    counterparty_name=COUNTERPARTY_NAME,
                    description=row.description,
                    external_id=row.external_id,
                )
                for row in rows
                if row.external_id not in existing
            ]
        )
        record_created(created)


def _sales_order(row: re.Match, has_wolt_plus: bool, has_order_number: bool) -> SalesOrder:
    rest = _SALES_REST_RE.match(row.group(4).strip())
    if rest is None:
        raise ValueError(f"Wolt sales report: cannot parse order {row.group(0)}")
    if has_wolt_plus != (rest.group(1) is not None):
        raise ValueError(f"Wolt sales report: Wolt+ column does not match header in {row.group(0)}")
    wolt_id = rest.group(2) if has_wolt_plus else rest.group(4)
    number = rest.group(3) if has_wolt_plus else rest.group(5)
    if has_order_number != (number is not None):
        raise ValueError(f"Wolt sales report: Order ID column does not match header in {row.group(0)}")
    day = _dot_date(row.group(1))
    hour = int(row.group(2))
    minute = int(row.group(3))
    if hour > 23 or minute > 59:
        raise ValueError(f"Wolt sales report: invalid time in {row.group(0)}")
    return SalesOrder(
        wolt_id=wolt_id,
        order_number=None if number is None else int(number),
        ordered_at=datetime.combine(day, time(hour, minute)),
        wolt_plus=has_wolt_plus and rest.group(1) == "Yes",
        amount=Decimal(row.group(5)),
    )


def _commission_rate(line: str) -> CommissionRate:
    match = _COMMISSION_RE.match(line)
    if match is None:
        raise ValueError(f"Wolt invoice: unknown commission line {line}")
    return CommissionRate(
        wolt_plus=match.group(1) is not None,
        percent=Decimal(match.group(2)),
        sales=Decimal(match.group(3)),
        fee=Decimal(match.group(4)),
        vat_percent=Decimal(match.group(5)),
    )


def _commission(amount: Decimal, rate: CommissionRate) -> Decimal:
    fee = (amount * rate.percent / _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP)
    vat = (fee * rate.vat_percent / _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP)
    return fee + vat


def _period_row(day: date, amount: Decimal, description: str, period: str, suffix: str) -> ReportRow:
    if amount > 0:
        kind = FinancialTransaction.KIND_INCOME
        expense_type = ""
    else:
        kind = FinancialTransaction.KIND_EXPENSE
        expense_type = FinancialTransaction.EXPENSE_FEES
    return ReportRow(
        date=day,
        amount=amount,
        kind=kind,
        income_type="",
        expense_type=expense_type,
        description=description,
        external_id=f"{period}|{suffix}",
    )


def _one(pattern: re.Pattern, text: str, label: str) -> tuple:
    found = pattern.findall(text)
    if len(found) != 1:
        raise ValueError(f"Wolt report: expected one {label} line, found {len(found)}")
    value = found[0]
    if isinstance(value, tuple):
        return value
    return (value,)


def _invoice_number(text: str) -> str:
    found = _INVOICE_NUMBER_RE.findall(text)
    if len(found) == 0:
        raise ValueError("Wolt report: invoice number not found")
    return found[0]


def _issue_date(text: str) -> date:
    found = _ISSUE_DATE_RE.findall(text)
    if len(found) != 1:
        raise ValueError("Wolt payout report: issue date not found")
    return _dot_date(found[0])


def _dot_date(value: str) -> date:
    day, month, year = (int(part) for part in value.split("."))
    return _checked_date(year, month, day)


def _slash_date(value: str) -> date:
    day, month, year = (int(part) for part in value.split("/"))
    return _checked_date(year, month, day)


def _checked_date(year: int, month: int, day: int) -> date:
    if month < 1 or month > 12:
        raise ValueError(f"Invalid month {month}")
    if day < 1 or day > calendar.monthrange(year, month)[1]:
        raise ValueError(f"Invalid day {day}")
    return date(year, month, day)
