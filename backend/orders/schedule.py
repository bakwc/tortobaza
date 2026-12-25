from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from django.utils.translation import gettext_lazy as _
from django.utils import timezone as django_timezone
from rest_framework import serializers

from cart.models import Cart
from catalog.models import Product


CUTOFF_HOUR = 15
SLOT_START_HOUR = 11
SCHEDULE_LAST_HOUR = 23
SLOT_LEAD_HOURS = 3
ALL_DAY_SLOT_LEAD_HOURS = 1
EXPRESS_LEAD = timedelta(minutes=90)
EXPRESS_ORDER_CUTOFF = time(20, 15)
EXPRESS_FIRST_SLOT_START = time(12, 30)
EXPRESS_LAST_SLOT_START = time(21, 30)
EXPRESS_SLOT_STEP = timedelta(minutes=30)
SCHEDULE_MAX_DAYS_AHEAD = 60
WEBSITE_ORDERS_CLOSED_FROM = date(2026, 12, 30)
WEBSITE_ORDERS_CLOSED_TO = date(2027, 1, 3)
HEAVY_CAKE_KG = Decimal("1.5")
HEAVY_LATE_CUTOFF = time(18, 0)
HEAVY_NEXT_DAY_START_HOUR = 14
TIMEZONE_LABEL = "Asia/Tbilisi"
_TB = ZoneInfo(TIMEZONE_LABEL)

TIER_ALL_DAY = Product.DELIVERY_SCHEDULE_ALL_DAY
TIER_EXPRESS = Product.DELIVERY_SCHEDULE_EXPRESS
TIER_SAME_DAY = Product.DELIVERY_SCHEDULE_SAME_DAY
TIER_NEXT_DAY = Product.DELIVERY_SCHEDULE_NEXT_DAY
TIER_PLUS_2 = Product.DELIVERY_SCHEDULE_PLUS_2
TIER_PLUS_3 = Product.DELIVERY_SCHEDULE_PLUS_3

_DELIVERY_RANK: dict[str, int] = {
    TIER_ALL_DAY: 0,
    TIER_EXPRESS: 1,
    TIER_SAME_DAY: 2,
    TIER_NEXT_DAY: 3,
    TIER_PLUS_2: 4,
    TIER_PLUS_3: 5,
}

ScheduleMode = Literal["slot"]


@dataclass(frozen=True)
class TimeSlotRepr:
    start_time: time
    end_time: time

    def as_api(self) -> dict[str, str]:
        def fmt(t: time) -> str:
            return f"{t.hour:02d}:{t.minute:02d}"

        return {"start_time": fmt(self.start_time), "end_time": fmt(self.end_time)}


def now_tb(now: datetime | None = None) -> datetime:
    if now is None:
        now = django_timezone.now()
    if now.tzinfo is None:
        now = django_timezone.make_aware(now, UTC)
    return now.astimezone(_TB)


def ceiling_to_hour(local_dt: datetime) -> datetime:
    base = local_dt.replace(minute=0, second=0, microsecond=0)
    if local_dt <= base:
        return base
    return base + timedelta(hours=1)


def cutoff_dt_on_date(local_date: date) -> datetime:
    return datetime.combine(local_date, time(CUTOFF_HOUR, 0), tzinfo=_TB)


def website_orders_closed_on(day: date) -> bool:
    return WEBSITE_ORDERS_CLOSED_FROM <= day <= WEBSITE_ORDERS_CLOSED_TO


_TIER_FROM_RANK: dict[int, str] = {v: k for k, v in _DELIVERY_RANK.items()}


def effective_tier_from_cart(cart: Cart) -> str:
    qs = cart.items.select_related("product__category").all()
    if not qs:
        raise serializers.ValidationError({"cart": _("Cart is empty.")})
    max_rank = 0
    for item in qs:
        tier = item.product.effective_delivery_schedule_tier
        r = _DELIVERY_RANK[tier]
        if r > max_rank:
            max_rank = r
    return _TIER_FROM_RANK[max_rank]


def _slot_lead_hours(tier: str) -> int:
    if tier == TIER_ALL_DAY:
        return ALL_DAY_SLOT_LEAD_HOURS
    return SLOT_LEAD_HOURS


def _min_booking_date(tier: str, today_tb: date, local_now: datetime) -> date:
    if tier == TIER_ALL_DAY:
        return today_tb
    if tier == TIER_EXPRESS:
        return today_tb
    if tier == TIER_SAME_DAY:
        if local_now < cutoff_dt_on_date(today_tb):
            return today_tb
        return today_tb + timedelta(days=1)
    if tier == TIER_NEXT_DAY:
        return today_tb + timedelta(days=1)
    if tier == TIER_PLUS_2:
        return today_tb + timedelta(days=2)
    if tier == TIER_PLUS_3:
        return today_tb + timedelta(days=3)
    raise serializers.ValidationError({"tier": _("Invalid schedule tier.")})


def _cart_requires_late_next_day(cart: Cart) -> bool:
    items = cart.items.select_related("product").prefetch_related("options__option").all()
    for item in items:
        weights = [
            link.option.weight_kg
            for link in item.options.all()
            if link.option.weight_kg is not None
        ]
        if not weights and item.product.weight_kg is not None:
            weights = [item.product.weight_kg]
        if not weights or max(weights) >= HEAVY_CAKE_KG:
            return True
    return False


def _ceiling_to_half_hour(local_dt: datetime) -> datetime:
    floored_minute = (local_dt.minute // 30) * 30
    floored = local_dt.replace(minute=floored_minute, second=0, microsecond=0)
    if local_dt <= floored:
        return floored
    return floored + timedelta(minutes=30)


def express_slots_for_date(
    day: date,
    local_now: datetime,
    late_heavy: bool,
) -> list[TimeSlotRepr]:
    today_d = local_now.date()
    if day < today_d:
        return []

    if day == today_d:
        if local_now.time() > EXPRESS_ORDER_CUTOFF:
            return []
        first = _ceiling_to_half_hour(local_now + EXPRESS_LEAD)
        if first.date() != today_d:
            return []
        earliest = datetime.combine(today_d, EXPRESS_FIRST_SLOT_START, tzinfo=_TB)
        latest = datetime.combine(today_d, EXPRESS_LAST_SLOT_START, tzinfo=_TB)
        if first < earliest:
            first = earliest
        if first > latest:
            first = latest
        first_start = first.time()
    else:
        first_start = EXPRESS_FIRST_SLOT_START
        if late_heavy and day == today_d + timedelta(days=1):
            first_start = time(HEAVY_NEXT_DAY_START_HOUR, 0)

    slots: list[TimeSlotRepr] = []
    cursor = datetime.combine(day, EXPRESS_FIRST_SLOT_START)
    last = datetime.combine(day, EXPRESS_LAST_SLOT_START)
    while cursor <= last:
        start = cursor.time()
        if start >= first_start:
            end = (cursor + EXPRESS_SLOT_STEP).time()
            slots.append(TimeSlotRepr(start_time=start, end_time=end))
        cursor += EXPRESS_SLOT_STEP
    return slots


def hourly_slots_for_date(
    day: date,
    local_now: datetime,
    tier: str,
    late_heavy: bool,
) -> list[TimeSlotRepr]:
    today_d = local_now.date()
    if day < today_d:
        return []

    slots: list[TimeSlotRepr] = []
    if day == today_d:
        threshold = local_now + timedelta(hours=_slot_lead_hours(tier))
        floor = ceiling_to_hour(threshold)
        if floor.date() != today_d:
            return []
        first_h = max(SLOT_START_HOUR, floor.hour)
    else:
        first_h = SLOT_START_HOUR
        if late_heavy and day == today_d + timedelta(days=1):
            first_h = max(first_h, HEAVY_NEXT_DAY_START_HOUR)

    for h in range(first_h, SCHEDULE_LAST_HOUR + 1):
        slots.append(TimeSlotRepr(start_time=time(h, 0), end_time=_hour_end(h)))

    return slots


def build_fulfillment_options(cart: Cart) -> dict:
    tier = effective_tier_from_cart(cart)
    local_now = now_tb()
    today_d = local_now.date()

    min_d = _min_booking_date(tier, today_d, local_now)
    late_heavy = local_now.time() > HEAVY_LATE_CUTOFF and _cart_requires_late_next_day(cart)

    if website_orders_closed_on(today_d):
        return {
            "timezone": TIMEZONE_LABEL,
            "dates": [],
        }

    date_entries: list[dict] = []
    for delta in range(0, SCHEDULE_MAX_DAYS_AHEAD + 1):
        target = min_d + timedelta(days=delta)
        if website_orders_closed_on(target):
            continue
        if tier == TIER_EXPRESS:
            slots_repr = express_slots_for_date(target, local_now, late_heavy)
        else:
            slots_repr = hourly_slots_for_date(target, local_now, tier, late_heavy)
        if not slots_repr:
            continue
        date_entries.append(
            {
                "date": target.isoformat(),
                "slots": [s.as_api() for s in slots_repr],
            }
        )

    return {
        "timezone": TIMEZONE_LABEL,
        "dates": date_entries,
    }


def resolve_schedule_selection(
    cart: Cart,
    mode: ScheduleMode,
    slot_date: date | None,
    slot_start_time: time | None,
    slot_end_time: time | None,
) -> tuple[datetime, datetime]:
    if mode != "slot":
        raise serializers.ValidationError({"schedule_mode": _("Invalid schedule mode.")})

    opts = build_fulfillment_options(cart)

    if slot_date is None or slot_start_time is None or slot_end_time is None:
        raise serializers.ValidationError(
            {"schedule": _("Date and time window are required for scheduled delivery.")}
        )

    for entry in opts["dates"]:
        if entry["date"] != slot_date.isoformat():
            continue
        for s in entry["slots"]:
            if (
                s["start_time"] == _fmt_time(slot_start_time)
                and s["end_time"] == _fmt_time(slot_end_time)
            ):
                dt_start_local = datetime.combine(slot_date, slot_start_time, tzinfo=_TB)
                dt_end_local = datetime.combine(slot_date, slot_end_time, tzinfo=_TB)
                if dt_end_local <= dt_start_local:
                    dt_end_local = dt_end_local + timedelta(days=1)
                return dt_start_local.astimezone(UTC), dt_end_local.astimezone(UTC)

    raise serializers.ValidationError({"schedule": _("Selected time slot is not available.")})


def _hour_end(h: int) -> time:
    if h == 23:
        return time(0, 0)
    return time(h + 1, 0)


def _fmt_time(t: time) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"
