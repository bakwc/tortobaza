from datetime import date
from decimal import Decimal
from email.message import EmailMessage
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from crm.models import FinancialAccount, FinancialTransaction
from crm.wolt_reports import (
    import_wolt_reports,
    parse_invoice,
    parse_payout_report,
    parse_report,
    parse_sales_report,
    payout_external_id,
)

PAYOUT_TEXT = """Wolt Georgia LLC
GEO/26/405260042/1/290245
Payout report
All prices are in GEL
Goods sold Total amount (excl. VAT) VAT% VAT GEL Total amount (incl. VAT)
Total goods sold Wolt delivery  151.71 18.00%  27.29  179.00
Total goods sold  151.71  27.29  179.00
Deliveries and services sold Total amount (excl. VAT) VAT% VAT GEL Total amount (incl. VAT)
Total deliveries and services sold  0.00  0.00  0.00
Total goods sold  179.00
Payout corrections  0.00
Invoice from Wolt to merchant total  -65.49
Payout amount  113.51
Date of issue  20.12.2026
Date of supply  20.12.2026
Time frame  16.12.2026 - 20.12.2026
"""

SALES_TEXT = """Wolt Georgia LLC
GEO/26/405260042/1/290245
Sales Report 20.12.2026
Date # Wolt+ ID Order ID Value VAT 0% Delivery Total goods daily (incl. VAT)
16.12.2026 20\x0047\x0014 1 Yes 6b22b0ed075c1c36218d96ad 325  32.00  27.12 Delivery  32.00
18.12.2026 19\x0010\x0001 2 No 6b25460aef4b155f352cfea4 326  25.00  21.19 Delivery  25.00
20.12.2026 19\x0024\x0033 3 No 6b27e1c442952b712e89c779 327  64.00  54.24 Delivery  122.00
20.12.2026 20\x0011\x0047 4 Yes 6b27edcfbf1f065b74068f3b 328  58.00  49.16 Delivery
Total  179.00  151.71  179.00
VAT % Sales (incl. VAT) VAT amount
18.00  179.00  27.29
Time frame  16.12.2026 - 20.12.2026
"""

INVOICE_TEXT = """Wolt Georgia LLC
GEO/26/405260042/1/290245
Invoice
All prices are in GEL
Wolt commission Sales Fee (excl. VAT) VAT % VAT GEL Total fee (incl. VAT)
Commission, delivery 30%  89.00  26.70 18.00%  4.81  31.51
Commission, Wolt+ delivery 32%  90.00  28.80 18.00%  5.18  33.98
Total  179.00  55.50  9.99  65.49
Product sales Tranche Total amount (excl. VAT) VAT % VAT GEL Total price (incl. VAT)
Total  0.00  0.00  0.00
VAT % Total (excl. VAT) VAT GEL Total (incl. VAT)
18.00  55.50  9.99  65.49
Invoice amount  65.49
Date of issue  20.12.2026
Time frame  16.12.2026 - 20.12.2026
"""

OLD_PAYOUT_TEXT = """GEO/26/405260042/1/282478
Payout report
Total goods sold Wolt delivery  261.04 18.00%  46.96  308.00
Total goods sold  261.04  46.96  308.00
Total deliveries and services sold  0.00  0.00  0.00
Total goods sold  308.00
Payout corrections  0.00
Invoice from Wolt to merchant total  -125.90
Payout amount  182.10
Date of issue  10.12.2026
"""

OLD_SALES_TEXT = """GEO/26/405260042/1/282478
Sales Report 10.12.2026
Date # Wolt+ ID Value VAT 0% Delivery Total goods daily (incl. VAT)
06.12.2026 19\x0047\x0027 1 Yes 6b15742996fbaaa8bdb2c782  127.00  107.64 Delivery  127.00
07.12.2026 16\x0024\x0058 2 Yes 6b1697b84ff638d9629bc56e  141.00  119.50 Delivery  181.00
07.12.2026 18\x0015\x0044 3 Yes 6b16b092db6501f783d22e21  40.00  33.90 Delivery
Total  308.00  261.04  308.00
VAT % Sales (incl. VAT) VAT amount
18.00  308.00  46.96
Additional fees ID without VAT VAT % VAT GEL with VAT
Venue Late 26 minutes for purchase 6b15742996fbaaa8bdb2c782 6b15742996fbaaa8bdb2c782  4.41 18  0.79  5.20
Venue Late 22 minutes for purchase 6b142934e0113e7a3279c1a6 6b142934e0113e7a3279c1a6  3.73 18  0.67  4.40
Total  8.14  1.46  9.60
Time frame  06.12.2026 - 10.12.2026
"""

OLD_INVOICE_TEXT = """GEO/26/405260042/1/282478
Invoice
Wolt commission Sales Fee (excl. VAT) VAT % VAT GEL Total fee (incl. VAT)
Commission, Wolt+ delivery 32%  308.00  98.56 18.00%  17.74  116.30
Total  308.00  98.56  17.74  116.30
Additional fees Count without VAT VAT % VAT GEL with VAT
Venue lateness 2  8.14 18.00%  1.46  9.60
Total  8.14  1.46  9.60
Product sales Tranche Total amount (excl. VAT) VAT % VAT GEL Total price (incl. VAT)
Total  0.00  0.00  0.00
Invoice amount  125.90
Date of issue  10.12.2026
"""

PLAIN_SALES_TEXT = """GEO/26/405260042/1/193817
Sales Report 31.08.2026
Date # ID Value VAT 0% Delivery Total goods daily (incl. VAT)
27.08.2026 12\x0044\x0052 1 6a8ff109c1362e7c4461c331  15.00  15.00 Delivery  15.00
Total  15.00  15.00  15.00
VAT % Sales (incl. VAT) VAT amount
0.00  15.00  0.00
Time frame  26.08.2026 - 31.08.2026
"""

TEXTS = {
    b"new-payout": PAYOUT_TEXT,
    b"new-sales": SALES_TEXT,
    b"new-invoice": INVOICE_TEXT,
    b"old-payout": OLD_PAYOUT_TEXT,
    b"old-sales": OLD_SALES_TEXT,
    b"old-invoice": OLD_INVOICE_TEXT,
}

START = date(2026, 12, 16)
END = date(2026, 12, 21)
SUBJECT = "Sweet&Chill - Wolt payout report 16/12/2026 - 21/12/2026"


def _account() -> FinancialAccount:
    return FinancialAccount.objects.create(
        name="Wolt",
        kind=FinancialAccount.KIND_VIRTUAL,
        currency="GEL",
    )


def _email(sender: str, subject: str, prefix: str) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["Subject"] = subject
    message.set_content("report")
    message.add_attachment(
        f"{prefix}-invoice".encode(),
        maintype="application",
        subtype="pdf",
        filename="Sweet&Chill_2026-12-20_00:00:00.000_6b28.pdf",
    )
    message.add_attachment(
        f"{prefix}-sales".encode(),
        maintype="application",
        subtype="pdf",
        filename="Sweet&Chill__sales_report__hexa_monthly__2026-12-16__2026-12-21.pdf",
    )
    message.add_attachment(
        f"{prefix}-payout".encode(),
        maintype="application",
        subtype="pdf",
        filename="Sweet&Chill__payout_report__hexa_monthly__2026-12-16__2026-12-21.pdf",
    )
    return message.as_bytes()


class FakeIMAP:
    def __init__(self, messages: dict[bytes, bytes]):
        self.messages = messages
        self.fetched_bodies: list[bytes] = []
        self.selected = None

    def login(self, user, password):
        return "OK", [b""]

    def select(self, mailbox, readonly=False):
        self.selected = (mailbox, readonly)
        return "OK", [b""]

    def search(self, charset, *criteria):
        return "OK", [b" ".join(self.messages)]

    def fetch(self, number, parts):
        raw = self.messages[number]
        if parts == "(BODY.PEEK[])":
            self.fetched_bodies.append(number)
            return "OK", [(b"", raw)]
        header_end = raw.index(b"\n\n")
        return "OK", [(b"", raw[: header_end + 2])]

    def logout(self):
        return "BYE", [b""]


def _pdf_text(data: bytes) -> str:
    return TEXTS[data]


class ParseWoltReportTests(TestCase):
    def test_parses_payout_report(self):
        payout = parse_payout_report(PAYOUT_TEXT)
        self.assertEqual(payout.invoice_number, "GEO/26/405260042/1/290245")
        self.assertEqual(payout.issue_date, date(2026, 12, 20))
        self.assertEqual(payout.goods, Decimal("179.00"))
        self.assertEqual(payout.invoice_total, Decimal("-65.49"))
        self.assertEqual(payout.payout, Decimal("113.51"))

    def test_rejects_payout_that_does_not_add_up(self):
        with self.assertRaises(ValueError):
            parse_payout_report(PAYOUT_TEXT.replace("Payout amount  113.51", "Payout amount  113.52"))

    def test_parses_sales_report_with_wolt_plus_and_order_numbers(self):
        sales = parse_sales_report(SALES_TEXT)
        self.assertEqual(sales.total, Decimal("179.00"))
        self.assertEqual(
            [(order.order_number, order.wolt_plus, order.amount) for order in sales.orders],
            [
                (325, True, Decimal("32.00")),
                (326, False, Decimal("25.00")),
                (327, False, Decimal("64.00")),
                (328, True, Decimal("58.00")),
            ],
        )
        self.assertEqual(sales.orders[0].ordered_at.hour, 20)
        self.assertEqual(sales.orders[0].ordered_at.minute, 47)
        self.assertEqual(sales.orders[0].ordered_at.date(), date(2026, 12, 16))

    def test_parses_sales_report_without_wolt_plus_column(self):
        sales = parse_sales_report(PLAIN_SALES_TEXT)
        self.assertEqual(len(sales.orders), 1)
        self.assertIsNone(sales.orders[0].order_number)
        self.assertFalse(sales.orders[0].wolt_plus)
        self.assertEqual(sales.orders[0].wolt_id, "6a8ff109c1362e7c4461c331")

    def test_parses_late_fees_for_orders_of_earlier_reports(self):
        sales = parse_sales_report(OLD_SALES_TEXT)
        self.assertEqual(
            [(fee.wolt_id, fee.amount) for fee in sales.late_fees],
            [
                ("6b15742996fbaaa8bdb2c782", Decimal("5.20")),
                ("6b142934e0113e7a3279c1a6", Decimal("4.40")),
            ],
        )

    def test_rejects_unknown_additional_fee(self):
        text = OLD_SALES_TEXT.replace("Venue Late 26 minutes", "Packaging 26 minutes")
        with self.assertRaises(ValueError):
            parse_sales_report(text)

    def test_parses_invoice_rates(self):
        invoice = parse_invoice(INVOICE_TEXT)
        self.assertEqual(invoice.amount, Decimal("65.49"))
        self.assertEqual(
            [(rate.wolt_plus, rate.percent, rate.vat_percent) for rate in invoice.rates],
            [(False, Decimal("30"), Decimal("18.00")), (True, Decimal("32"), Decimal("18.00"))],
        )

    def test_rejects_unknown_invoice_fee(self):
        text = INVOICE_TEXT.replace("Product sales", "Additional fees\nBags 1  1.00 18.00%  0.18  1.18\nProduct sales")
        with self.assertRaises(ValueError):
            parse_invoice(text)


class ImportWoltReportsTests(TestCase):
    def setUp(self):
        self.imap_patcher = patch("crm.wolt_reports.imaplib.IMAP4_SSL")
        self.imap = self.imap_patcher.start()
        self.addCleanup(self.imap_patcher.stop)
        self.text_patcher = patch("crm.wolt_reports.pdf_text", side_effect=_pdf_text)
        self.text_patcher.start()
        self.addCleanup(self.text_patcher.stop)

    def _serve(self, messages: dict[bytes, bytes]) -> FakeIMAP:
        fake = FakeIMAP(messages)
        self.imap.return_value = fake
        return fake

    def test_creates_income_and_commission_per_order_and_payout(self):
        account = _account()
        fake =         self._serve({b"1": _email("Wolt <info@wolt.com>", SUBJECT, "new")})

        import_wolt_reports()

        self.assertEqual(fake.selected, ('"[Gmail]/All Mail"', True))
        rows = {tx.external_id: tx for tx in FinancialTransaction.objects.filter(account=account)}
        self.assertEqual(len(rows), 9)
        income = rows["6b22b0ed075c1c36218d96ad|325|2026-12-16 20:47|income"]
        self.assertEqual(income.date, date(2026, 12, 16))
        self.assertEqual(income.amount, Decimal("32.00"))
        self.assertEqual(income.kind, FinancialTransaction.KIND_INCOME)
        self.assertEqual(income.income_type, FinancialTransaction.INCOME_ONLINE)
        fee = rows["6b22b0ed075c1c36218d96ad|fee"]
        self.assertEqual(fee.amount, Decimal("-12.08"))
        self.assertEqual(fee.kind, FinancialTransaction.KIND_EXPENSE)
        self.assertEqual(fee.expense_type, FinancialTransaction.EXPENSE_FEES)
        self.assertEqual(rows["6b25460aef4b155f352cfea4|fee"].amount, Decimal("-8.85"))
        self.assertEqual(rows["6b27e1c442952b712e89c779|fee"].amount, Decimal("-22.66"))
        self.assertEqual(rows["6b27edcfbf1f065b74068f3b|fee"].amount, Decimal("-21.90"))
        payout = rows[payout_external_id(START, END)]
        self.assertEqual(payout.date, date(2026, 12, 20))
        self.assertEqual(payout.amount, Decimal("-113.51"))
        self.assertEqual(payout.kind, FinancialTransaction.KIND_TRANSFER)
        self.assertEqual(
            sum((tx.amount for tx in rows.values()), Decimal("0")),
            Decimal("0"),
        )

    def test_creates_late_fees_dated_by_the_report(self):
        _account()
        self._serve(
            {b"1": _email("Wolt <info@wolt.com>", "Sweet&Chill - Wolt payout report 06/12/2026 - 11/12/2026", "old")}
        )

        import_wolt_reports()

        late = FinancialTransaction.objects.get(
            external_id="6b142934e0113e7a3279c1a6|2026-12-06|2026-12-11|late"
        )
        self.assertEqual(late.amount, Decimal("-4.40"))
        self.assertEqual(late.date, date(2026, 12, 10))
        self.assertEqual(late.expense_type, FinancialTransaction.EXPENSE_FEES)
        self.assertEqual(FinancialTransaction.objects.count(), 9)

    def test_second_run_downloads_nothing_and_creates_nothing(self):
        _account()
        fake = self._serve({b"1": _email("Wolt <info@wolt.com>", SUBJECT, "new")})

        import_wolt_reports()
        import_wolt_reports()

        self.assertEqual(fake.fetched_bodies, [b"1"])
        self.assertEqual(FinancialTransaction.objects.count(), 9)

    def test_ignores_other_senders_and_subjects(self):
        _account()
        self._serve(
            {
                b"1": _email("Juro <noreply@juro.com>", SUBJECT, "new"),
                b"2": _email("Wolt <info@wolt.com>", "Fully signed contract", "new"),
            }
        )

        import_wolt_reports()

        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_mismatched_invoice_creates_nothing(self):
        _account()
        broken = dict(TEXTS)
        broken[b"new-invoice"] = INVOICE_TEXT.replace("Invoice amount  65.49", "Invoice amount  65.50")
        self.text_patcher.stop()
        with patch("crm.wolt_reports.pdf_text", side_effect=lambda data: broken[data]):
            self._serve({b"1": _email("Wolt <info@wolt.com>", SUBJECT, "new")})
            with self.assertRaises(ValueError):
                import_wolt_reports()
        self.text_patcher.start()

        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_missing_account_fails(self):
        self._serve({b"1": _email("Wolt <info@wolt.com>", SUBJECT, "new")})
        with self.assertRaises(FinancialAccount.DoesNotExist):
            import_wolt_reports()

    def test_parse_report_checks_invoice_numbers(self):
        with self.assertRaises(ValueError):
            parse_report(START, END, b"new-payout", b"new-sales", b"old-invoice")

    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_wolt_bog_transfers", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_wolt_order_links", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.import_card_sms", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_invoices", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_waybills", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_flowwow_catalog_if_stale", lambda: None)
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_flowwow_orders")
    @patch("crm.management.commands.sync_crm_orders_to_telegram.sync_crm_order_to_telegram")
    def test_command_imports_wolt_reports(self, _telegram, _flowwow):
        FinancialAccount.objects.create(name="PayPal", kind=FinancialAccount.KIND_VIRTUAL, currency="USD")
        _account()
        self._serve({b"1": _email("Wolt <info@wolt.com>", SUBJECT, "new")})

        call_command("sync_crm_orders_to_telegram")

        self.assertEqual(FinancialTransaction.objects.count(), 9)
