from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from accounts.models import UserProfile
from attendance.models import ScheduleDay
from crm.models import CrmOrder, MorningArrivalNotice
from crm.morning_arrival_alerts import notify_morning_arrival

_TB = ZoneInfo("Asia/Tbilisi")
_EVENING = datetime(2026, 12, 17, 20, 0, tzinfo=_TB)
_BEFORE = datetime(2026, 12, 17, 19, 59, tzinfo=_TB)
_TOMORROW = date(2026, 12, 18)


def _order(**kwargs) -> CrmOrder:
    fields = {
        "date": _TOMORROW,
        "time_start": time(11, 30),
        "contact": "Customer",
        "delivery_address": "Rustaveli 1",
        "fulfillment_type": CrmOrder.FULFILLMENT_DELIVERY,
        "weight": "2kg",
        "filling": "Vanilla",
        "cake_price": Decimal("120.00"),
        "status": CrmOrder.STATUS_NEW,
    }
    fields.update(kwargs)
    return CrmOrder.objects.create(**fields)


def _confectioner(username: str, nick: str, start: time | None, earliest: time | None, day_type: str) -> User:
    user = User.objects.create_user(username=username, password="password")
    UserProfile.objects.create(
        user=user,
        internal_name=username,
        telegram_username=nick,
        position="Кондитер",
        in_schedule=True,
        shift_start_time=start,
        earliest_arrival_time=earliest,
    )
    ScheduleDay.objects.create(user=user, date=_TOMORROW, day_type=day_type)
    return user


@override_settings(TELEGRAM_BOT_TOKEN="bot-token", TELEGRAM_CRM_CHAT_ID="crm-chat")
class MorningArrivalAlertTests(TestCase):
    def setUp(self):
        self.calls = []

        def fake(method, payload):
            self.calls.append((method, payload))
            return {"ok": True, "result": {"message_id": 70}}

        self.patcher = patch("crm.morning_arrival_alerts._telegram_json", side_effect=fake)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_one_order_before_noon_uses_shift_start(self):
        _confectioner("nastya", "nastya", time(9, 0), time(9, 0), ScheduleDay.WORK)
        _confectioner("sveta", "sveta", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(11, 30))
        notify_morning_arrival(_EVENING)
        self.assertEqual(
            self.calls[0][1]["text"],
            "@nastya прийти к 9:00 и не опаздывать утром\n@sveta прийти к 9:00 и не опаздывать утром",
        )
        self.assertEqual(self.calls[0][1]["chat_id"], "crm-chat")

    def test_order_before_eleven_uses_earliest_arrival(self):
        _confectioner("nastya", "nastya", time(9, 0), time(9, 0), ScheduleDay.WORK)
        _confectioner("sveta", "sveta", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(10, 30))
        notify_morning_arrival(_EVENING)
        self.assertEqual(
            self.calls[0][1]["text"],
            "@sveta прийти к 8:00 и не опаздывать утром\n@nastya прийти к 9:00 и не опаздывать утром",
        )

    def test_two_orders_before_noon_use_earliest_arrival(self):
        _confectioner("sveta", "sveta", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(11, 0))
        _order(time_start=time(11, 40))
        notify_morning_arrival(_EVENING)
        self.assertEqual(self.calls[0][1]["text"], "@sveta прийти к 8:00 и не опаздывать утром")

    def test_no_morning_orders_does_not_send(self):
        _confectioner("nastya", "nastya", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(14, 0))
        _order(time_start=time(0, 0))
        _order(time_start=time(9, 0), when_ready=True)
        _order(time_start=time(9, 0), deleted=True)
        notify_morning_arrival(_EVENING)
        self.assertEqual(self.calls, [])
        self.assertTrue(MorningArrivalNotice.objects.filter(work_date=_TOMORROW).exists())

    def test_vacation_and_sick_are_not_tagged(self):
        _confectioner("nastya", "nastya", time(9, 0), time(8, 0), ScheduleDay.VACATION)
        _confectioner("sveta", "sveta", time(9, 0), time(8, 0), ScheduleDay.SICK)
        _confectioner("off", "offday", time(9, 0), time(8, 0), ScheduleDay.OFF)
        _order(time_start=time(10, 0))
        notify_morning_arrival(_EVENING)
        self.assertEqual(self.calls, [])

    def test_non_confectioner_is_not_tagged(self):
        user = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(
            user=user,
            telegram_username="courier",
            position="Курьер",
            in_schedule=True,
            shift_start_time=time(9, 0),
            earliest_arrival_time=time(8, 0),
        )
        ScheduleDay.objects.create(user=user, date=_TOMORROW, day_type=ScheduleDay.WORK)
        _order(time_start=time(10, 0))
        notify_morning_arrival(_EVENING)
        self.assertEqual(self.calls, [])

    def test_second_run_after_twenty_is_silent(self):
        _confectioner("nastya", "nastya", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(11, 30))
        notify_morning_arrival(_EVENING)
        notify_morning_arrival(datetime(2026, 12, 17, 23, 10, tzinfo=_TB))
        self.assertEqual(len(self.calls), 1)

    def test_before_twenty_is_silent(self):
        _confectioner("nastya", "nastya", time(9, 0), time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(10, 0))
        notify_morning_arrival(_BEFORE)
        self.assertEqual(self.calls, [])
        self.assertFalse(MorningArrivalNotice.objects.filter(work_date=_TOMORROW).exists())

    def test_missing_time_and_missing_nick(self):
        _confectioner("nastya", "", time(9, 0), None, ScheduleDay.WORK)
        _confectioner("sveta", "sveta", None, time(8, 0), ScheduleDay.WORK)
        _order(time_start=time(11, 30))
        notify_morning_arrival(_EVENING)
        self.assertEqual(self.calls[0][1]["text"], "nastya прийти к 9:00 и не опаздывать утром")
