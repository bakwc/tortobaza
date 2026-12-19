from datetime import date, time
from decimal import Decimal

from django.contrib.auth.models import User

from accounts.models import UserProfile
from attendance.models import ScheduleDay
from crm.models import CrmOrder


def make_order(**kwargs) -> CrmOrder:
    fields = {
        "date": date(2026, 10, 24),
        "time_start": time(13, 0),
        "time_end": time(14, 0),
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


def make_courier(username: str, active: bool = True) -> User:
    user = User.objects.create_user(username=username, password="password")
    UserProfile.objects.create(user=user, is_active_courier=active)
    return user


def make_work_day(user: User, day: date) -> None:
    ScheduleDay.objects.create(user=user, date=day, day_type=ScheduleDay.WORK)
