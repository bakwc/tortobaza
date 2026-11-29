import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openai.lib._pydantic import to_strict_json_schema
from PIL import Image
from rest_framework.test import APIClient

from accounts.permissions import grant
from inventory.count_blank import COUNT_BLANK_MODEL, RecognizedCount, RecognizedCountLine, recognize_count_blank
from menu.models import UNIT_GRAM, Ingredient, SemiProduct


def jpeg_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def png_upload() -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (12, 12), "white").save(buffer, format="PNG")
    return SimpleUploadedFile("blank.png", buffer.getvalue(), content_type="image/png")


def parsed_blank(flour_key: str, cream_key: str) -> RecognizedCount:
    return RecognizedCount(
        lines=[
            RecognizedCountLine(
                printed_name="Мука, г",
                written="0.5",
                component=flour_key,
                quantity="500",
            ),
            RecognizedCountLine(
                printed_name="Крем, г",
                written="1.2",
                component=cream_key,
                quantity="1200",
            ),
            RecognizedCountLine(
                printed_name="Манго пюре",
                written="0.7",
                component=None,
                quantity=None,
            ),
        ]
    )


class RecognizeCountBlankTests(TestCase):
    def test_structured_schema_accepts_optional_fields(self):
        schema = to_strict_json_schema(RecognizedCount)
        self.assertEqual(schema["type"], "object")
        self.assertNotIn("(?", json.dumps(schema))

    @patch("inventory.count_blank.OpenAI")
    def test_maps_model_output(self, openai_cls):
        flour = Ingredient.objects.create(name="Мука", unit=UNIT_GRAM)
        Ingredient.objects.create(name="Скрытая мука", unit=UNIT_GRAM, is_active=False)
        cream = SemiProduct.objects.create(
            name="Крем",
            unit=UNIT_GRAM,
            yield_quantity=Decimal("1000"),
            is_produced=True,
        )
        SemiProduct.objects.create(
            name="Сироп",
            unit=UNIT_GRAM,
            yield_quantity=Decimal("500"),
            is_produced=False,
        )
        flour_key = f"ingredient:{flour.pk}"
        cream_key = f"semi_product:{cream.pk}"
        openai_cls.return_value.responses.parse.return_value.output_parsed = parsed_blank(flour_key, cream_key)
        recognized = recognize_count_blank(jpeg_bytes())
        self.assertEqual(
            recognized,
            {
                "lines": [
                    {
                        "printed_name": "Мука, г",
                        "written": "0.5",
                        "component": flour_key,
                        "quantity": "500",
                    },
                    {
                        "printed_name": "Крем, г",
                        "written": "1.2",
                        "component": cream_key,
                        "quantity": "1200",
                    },
                    {
                        "printed_name": "Манго пюре",
                        "written": "0.7",
                        "component": None,
                        "quantity": None,
                    },
                ],
            },
        )
        call = openai_cls.return_value.responses.parse.call_args.kwargs
        self.assertEqual(call["model"], COUNT_BLANK_MODEL)
        self.assertIs(call["text_format"], RecognizedCount)
        self.assertFalse(call["store"])
        catalog = call["input"][0]["content"][0]["text"]
        self.assertIn(flour_key, catalog)
        self.assertIn(cream_key, catalog)
        self.assertIn("Мука", catalog)
        self.assertNotIn("Скрытая мука", catalog)
        self.assertNotIn("Сироп", catalog)
        self.assertTrue(call["input"][0]["content"][1]["image_url"].startswith("data:image/jpeg;base64,"))

    @patch("inventory.count_blank.OpenAI")
    def test_unknown_component_raises(self, openai_cls):
        Ingredient.objects.create(name="Мука", unit=UNIT_GRAM)
        openai_cls.return_value.responses.parse.return_value.output_parsed = parsed_blank(
            "ingredient:999999",
            "semi_product:1",
        )
        with self.assertRaises(ValueError):
            recognize_count_blank(jpeg_bytes())

    @patch("inventory.count_blank.OpenAI")
    def test_empty_model_output_raises(self, openai_cls):
        openai_cls.return_value.responses.parse.return_value.output_parsed = None
        with self.assertRaises(ValueError):
            recognize_count_blank(jpeg_bytes())


class InventoryCountRecognizeApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user("chef", password="x")
        grant(self.staff, "edit_inventory")

    def test_png_is_recognized(self):
        self.client.force_authenticate(self.staff)
        recognized = {
            "lines": [
                {
                    "printed_name": "Мука, г",
                    "written": "0.5",
                    "component": "ingredient:1",
                    "quantity": "500",
                }
            ]
        }
        with patch("inventory.views.recognize_count_blank", return_value=recognized):
            response = self.client.post(
                "/api/inventory/inventory-counts/recognize/",
                {"image": png_upload()},
                format="multipart",
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), recognized)

    def test_rejects_other_extensions(self):
        self.client.force_authenticate(self.staff)
        upload = SimpleUploadedFile("blank.txt", b"nope", content_type="text/plain")
        response = self.client.post(
            "/api/inventory/inventory-counts/recognize/",
            {"image": upload},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
