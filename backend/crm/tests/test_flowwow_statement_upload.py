from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from crm.models import FinancialTransaction
from crm.tests.test_flowwow_statement import _account, _fee, _paid, _statement, _withdrawal

TOKEN = "ingest-token"
URL = "/api/finance/flowwow-statement/"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _upload(name: str, content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=XLSX_TYPE)


@override_settings(SOCIAL_INGEST_TOKEN=TOKEN)
class FlowwowStatementUploadTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_missing_token_is_forbidden(self):
        _account()
        statement = _statement([_paid()])
        response = self.client.post(URL, {"file": _upload("flowwow.xlsx", statement.getvalue())})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_wrong_token_is_forbidden(self):
        _account()
        statement = _statement([_paid()])
        response = self.client.post(
            URL,
            {"file": _upload("flowwow.xlsx", statement.getvalue())},
            HTTP_AUTHORIZATION="Bearer nope",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(FinancialTransaction.objects.count(), 0)

    def test_imports_statement(self):
        _account()
        statement = _statement([_paid(), _fee(), _withdrawal()])
        response = self.client.post(
            URL,
            {"file": _upload("flowwow.xlsx", statement.getvalue())},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"created": 3, "skipped": 0})
        self.assertEqual(FinancialTransaction.objects.count(), 3)

    def test_skips_duplicates(self):
        _account()
        statement = _statement([_paid(), _fee(), _withdrawal()])
        payload = statement.getvalue()
        first = self.client.post(
            URL,
            {"file": _upload("flowwow.xlsx", payload)},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), {"created": 3, "skipped": 0})
        again = self.client.post(
            URL,
            {"file": _upload("flowwow.xlsx", payload)},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), {"created": 0, "skipped": 3})
        self.assertEqual(FinancialTransaction.objects.count(), 3)

    def test_invalid_statement_returns_error(self):
        _account()
        row = _paid()
        row["Transaction type"] = "Refund"
        response = self.client.post(
            URL,
            {"file": _upload("flowwow.xlsx", _statement([row]).getvalue())},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Row 2: unknown transaction type"})
        self.assertEqual(FinancialTransaction.objects.count(), 0)
