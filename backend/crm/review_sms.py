from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

from crm.models import CrmOrder, CrmOrderSms
from crm.sms import send_sms
from menu.models import TechCardCategory

_TB = ZoneInfo("Asia/Tbilisi")
_CUTOFF = time(16, 0)
_SAME_DAY_AT = time(19, 0)
_NEXT_DAY_AT = time(12, 0)
_SEND_WINDOW = timedelta(hours=3)
_KIND_PRIORITY = (
    TechCardCategory.REVIEW_KIND_CAKE,
    TechCardCategory.REVIEW_KIND_PIE,
    TechCardCategory.REVIEW_KIND_DESSERT,
)
_KIND_WORDS = {
    TechCardCategory.REVIEW_KIND_CAKE: "торт",
    TechCardCategory.REVIEW_KIND_PIE: "пирог",
    TechCardCategory.REVIEW_KIND_DESSERT: "десерт",
}


def review_sms_due_at(order: CrmOrder, delivered_at: datetime) -> datetime:
    delivered = delivered_at.astimezone(_TB)
    if not order.is_gift and delivered.time() < _CUTOFF:
        return datetime.combine(delivered.date(), _SAME_DAY_AT, tzinfo=_TB)
    return datetime.combine(delivered.date() + timedelta(days=1), _NEXT_DAY_AT, tzinfo=_TB)


def _georgian_destination(order: CrmOrder, party: str) -> str | None:
    phones = [
        phone["value"]
        for phone in order.phones
        if phone["party"] == party and phone["value"].isdigit() and phone["value"].startswith("995")
    ]
    if not phones:
        return None
    return phones[0][3:]


def review_sms_destination(order: CrmOrder) -> str | None:
    sender = _georgian_destination(order, "sender")
    if sender is not None:
        return sender
    if order.is_gift:
        return None
    return _georgian_destination(order, "recipient")


def review_sms_content(order: CrmOrder) -> str:
    kinds = set()
    for item in order.items.all():
        if item.tech_card_id is None or item.tech_card.category_id is None:
            continue
        if item.tech_card.category.review_kind:
            kinds.add(item.tech_card.category.review_kind)
    link = f"{settings.SITE_URL.removeprefix('https://')}/r/{order.review_token}"
    for kind in _KIND_PRIORITY:
        if kind in kinds:
            return f"Здравствуйте! Как вам {_KIND_WORDS[kind]}? Оцените заказ: {link}"
    return f"Здравствуйте! Оцените заказ: {link}"


def _delivered_at(order: CrmOrder) -> datetime | None:
    for event in order.events.all():
        status = event.changes.get("status")
        if status is not None and status["new"] == CrmOrder.STATUS_DELIVERED:
            return event.created_at
    return None


def _problem_changed_after(order: CrmOrder, due_at: datetime) -> bool:
    for event in order.events.all():
        if event.created_at <= due_at:
            return False
        if "is_problem" in event.changes:
            return True
    return False


def send_due_review_sms(now: datetime) -> None:
    orders = (
        CrmOrder.objects.filter(
            deleted=False,
            status=CrmOrder.STATUS_DELIVERED,
            is_problem=False,
            review__isnull=True,
        )
        .exclude(sms_messages__review_requested=True)
        .prefetch_related("events", "items__tech_card__category")
    )
    for order in orders:
        delivered_at = _delivered_at(order)
        if delivered_at is None:
            continue
        due_at = review_sms_due_at(order, delivered_at)
        if now < due_at or now >= due_at + _SEND_WINDOW:
            continue
        if _problem_changed_after(order, due_at):
            continue
        destination = review_sms_destination(order)
        if destination is None:
            continue
        content = review_sms_content(order)
        sms = CrmOrderSms.objects.create(
            order=order,
            sent_by=None,
            destination=destination,
            content=content,
            response="",
            review_requested=True,
        )
        gateway_response = send_sms(destination, content)
        sms.response = gateway_response
        sms.save(update_fields=["response"])
