import base64
import json
import logging
import time

from django.conf import settings
from pydantic import BaseModel

from inventory.receipts import RECEIPT_TIMEOUT_SECONDS, decimal_text
from menu.models import Ingredient, SemiProduct
from tortobaza.ai_budget import openai_client

logger = logging.getLogger(__name__)

COUNT_BLANK_MODEL = "gpt-6.2-sol"

COUNT_BLANK_PROMPT = """You read a photo of a handwritten inventory blank titled "Ревизия продуктов".

Columns are Category, Product, Remaining, To buy, and Comment. Read only the Remaining column. Skip rows whose Remaining cell is empty.

The user message is a JSON list of stock items: {key, name, unit}. unit is g (grams), ml (milliliters), or pcs (pieces). key looks like "ingredient:5" or "semi_product:3".

printed_name is the product name copied exactly as printed on the blank. Keep the word order. Do not reorder words, translate, or correct spelling. "Манго пюре" stays "Манго пюре" and never becomes "Пюре манго".

written is the handwritten remaining value exactly as written. Use an empty string when the cell is unreadable.

component is a key from that list only when the printed name clearly matches one entry. Otherwise component is null. Never invent a key.

quantity is the remaining amount in the matched item's unit, a decimal string with a dot such as "500" or "2":
- For g and ml, decide from the handwriting. Small fractional values such as 0.5 or 0.7 are kilograms or liters, so 0.5 is "500" and 0.7 is "700". A value such as 500 is already grams or milliliters and stays "500".
- pcs stays as written.
When the number cannot be read, or component is null, quantity is null.
Return one line per filled remaining cell.
"""


class RecognizedCountLine(BaseModel):
    printed_name: str
    written: str
    component: str | None
    quantity: str | None


class RecognizedCount(BaseModel):
    lines: list[RecognizedCountLine]


def catalog_rows() -> list[dict]:
    rows = [
        {"key": f"ingredient:{row.pk}", "name": row.name, "unit": row.unit}
        for row in Ingredient.objects.filter(is_active=True).order_by("name")
    ]
    rows.extend(
        {"key": f"semi_product:{row.pk}", "name": row.name, "unit": row.unit}
        for row in SemiProduct.objects.filter(is_produced=True).order_by("name")
    )
    return rows


def recognized_payload(parsed: RecognizedCount) -> dict:
    return {
        "lines": [
            {
                "printed_name": line.printed_name,
                "written": line.written,
                "component": line.component,
                "quantity": None if line.quantity is None else decimal_text(line.quantity),
            }
            for line in parsed.lines
        ],
    }


def recognize_count_blank(jpeg_bytes: bytes) -> dict:
    rows = catalog_rows()
    known = {row["key"] for row in rows}
    catalog = json.dumps(rows, ensure_ascii=False)
    encoded = base64.b64encode(jpeg_bytes).decode("ascii")
    logger.info(
        "count blank openai request model=%s jpeg_bytes=%s items=%s key_set=%s",
        COUNT_BLANK_MODEL,
        len(jpeg_bytes),
        len(rows),
        bool(settings.OPENAI_API_KEY),
    )
    started = time.monotonic()
    client = openai_client("count_blank", RECEIPT_TIMEOUT_SECONDS)
    response = client.responses.parse(
        model=COUNT_BLANK_MODEL,
        instructions=COUNT_BLANK_PROMPT,
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": catalog},
                    {
                        "type": "input_image",
                        "image_url": f"data:image/jpeg;base64,{encoded}",
                        "detail": "high",
                    },
                ],
            }
        ],
        text_format=RecognizedCount,
        store=False,
    )
    logger.info("count blank openai response elapsed=%.1fs", time.monotonic() - started)
    parsed = response.output_parsed
    if parsed is None:
        logger.error("count blank openai response had no parsed output")
        raise ValueError("Inventory blank recognition returned no data.")
    for line in parsed.lines:
        if line.component is not None and line.component not in known:
            raise ValueError(f"Unknown component {line.component}.")
    return recognized_payload(parsed)
