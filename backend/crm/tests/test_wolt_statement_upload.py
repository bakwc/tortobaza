from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from crm.models import CrmOrder
from crm.tests.test_wolt_statement import _piece_card, _row, _statement
from menu.tests.fixtures import MenuFixture

TOKEN = "ingest-token"
URL = "/api/crm/wolt-statement/"
CSV_TYPE = "text/csv"


def _upload(name: str, content: bytes):
    return SimpleUploadedFile(name, content, content_type=CSV_TYPE)


@override_settings(SOCIAL_INGEST_TOKEN=TOKEN)
class WoltStatementUploadTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.menu = MenuFixture()
        _piece_card("Пирог с вишней", self.menu)

    def test_missing_token_is_forbidden(self):
        statement = _statement([_row(318, "1x Пирог с вишней 49 GEL", "49")])
        response = self.client.post(URL, {"file": _upload("wolt.csv", statement.getvalue())})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CrmOrder.objects.filter(wolt_order_id__isnull=False).count(), 0)

    def test_wrong_token_is_forbidden(self):
        statement = _statement([_row(318, "1x Пирог с вишней 49 GEL", "49")])
        response = self.client.post(
            URL,
            {"file": _upload("wolt.csv", statement.getvalue())},
            HTTP_AUTHORIZATION="Bearer nope",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CrmOrder.objects.filter(wolt_order_id__isnull=False).count(), 0)

    def test_imports_statement(self):
        statement = _statement([_row(318, "1x Пирог с вишней 49 GEL", "49")])
        response = self.client.post(
            URL,
            {"file": _upload("wolt.csv", statement.getvalue())},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"created": 1, "skipped": 0, "rejected": 0})
        order = CrmOrder.objects.get(wolt_order_id=318)
        self.assertIsNone(order.created_by_id)

    def test_skips_duplicates(self):
        statement = _statement([_row(318, "1x Пирог с вишней 49 GEL", "49")])
        payload = statement.getvalue()
        first = self.client.post(
            URL,
            {"file": _upload("wolt.csv", payload)},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), {"created": 1, "skipped": 0, "rejected": 0})
        again = self.client.post(
            URL,
            {"file": _upload("wolt.csv", payload)},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), {"created": 0, "skipped": 1, "rejected": 0})
        self.assertEqual(CrmOrder.objects.filter(wolt_order_id=318).count(), 1)

    def test_invalid_statement_returns_error(self):
        statement = _statement([_row(318, "1x Пирог с вишней 49 GEL", "50")])
        response = self.client.post(
            URL,
            {"file": _upload("wolt.csv", statement.getvalue())},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Row 2: items total does not match price"})
        self.assertEqual(CrmOrder.objects.filter(wolt_order_id__isnull=False).count(), 0)
