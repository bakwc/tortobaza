import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone
from openai import OpenAI

from tortobaza.models import OpenAICall

logger = logging.getLogger(__name__)

AI_BUDGET_WINDOW = timedelta(hours=24)
AI_BUDGET_TOTAL_LIMIT = 3000
AI_BUDGET_LIMITS = {
    "yandex_address": 30,
    "lead_classify": 1000,
    "lead_verify": 100,
    "rsge_translate": 200,
    "catalog_translate": 200,
    "receipt": 100,
    "count_blank": 100,
    "waybill_match": 100,
    "tech_card": 100,
    "analytics_composition": 1000,
}


class AIBudgetExceeded(RuntimeError):
    pass


def _window_calls():
    return OpenAICall.objects.filter(created_at__gte=timezone.now() - AI_BUDGET_WINDOW)


def ai_budget_left(purpose: str) -> bool:
    if _window_calls().filter(purpose=purpose, blocked=False).count() >= AI_BUDGET_LIMITS[purpose]:
        return False
    return _window_calls().filter(blocked=False).count() < AI_BUDGET_TOTAL_LIMIT


def _alert_once(purpose: str) -> None:
    already = _window_calls().filter(purpose=purpose, blocked=True).exists()
    OpenAICall.objects.create(purpose=purpose, blocked=True)
    if already:
        return
    logger.error("openai budget exceeded purpose=%s", purpose)
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_CRM_CHAT_ID:
        return
    response = requests.post(
        f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
        json={
            "chat_id": settings.TELEGRAM_CRM_CHAT_ID,
            "text": (
                f"AI бюджет исчерпан: {purpose}. "
                f"Лимит {AI_BUDGET_LIMITS[purpose]} за 24 часа, общий {AI_BUDGET_TOTAL_LIMIT}. "
                "Дальнейшие вызовы OpenAI по этой задаче остановлены."
            ),
            "disable_web_page_preview": True,
        },
        timeout=(3, 5),
    )
    response.raise_for_status()
    data = response.json()
    if not data["ok"]:
        raise RuntimeError(data)


def openai_client(purpose: str, timeout: int | None) -> OpenAI:
    if not ai_budget_left(purpose):
        _alert_once(purpose)
        raise AIBudgetExceeded(purpose)
    OpenAICall.objects.create(purpose=purpose, blocked=False)
    if timeout is None:
        return OpenAI(api_key=settings.OPENAI_API_KEY)
    return OpenAI(api_key=settings.OPENAI_API_KEY, timeout=timeout)
