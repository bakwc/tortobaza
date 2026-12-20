from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from rsge.models import Waybill
from rsge.translate import translate_waybills
from tortobaza.ai_budget import (
    AI_BUDGET_LIMITS,
    AI_BUDGET_TOTAL_LIMIT,
    AIBudgetExceeded,
    openai_client,
)
from tortobaza.models import OpenAICall


@override_settings(
    TELEGRAM_BOT_TOKEN="bot-token",
    TELEGRAM_CRM_CHAT_ID="crm-chat",
    OPENAI_API_KEY="test-key",
)
class AIBudgetTests(TestCase):
    def _fill(self, purpose: str, count: int) -> None:
        OpenAICall.objects.bulk_create(
            [OpenAICall(purpose=purpose, blocked=False) for _ in range(count)]
        )

    @patch("tortobaza.ai_budget.OpenAI")
    @patch("tortobaza.ai_budget.requests.post")
    def test_purpose_limit_raises_and_alerts_once(self, post, openai_cls):
        post.return_value = MagicMock(status_code=200, json=lambda: {"ok": True, "result": {}})
        self._fill("yandex_address", AI_BUDGET_LIMITS["yandex_address"])
        with self.assertRaises(AIBudgetExceeded):
            openai_client("yandex_address", None)
        with self.assertRaises(AIBudgetExceeded):
            openai_client("yandex_address", None)
        openai_cls.assert_not_called()
        self.assertEqual(post.call_count, 1)
        self.assertEqual(
            OpenAICall.objects.filter(purpose="yandex_address", blocked=True).count(),
            2,
        )

    @patch("tortobaza.ai_budget.OpenAI")
    @patch("tortobaza.ai_budget.requests.post")
    def test_total_limit_raises(self, post, openai_cls):
        post.return_value = MagicMock(status_code=200, json=lambda: {"ok": True, "result": {}})
        self._fill("analytics_composition", AI_BUDGET_TOTAL_LIMIT)
        with self.assertRaises(AIBudgetExceeded):
            openai_client("yandex_address", None)
        openai_cls.assert_not_called()
        self.assertEqual(post.call_count, 1)

    @patch("tortobaza.ai_budget.OpenAI")
    def test_calls_older_than_window_are_ignored(self, openai_cls):
        self._fill("yandex_address", AI_BUDGET_LIMITS["yandex_address"])
        OpenAICall.objects.filter(purpose="yandex_address").update(
            created_at=timezone.now() - timedelta(hours=25),
        )
        client = openai_client("yandex_address", None)
        self.assertIs(client, openai_cls.return_value)
        openai_cls.assert_called_once()

    @patch("tortobaza.ai_budget.OpenAI")
    def test_translate_waybills_stops_when_budget_exhausted(self, openai_cls):
        self._fill("rsge_translate", AI_BUDGET_LIMITS["rsge_translate"])
        Waybill.objects.create(
            rs_id=1,
            waybill_number="1014590180",
            type=3,
            status=1,
            create_date=timezone.now(),
            activate_date=timezone.now(),
            begin_date=timezone.now(),
            buyer_tin="305523715",
            buyer_name="მყიდველი",
            seller_tin="445712532",
            seller_name="შპს თურსა",
            transport_coast=0,
            full_amount=1,
            s_user_id=1,
            is_confirmed=0,
            is_corrected=0,
            seller_st=0,
            is_med=0,
        )
        translate_waybills()
        openai_cls.assert_not_called()
        self.assertEqual(Waybill.objects.get().seller_name_ru, "")
