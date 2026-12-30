import json
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests
from django.test import TestCase, override_settings

from crm.models import CrmOrder, CrmOrderReview
from crm.telegram import sync_recent_reviews_to_telegram

_TB = ZoneInfo("Asia/Tbilisi")
_NOW = datetime(2026, 12, 29, 20, 0, tzinfo=_TB)


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


@override_settings(
    TELEGRAM_BOT_TOKEN="bot-token",
    TELEGRAM_READY_CAKES_CHAT_ID="ready-chat",
)
class ReviewTelegramTests(TestCase):
    def setUp(self):
        self.calls = []
        self._next_id = 400
        self.post_patcher = patch("crm.telegram.requests.post", side_effect=self._post)
        self.post_patcher.start()
        self.addCleanup(self.post_patcher.stop)

    def _post(self, url, **kwargs):
        json_body = kwargs["json"]
        method = url.rsplit("/", 1)[-1]
        self.calls.append({"method": method, "payload": json_body})
        if method == "editMessageText":
            return FakeResponse({"ok": True, "result": {"message_id": json_body["message_id"]}})
        message_id = self._next_id
        self._next_id += 1
        return FakeResponse({"ok": True, "result": {"message_id": message_id}})

    def _order(self, **overrides) -> CrmOrder:
        fields = {
            "date": date(2026, 12, 27),
            "contact": "595516336",
            "nickname": "Вокал Батуми Vocal Batumi",
            "fulfillment_type": CrmOrder.FULFILLMENT_PICKUP,
            "cake_price": Decimal("80.00"),
            "ready_photos_message_id": 324,
        }
        fields.update(overrides)
        return CrmOrder.objects.create(**fields)

    def _review(self, order: CrmOrder, created_at: datetime, **overrides) -> CrmOrderReview:
        fields = {
            "order": order,
            "rating": 5,
            "text": "спасибо, очень вкусный пирог 🤍",
        }
        fields.update(overrides)
        review = CrmOrderReview.objects.create(**fields)
        CrmOrderReview.objects.filter(pk=review.pk).update(created_at=created_at)
        review.refresh_from_db()
        return review

    def _sync(self) -> None:
        sync_recent_reviews_to_telegram(_NOW)

    def test_posts_reply_for_review_in_two_day_window(self):
        order = self._order()
        order.refresh_from_db()
        review = self._review(order, datetime(2026, 12, 27, 10, 55, tzinfo=_TB))
        self._sync()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")
        payload = self.calls[0]["payload"]
        self.assertEqual(payload["chat_id"], "ready-chat")
        self.assertEqual(payload["reply_to_message_id"], 324)
        self.assertEqual(
            payload["text"],
            "Отзыв: 5/5\n"
            "спасибо, очень вкусный пирог 🤍\n"
            "\n"
            "Кто оставил: Вокал Батуми Vocal Batumi · 595516336 · Вокал Батуми Vocal Batumi",
        )
        review.refresh_from_db()
        self.assertEqual(review.telegram_message_id, 400)

    def test_review_older_than_two_calendar_days_is_not_posted(self):
        order = self._order()
        self._review(order, datetime(2026, 12, 26, 23, 59, tzinfo=_TB))
        self._sync()
        self.assertEqual(self.calls, [])

    def test_without_ready_photos_message_id_does_not_post(self):
        order = self._order(ready_photos_message_id=None)
        self._review(order, datetime(2026, 12, 28, 12, 0, tzinfo=_TB))
        self._sync()
        self.assertEqual(self.calls, [])

    def test_edited_review_calls_edit_message_text(self):
        order = self._order()
        review = self._review(order, datetime(2026, 12, 28, 12, 0, tzinfo=_TB))
        self._sync()
        review.refresh_from_db()
        message_id = review.telegram_message_id
        self.calls.clear()
        review.rating = 4
        review.text = "Чуть сухо"
        review.save(update_fields=["rating", "text", "updated_at"])
        self._sync()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "editMessageText")
        payload = self.calls[0]["payload"]
        self.assertEqual(payload["chat_id"], "ready-chat")
        self.assertEqual(payload["message_id"], message_id)
        self.assertIn("Отзыв: 4/5", payload["text"])
        self.assertIn("Чуть сухо", payload["text"])

    def test_already_posted_review_is_not_sent_again(self):
        order = self._order()
        review = self._review(order, datetime(2026, 12, 28, 12, 0, tzinfo=_TB))
        self._sync()
        review.refresh_from_db()
        self.assertEqual(review.telegram_message_id, 400)
        self.calls.clear()
        self._sync()
        methods = [call["method"] for call in self.calls]
        self.assertNotIn("sendMessage", methods)
        review.refresh_from_db()
        self.assertEqual(review.telegram_message_id, 400)
