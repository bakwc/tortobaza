from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.models import UserProfile
from attendance.models import ScheduleDay
from crm.models import CrmOrder, MorningArrivalNotice
from crm.telegram import _telegram_json

_TB = ZoneInfo("Asia/Tbilisi")
_REMINDER_AT = time(20, 0)
_NOON = time(12, 0)
_EARLY = time(11, 0)
_MIDNIGHT = time(0, 0)

User = get_user_model()


def notify_morning_arrival(now: datetime) -> None:
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CRM_CHAT_ID
    if not token or not chat_id:
        return
    now_tb = now.astimezone(_TB)
    if now_tb.time() < _REMINDER_AT:
        return
    work_date = now_tb.date() + timedelta(days=1)
    with transaction.atomic():
        if MorningArrivalNotice.objects.filter(work_date=work_date).exists():
            return
        lines = _lines(work_date)
        MorningArrivalNotice.objects.create(work_date=work_date)
        if not lines:
            return
        _telegram_json(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": "\n".join(lines),
                "disable_web_page_preview": True,
            },
        )


def _lines(work_date: date) -> list[str]:
    early = _early_morning(work_date)
    if early is None:
        return []
    rows = []
    users = (
        User.objects.filter(
            is_active=True,
            profile__in_schedule=True,
            schedule_days__date=work_date,
            schedule_days__day_type=ScheduleDay.WORK,
        )
        .select_related("profile")
        .distinct()
    )
    for user in users:
        profile = user.profile
        if "кондитер" not in profile.position.casefold():
            continue
        arrival = profile.earliest_arrival_time if early else profile.shift_start_time
        if arrival is None:
            continue
        who = _who(profile, user.username)
        rows.append((arrival, who.casefold(), f"{who} прийти к {_clock(arrival)} и не опаздывать утром"))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows]


def _early_morning(work_date: date) -> bool | None:
    slots = CrmOrder.objects.filter(
        deleted=False,
        date=work_date,
        when_ready=False,
        time_start__isnull=False,
    ).exclude(time_start=_MIDNIGHT).values_list("time_start", flat=True)
    before_noon = [slot for slot in slots if slot < _NOON]
    if not before_noon:
        return None
    before_eleven = [slot for slot in before_noon if slot < _EARLY]
    return bool(before_eleven) or len(before_noon) >= 2


def _who(profile: UserProfile, username: str) -> str:
    nick = profile.telegram_username.strip().lstrip("@")
    if nick:
        return f"@{nick}"
    name = profile.internal_name.strip()
    if name:
        return name
    return username


def _clock(value: time) -> str:
    return f"{value.hour}:{value.minute:02d}"
