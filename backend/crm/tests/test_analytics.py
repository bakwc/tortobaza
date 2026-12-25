from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from attendance.models import AttendanceEvent
from attendance.salary import daily_monthly_share
from crm.analytics import clients, cogs, employees, overview, pace, production, products, weight_kg, windows
from menu.models import (
    UNIT_GRAM,
    Ingredient,
    IngredientCategory,
    SemiProduct,
    SemiProductLine,
    TechCard,
    TechCardLine,
)
from menu.recipes import item_food_cost
from crm.models import AnalyticsOrderComposition, AnalyticsOrderCompositionItem, CrmOrder, CrmOrderEvent, CrmOrderItem
from orders.models import Order

_UTC = ZoneInfo("UTC")
_TB = ZoneInfo("Asia/Tbilisi")


def _order(**kwargs) -> CrmOrder:
    fields = {
        "date": date(2026, 10, 10),
        "contact": "Customer",
        "weight": "1 кг",
        "filling": "Vanilla",
        "cake_price": Decimal("10.00"),
    }
    fields.update(kwargs)
    return CrmOrder.objects.create(**fields)


class WeightTests(SimpleTestCase):
    def test_known_forms(self):
        self.assertEqual(weight_kg("600"), Decimal("0.6"))
        self.assertEqual(weight_kg("1,5 кг"), Decimal("1.5"))
        self.assertEqual(weight_kg("1000 грамм"), Decimal("1"))
        self.assertEqual(weight_kg("2 kg"), Decimal("2"))
        self.assertEqual(weight_kg("600 gramm"), Decimal("0.6"))
        self.assertEqual(weight_kg("1 кг, 600"), Decimal("1.6"))
        self.assertEqual(weight_kg("1 кг, 1 кг"), Decimal("2"))

    def test_unknown_text(self):
        self.assertIsNone(weight_kg(""))
        self.assertIsNone(weight_kg("—"))
        self.assertIsNone(weight_kg("Банкейки"))
        self.assertIsNone(weight_kg("4 шт"))


class WindowTests(SimpleTestCase):
    def test_partial_month_matches_previous_day(self):
        start, end, prev_start, prev_end = windows("2026-10", date(2026, 10, 25))
        self.assertEqual((start, end), (date(2026, 10, 1), date(2026, 10, 25)))
        self.assertEqual((prev_start, prev_end), (date(2026, 9, 1), date(2026, 9, 25)))

    def test_closed_month_uses_full_previous(self):
        start, end, prev_start, prev_end = windows("2026-09", date(2026, 10, 25))
        self.assertEqual((start, end), (date(2026, 9, 1), date(2026, 9, 30)))
        self.assertEqual((prev_start, prev_end), (date(2026, 8, 1), date(2026, 8, 31)))

    def test_march_partial_clips_february(self):
        _start, end, prev_start, prev_end = windows("2026-03", date(2026, 3, 30))
        self.assertEqual(end, date(2026, 3, 30))
        self.assertEqual((prev_start, prev_end), (date(2026, 2, 1), date(2026, 2, 28)))


def _website_order() -> Order:
    return Order.objects.create(
        fulfillment_type=Order.FULFILLMENT_PICKUP,
        payment_method=Order.PAYMENT_CASH,
        customer_name="Site",
        customer_phone="555000000",
        customer_email="site@example.com",
    )


class AnalyticsOverviewTests(TestCase):
    def test_months_from_first_order_channels_and_payments(self):
        _order(
            date=date(2026, 7, 1),
            cake_price=Decimal("99.00"),
            payment_type=CrmOrder.PAYMENT_CASH,
            deleted=True,
        )
        _order(
            date=date(2026, 8, 10),
            cake_price=Decimal("10.00"),
            delivery_price=Decimal("2.00"),
            weight="1 кг",
            payment_type=CrmOrder.PAYMENT_CASH,
        )
        _order(
            date=date(2026, 10, 5),
            cake_price=Decimal("20.00"),
            weight="",
            payment_type=CrmOrder.PAYMENT_FLOWWOW,
        )
        _order(
            date=date(2026, 10, 6),
            cake_price=Decimal("8.00"),
            weight="2 кг",
            payment_type=CrmOrder.PAYMENT_CASH,
            website_order=_website_order(),
        )
        _order(
            date=date(2026, 10, 7),
            cake_price=Decimal("30.00"),
            weight="500",
            payment_type=CrmOrder.PAYMENT_TBC,
        )
        _order(
            date=date(2026, 10, 8),
            cake_price=Decimal("4.00"),
            weight="",
            payment_type=CrmOrder.PAYMENT_TERMINAL,
            flowwow_order_id=9,
            website_order=_website_order(),
        )
        report = overview(date(2026, 10, 25))
        self.assertEqual(report["first_date"], "2026-08-10")
        self.assertEqual(report["today"], "2026-10-25")
        self.assertEqual(report["current_month"], "2026-10")
        self.assertEqual(report["totals"]["orders"], 5)
        self.assertEqual(report["totals"]["revenue"], "74.00")
        self.assertEqual(report["totals"]["average_check"], "14.80")
        self.assertEqual(report["totals"]["kilograms"], "3.5")
        self.assertEqual(report["totals"]["weight_unknown"], 2)
        self.assertEqual(report["totals"]["months"], 3)
        self.assertEqual([row["month"] for row in report["months"]], ["2026-08", "2026-09", "2026-10"])
        self.assertEqual([row["partial"] for row in report["months"]], [False, False, True])
        august = report["months"][0]
        self.assertEqual(august["orders"], 1)
        self.assertEqual(august["revenue"], "12.00")
        self.assertEqual(august["average_check"], "12.00")
        self.assertEqual(august["kilograms"], "1")
        self.assertEqual(august["price_per_kg"], "12.00")
        september = report["months"][1]
        self.assertEqual(september["orders"], 0)
        self.assertEqual(september["revenue"], "0.00")
        self.assertIsNone(september["average_check"])
        self.assertIsNone(september["price_per_kg"])
        october = report["months"][2]
        self.assertEqual(october["orders"], 4)
        self.assertEqual(october["revenue"], "62.00")
        self.assertEqual(october["average_check"], "15.50")
        self.assertEqual(october["kilograms"], "2.5")
        self.assertEqual(october["weight_unknown"], 2)
        self.assertEqual(october["price_per_kg"], "15.20")
        self.assertEqual(report["channels"][0]["direct"], {"orders": 1, "revenue": "12.00"})
        self.assertEqual(report["channels"][0]["flowwow"], {"orders": 0, "revenue": "0.00"})
        self.assertEqual(report["channels"][1]["website"]["orders"], 0)
        self.assertEqual(
            report["channels"][2]["flowwow"],
            {"orders": 2, "revenue": "24.00"},
        )
        self.assertEqual(report["channels"][2]["website"], {"orders": 1, "revenue": "8.00"})
        self.assertEqual(report["channels"][2]["direct"], {"orders": 1, "revenue": "30.00"})
        self.assertEqual(report["channels"][2]["wolt"], {"orders": 0, "revenue": "0.00"})
        self.assertEqual(
            [(row["type"], row["orders"], row["revenue"]) for row in report["payments"]],
            [
                (CrmOrder.PAYMENT_TBC, 1, "30.00"),
                (CrmOrder.PAYMENT_CASH, 2, "20.00"),
                (CrmOrder.PAYMENT_FLOWWOW, 1, "20.00"),
                (CrmOrder.PAYMENT_TERMINAL, 1, "4.00"),
            ],
        )

    def test_wolt_is_a_separate_channel(self):
        _order(
            date=date(2026, 10, 5),
            cake_price=Decimal("20.00"),
            payment_type=CrmOrder.PAYMENT_WOLT,
            wolt_order_id=331,
        )
        _order(
            date=date(2026, 10, 6),
            cake_price=Decimal("15.00"),
            payment_type=CrmOrder.PAYMENT_WOLT,
        )
        _order(
            date=date(2026, 10, 7),
            cake_price=Decimal("10.00"),
            wolt_order_id=332,
        )
        _order(
            date=date(2026, 10, 8),
            cake_price=Decimal("30.00"),
            payment_type=CrmOrder.PAYMENT_TBC,
        )
        report = overview(date(2026, 10, 25))
        self.assertEqual(report["channels"][0]["wolt"], {"orders": 3, "revenue": "45.00"})
        self.assertEqual(report["channels"][0]["direct"], {"orders": 1, "revenue": "30.00"})
        self.assertEqual(report["channels"][0]["flowwow"], {"orders": 0, "revenue": "0.00"})
        self.assertEqual(report["channels"][0]["website"], {"orders": 0, "revenue": "0.00"})

    def test_kilograms_from_items_when_weight_text_is_missing(self):
        from_items = _order(date=date(2026, 10, 5), cake_price=Decimal("36.00"), weight="")
        CrmOrderItem.objects.create(order=from_items, quantity=2, weight_kg=Decimal("1.500"))
        CrmOrderItem.objects.create(order=from_items, quantity=1, weight_kg=Decimal("0.600"))
        text = _order(date=date(2026, 10, 6), cake_price=Decimal("10.00"), weight="1 кг")
        CrmOrderItem.objects.create(order=text, quantity=1, weight_kg=Decimal("2.000"))
        unknown = _order(date=date(2026, 10, 7), cake_price=Decimal("4.00"), weight="")
        CrmOrderItem.objects.create(order=unknown, quantity=1, weight_kg=None)
        report = overview(date(2026, 10, 25))
        self.assertEqual(report["totals"]["kilograms"], "4.6")
        self.assertEqual(report["totals"]["weight_unknown"], 1)
        october = report["months"][0]
        self.assertEqual(october["kilograms"], "4.6")
        self.assertEqual(october["weight_unknown"], 1)
        self.assertEqual(october["price_per_kg"], "10.00")

    def test_zero_cake_price_is_excluded(self):
        _order(date=date(2026, 10, 5), cake_price=Decimal("10.00"))
        _order(date=date(2026, 10, 6), cake_price=Decimal("0.00"), delivery_price=Decimal("5.00"))
        report = overview(date(2026, 10, 25))
        self.assertEqual(report["totals"]["orders"], 1)
        self.assertEqual(report["totals"]["revenue"], "10.00")


class AnalyticsLoadTests(TestCase):
    def test_slot_boundaries(self):
        _order(date=date(2026, 10, 1), time_start=time(13, 0))
        _order(date=date(2026, 10, 1), time_start=time(14, 0))
        _order(date=date(2026, 10, 1), time_start=time(0, 0))
        _order(date=date(2026, 10, 2), time_start=time(18, 0), time_end=time(19, 0))
        _order(date=date(2026, 10, 2), time_start=None)
        report = production("2026-10", date(2026, 10, 25))
        slots = report["slots"]
        self.assertEqual(slots["morning"], 2)
        self.assertEqual(slots["day"], 1)
        self.assertEqual(slots["evening"], 1)
        self.assertEqual(slots["exact"], 3)
        self.assertEqual(slots["interval"], 1)
        self.assertEqual(slots["missing"], 1)
        self.assertEqual(slots["hours"][0]["orders"], 1)
        self.assertEqual(slots["hours"][13]["orders"], 1)
        self.assertEqual(slots["hours"][18]["orders"], 1)

    def test_lead_uses_tbilisi_date(self):
        same_day = _order(date=date(2026, 9, 4), contact="555111111")
        next_day = _order(date=date(2026, 9, 6), contact="555222222")
        CrmOrder.objects.filter(pk=same_day.pk).update(
            created_at=datetime(2026, 9, 4, 10, 0, tzinfo=_UTC)
        )
        CrmOrder.objects.filter(pk=next_day.pk).update(
            created_at=datetime(2026, 9, 4, 20, 1, tzinfo=_UTC)
        )
        report = production("2026-09", date(2026, 10, 25))
        self.assertEqual(report["lead"]["same_day"], 1)
        self.assertEqual(report["lead"]["next_day"], 1)
        self.assertEqual(report["lead"]["median"], "0.5")
        self.assertEqual(report["horizon"]["tomorrow"]["date"], "2026-10-26")
        self.assertEqual(report["horizon"]["day_after"]["date"], "2026-10-27")

    def test_zero_cake_price_stays_in_load(self):
        _order(date=date(2026, 10, 5), cake_price=Decimal("0.00"), weight="1 кг")
        report = production("2026-10", date(2026, 10, 25))
        day = next(row for row in report["days"] if row["date"] == "2026-10-05")
        self.assertEqual(day["orders"], 1)
        self.assertEqual(day["kilograms"], "1")


class AnalyticsClientTests(TestCase):
    def test_phones_names_and_lapsed(self):
        _order(date=date(2026, 6, 1), contact="Екатерина Иванова 555111111", cake_price=Decimal("100.00"), delivery_price=Decimal("5.00"))
        _order(date=date(2026, 7, 1), contact="Екатерина Иванова 555222222", cake_price=Decimal("50.00"))
        _order(date=date(2026, 8, 1), contact="Анна", nickname="555333333", cake_price=Decimal("10.00"))
        _order(date=date(2026, 8, 2), contact="+995555333333", cake_price=Decimal("10.00"))
        _order(date=date(2026, 5, 1), contact="сайт 555444444", cake_price=Decimal("7.00"))
        _order(date=date(2026, 5, 2), contact="сайт 555555555", cake_price=Decimal("8.00"))
        _order(date=date(2026, 5, 3), contact="флао", cake_price=Decimal("9.00"))
        _order(date=date(2026, 5, 4), contact="Мария Петровна Длинная", cake_price=Decimal("9.00"))
        _order(date=date(2026, 1, 1), contact="555666666", cake_price=Decimal("200.00"))
        _order(date=date(2026, 2, 1), contact="555777777", cake_price=Decimal("80.00"))
        _order(date=date(2026, 10, 1), contact="555888888", cake_price=Decimal("30.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 2)
        self.assertEqual(report["clients"], 7)
        self.assertEqual(report["repeat_clients"], 2)
        self.assertEqual(report["frequency"]["once"]["clients"], 5)
        self.assertEqual(report["frequency"]["twice"]["clients"], 2)
        self.assertEqual(report["frequency"]["more"]["clients"], 0)
        named = [row for row in report["top_orders"] if set(row["phones"]) == {"555111111", "555222222"}]
        self.assertEqual(len(named), 1)
        self.assertEqual(named[0]["orders"], 2)
        self.assertEqual(named[0]["revenue"], "155.00")
        phoned = [row for row in report["top_orders"] if row["phones"] == ["555333333"]]
        self.assertEqual(phoned[0]["orders"], 2)
        self.assertTrue(all(row["orders"] >= 2 for row in report["top_orders"]))
        self.assertTrue(all(row["orders"] >= 2 for row in report["top_revenue"]))
        june = next(row for row in report["months"] if row["month"] == "2026-06")
        july = next(row for row in report["months"] if row["month"] == "2026-07")
        self.assertEqual(june["new_orders"], 1)
        self.assertEqual(july["return_orders"], 1)
        self.assertEqual(july["return_revenue"], "50.00")

    def test_phone_label_does_not_merge_different_phones(self):
        _order(date=date(2026, 9, 6), contact="Номер телефона: +995 593 514 288", cake_price=Decimal("10.00"))
        _order(date=date(2026, 11, 5), contact="Номер телефона 557213780", cake_price=Decimal("20.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 0)
        self.assertEqual(report["clients"], 2)
        self.assertEqual(report["repeat_clients"], 0)

    def test_same_nickname_without_phone_is_one_client(self):
        _order(date=date(2026, 6, 1), contact="-", nickname="oxxrana", cake_price=Decimal("10.00"))
        _order(date=date(2026, 7, 1), contact="-", nickname="Oxxrana", cake_price=Decimal("20.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 0)
        self.assertEqual(report["clients"], 1)
        self.assertEqual(report["repeat_clients"], 1)
        row = report["top_orders"][0]
        self.assertEqual(row["orders"], 2)
        self.assertEqual(row["phones"], [])
        self.assertEqual(row["revenue"], "30.00")

    def test_nickname_joins_single_phone(self):
        _order(date=date(2026, 6, 1), contact="555111111", nickname="jastdexter", cake_price=Decimal("10.00"))
        _order(date=date(2026, 7, 1), contact="-", nickname="jastdexter", cake_price=Decimal("15.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 0)
        self.assertEqual(report["clients"], 1)
        row = report["top_orders"][0]
        self.assertEqual(row["orders"], 2)
        self.assertEqual(row["phones"], ["555111111"])
        self.assertEqual(row["revenue"], "25.00")

    def test_generic_and_short_nickname_stay_unknown(self):
        _order(date=date(2026, 6, 1), contact="-", nickname="Флао", cake_price=Decimal("10.00"))
        _order(date=date(2026, 6, 2), contact="-", nickname="Флао", cake_price=Decimal("10.00"))
        _order(date=date(2026, 6, 3), contact="-", nickname="Аля", cake_price=Decimal("10.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 3)
        self.assertEqual(report["clients"], 0)

    def test_shared_nickname_does_not_merge_different_phones(self):
        _order(date=date(2026, 6, 1), contact="555111111", nickname="sofia", cake_price=Decimal("10.00"))
        _order(date=date(2026, 6, 2), contact="555222222", nickname="sofia", cake_price=Decimal("10.00"))
        _order(date=date(2026, 6, 3), contact="-", nickname="sofia", cake_price=Decimal("12.00"))
        _order(date=date(2026, 6, 4), contact="-", nickname="Sofia", cake_price=Decimal("13.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["unknown_orders"], 0)
        self.assertEqual(report["clients"], 3)
        self.assertEqual(len(report["top_orders"]), 1)
        row = report["top_orders"][0]
        self.assertEqual(row["phones"], [])
        self.assertEqual(row["orders"], 2)
        self.assertEqual(row["revenue"], "25.00")

    def test_retention_counts_each_client_once_inside_the_window(self):
        first = date(2026, 1, 1)
        _order(date=first, contact="555111111", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=20), contact="555111111", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=80), contact="555111111", cake_price=Decimal("10.00"))
        _order(date=date(2026, 1, 15), contact="555222222", cake_price=Decimal("10.00"))
        february = date(2026, 2, 1)
        _order(date=february, contact="555333333", cake_price=Decimal("10.00"))
        _order(date=february + timedelta(days=10), contact="555333333", cake_price=Decimal("10.00"))
        _order(date=february + timedelta(days=40), contact="555333333", cake_price=Decimal("10.00"))
        _order(date=february + timedelta(days=70), contact="555333333", cake_price=Decimal("10.00"))
        report = clients(date(2026, 5, 2))
        january = next(row for row in report["cohorts"] if row["month"] == "2026-01")
        february_row = next(row for row in report["cohorts"] if row["month"] == "2026-02")
        self.assertEqual(january["clients"], 2)
        self.assertEqual(
            [(cell["offset"], cell["observed"], cell["count"], cell["share"]) for cell in january["cells"]],
            [
                (30, True, 1, "0.5"),
                (60, True, 1, "0.5"),
                (90, True, 1, "0.5"),
                (180, False, None, None),
                (365, False, None, None),
            ],
        )
        self.assertEqual(february_row["clients"], 1)
        self.assertEqual(
            [(cell["offset"], cell["observed"], cell["count"], cell["share"]) for cell in february_row["cells"]],
            [
                (30, True, 1, "1"),
                (60, True, 1, "1"),
                (90, True, 1, "1"),
                (180, False, None, None),
                (365, False, None, None),
            ],
        )

    def test_repeat_spans_are_distributed(self):
        first = date(2026, 1, 1)
        _order(date=first, contact="555111111", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=1), contact="555111111", cake_price=Decimal("10.00"))
        _order(date=first, contact="555222222", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=10), contact="555222222", cake_price=Decimal("10.00"))
        _order(date=first, contact="555333333", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=20), contact="555333333", cake_price=Decimal("10.00"))
        _order(date=first + timedelta(days=400), contact="555333333", cake_price=Decimal("10.00"))
        _order(date=first, contact="555444444", cake_price=Decimal("10.00"))
        _order(date=date(2025, 6, 1), contact="555555555", cake_price=Decimal("10.00"))
        _order(date=date(2026, 10, 28), contact="555555555", cake_price=Decimal("10.00"))
        report = clients(date(2027, 3, 1))
        self.assertEqual(report["repeat_clients"], 4)
        self.assertEqual(report["clients"], 5)
        self.assertEqual(report["gaps"]["median"], "15")
        self.assertEqual(
            [
                (row["days"], row["count"], row["share"], row["cumulative"])
                for row in report["gaps"]["bins"]
            ],
            [
                (7, 1, "0.25", "0.25"),
                (14, 1, "0.25", "0.5"),
                (30, 1, "0.25", "0.75"),
                (60, 0, "0", "0.75"),
                (90, 0, "0", "0.75"),
                (180, 0, "0", "0.75"),
                (365, 0, "0", "0.75"),
                (None, 1, "0.25", "1"),
            ],
        )
        self.assertEqual(
            [
                (row["from"], row["days"], row["count"], row["share"], row["cumulative"])
                for row in report["tenure"]["bins"]
            ],
            [
                (0, 7, 1, "0.25", "1"),
                (7, 14, 1, "0.25", "0.75"),
                (14, 30, 0, "0", "0.5"),
                (30, 60, 0, "0", "0.5"),
                (60, 90, 0, "0", "0.5"),
                (90, 180, 0, "0", "0.5"),
                (180, 365, 0, "0", "0.5"),
                (365, None, 2, "0.5", "0.5"),
            ],
        )

    def test_same_day_orders_are_not_repeats(self):
        day = date(2026, 6, 1)
        _order(date=day, contact="555111111", cake_price=Decimal("10.00"))
        _order(date=day, contact="555111111", cake_price=Decimal("15.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["clients"], 1)
        self.assertEqual(report["repeat_clients"], 0)
        self.assertEqual(report["repeat_revenue"], "0.00")
        june = next(row for row in report["months"] if row["month"] == "2026-06")
        self.assertEqual(june["new_orders"], 2)
        self.assertEqual(june["new_revenue"], "25.00")
        self.assertEqual(june["return_orders"], 0)
        self.assertEqual(june["return_revenue"], "0.00")
        self.assertEqual(report["frequency"]["once"]["clients"], 1)
        self.assertEqual(report["frequency"]["once"]["revenue"], "25.00")
        self.assertEqual(report["frequency"]["twice"]["clients"], 0)
        self.assertEqual(report["frequency"]["more"]["clients"], 0)
        self.assertIsNone(report["gaps"]["median"])
        self.assertEqual(report["gaps"]["bins"], [])
        self.assertEqual(report["tenure"]["bins"], [])
        self.assertEqual(report["top_orders"], [])
        self.assertEqual(report["top_revenue"], [])
        cohort = report["cohorts"][0]
        self.assertEqual(cohort["clients"], 1)
        cell = next(cell for cell in cohort["cells"] if cell["offset"] == 30)
        self.assertTrue(cell["observed"])
        self.assertEqual(cell["count"], 0)

    def test_later_day_stays_a_repeat_after_same_day_orders(self):
        day = date(2026, 6, 1)
        later = day + timedelta(days=10)
        _order(date=day, contact="555111111", cake_price=Decimal("10.00"))
        _order(date=day, contact="555111111", cake_price=Decimal("15.00"))
        _order(date=later, contact="555111111", cake_price=Decimal("20.00"))
        _order(date=later, contact="555111111", cake_price=Decimal("5.00"))
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["repeat_clients"], 1)
        self.assertEqual(report["repeat_revenue"], "50.00")
        june = next(row for row in report["months"] if row["month"] == "2026-06")
        self.assertEqual(june["new_orders"], 2)
        self.assertEqual(june["new_revenue"], "25.00")
        self.assertEqual(june["return_orders"], 2)
        self.assertEqual(june["return_revenue"], "25.00")
        self.assertEqual(report["frequency"]["more"]["clients"], 1)
        self.assertEqual(report["frequency"]["more"]["revenue"], "50.00")
        self.assertEqual(report["gaps"]["median"], "10")
        self.assertEqual(
            [
                (row["days"], row["count"], row["share"], row["cumulative"])
                for row in report["gaps"]["bins"]
            ],
            [(7, 0, "0", "0"), (14, 1, "1", "1")],
        )
        self.assertEqual(report["top_orders"][0]["orders"], 4)
        self.assertEqual(report["top_revenue"][0]["revenue"], "50.00")
        cohort = report["cohorts"][0]
        cell = next(cell for cell in cohort["cells"] if cell["offset"] == 30)
        self.assertEqual(cell["count"], 1)

    def test_zero_cake_price_is_excluded(self):
        _order(date=date(2026, 6, 1), contact="555111111", cake_price=Decimal("10.00"))
        _order(date=date(2026, 7, 1), contact="555111111", cake_price=Decimal("0.00"))
        _order(
            date=date(2026, 8, 1),
            contact="555222222",
            cake_price=Decimal("0.00"),
            delivery_price=Decimal("4.00"),
        )
        report = clients(date(2026, 11, 25))
        self.assertEqual(report["orders"], 1)
        self.assertEqual(report["clients"], 1)
        self.assertEqual(report["repeat_clients"], 0)
        self.assertEqual(report["known_revenue"], "10.00")


class AnalyticsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.worker = User.objects.create_user(username="worker", password="password")
        self.staff = User.objects.create_user(username="staff", password="password", is_staff=True)
        self.finance = User.objects.create_user(username="finance", password="password")
        grant(self.finance, "view_analytics")

    def test_unauthenticated_access_denied(self):
        response = self.client.get("/api/crm/analytics/overview/")
        self.assertEqual(response.status_code, 403)

    def test_worker_access_denied(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get("/api/crm/analytics/load/")
        self.assertEqual(response.status_code, 403)

    def test_staff_access_denied(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.get("/api/crm/analytics/overview/")
        self.assertEqual(response.status_code, 403)

    def test_finance_admin_can_read(self):
        self.client.force_authenticate(user=self.finance)
        response = self.client.get("/api/crm/analytics/clients/")
        self.assertEqual(response.status_code, 200)

    def test_pace_requires_analytics_permission(self):
        response = self.client.get("/api/crm/analytics/pace/")
        self.assertEqual(response.status_code, 403)
        self.client.force_authenticate(user=self.worker)
        response = self.client.get("/api/crm/analytics/pace/", {"month": "2026-01"})
        self.assertEqual(response.status_code, 403)
        self.client.force_authenticate(user=self.finance)
        response = self.client.get("/api/crm/analytics/pace/", {"month": "2026-01"})
        self.assertEqual(response.status_code, 200)


class AnalyticsPaceTests(TestCase):
    def test_current_month_stops_at_today_and_crosses_the_year(self):
        client = "555111111"
        _order(date=date(2025, 11, 1), contact=client, cake_price=Decimal("5.00"))
        _order(date=date(2025, 12, 15), contact=client, cake_price=Decimal("7.00"))
        _order(
            date=date(2025, 12, 31),
            contact="555222222",
            cake_price=Decimal("3.00"),
            website_order=_website_order(),
        )
        _order(
            date=date(2026, 1, 1),
            contact=client,
            cake_price=Decimal("10.00"),
            payment_type=CrmOrder.PAYMENT_FLOWWOW,
        )
        _order(
            date=date(2026, 1, 2),
            contact="555222222",
            cake_price=Decimal("4.00"),
            delivery_price=Decimal("1.00"),
        )
        _order(date=date(2026, 1, 3), contact="-", nickname="Флао", cake_price=Decimal("8.00"))
        _order(date=date(2026, 1, 2), cake_price=Decimal("50.00"), deleted=True)
        _order(
            date=date(2026, 1, 2),
            contact="маркетинг",
            cake_price=Decimal("0.00"),
            delivery_price=Decimal("5.00"),
        )
        _order(date=date(2026, 1, 4), contact=client, cake_price=Decimal("100.00"))
        report = pace("2026-01", date(2026, 1, 3))
        self.assertEqual(report["month"], "2026-01")
        self.assertEqual(report["today"], "2026-01-03")
        self.assertEqual([row["month"] for row in report["months"]], ["2026-01", "2025-12", "2025-11"])
        self.assertEqual([row["partial"] for row in report["months"]], [True, False, False])
        january, december, november = report["months"]
        self.assertEqual([row["day"] for row in january["days"]], [1, 2, 3])
        self.assertEqual(len(december["days"]), 31)
        self.assertEqual(len(november["days"]), 30)
        self.assertEqual(january["days"][0]["revenue"], "10.00")
        self.assertEqual(january["days"][0]["orders"], 1)
        self.assertEqual(january["days"][0]["repeat_orders"], 1)
        self.assertEqual(january["days"][0]["flowwow"], "10.00")
        self.assertEqual(january["days"][0]["website"], "0.00")
        self.assertEqual(january["days"][0]["direct"], "0.00")
        self.assertEqual(january["days"][0]["wolt"], "0.00")
        self.assertEqual(january["days"][1]["revenue"], "15.00")
        self.assertEqual(january["days"][1]["orders"], 2)
        self.assertEqual(january["days"][1]["repeat_orders"], 2)
        self.assertEqual(january["days"][1]["flowwow"], "10.00")
        self.assertEqual(january["days"][1]["website"], "0.00")
        self.assertEqual(january["days"][1]["direct"], "5.00")
        self.assertEqual(january["days"][2]["revenue"], "23.00")
        self.assertEqual(january["days"][2]["orders"], 3)
        self.assertEqual(january["days"][2]["repeat_orders"], 2)
        self.assertEqual(january["days"][2]["direct"], "13.00")
        self.assertEqual(january["days"][2]["wolt"], "0.00")
        self.assertEqual(december["days"][14]["revenue"], "7.00")
        self.assertEqual(december["days"][14]["orders"], 1)
        self.assertEqual(december["days"][14]["repeat_orders"], 1)
        self.assertEqual(december["days"][30]["revenue"], "10.00")
        self.assertEqual(december["days"][30]["orders"], 2)
        self.assertEqual(december["days"][30]["repeat_orders"], 1)
        self.assertEqual(december["days"][30]["website"], "3.00")
        self.assertEqual(december["days"][30]["direct"], "7.00")
        self.assertEqual(november["days"][0]["revenue"], "5.00")
        self.assertEqual(november["days"][0]["orders"], 1)
        self.assertEqual(november["days"][0]["repeat_orders"], 0)
        self.assertEqual(november["days"][29]["revenue"], "5.00")
        self.assertEqual(november["days"][29]["orders"], 1)

    def test_wolt_revenue_is_tracked_separately(self):
        _order(
            date=date(2026, 1, 1),
            cake_price=Decimal("10.00"),
            payment_type=CrmOrder.PAYMENT_WOLT,
            wolt_order_id=331,
        )
        _order(date=date(2026, 1, 2), cake_price=Decimal("5.00"), payment_type=CrmOrder.PAYMENT_CASH)
        report = pace("2026-01", date(2026, 1, 2))
        january = report["months"][0]
        self.assertEqual(january["days"][0]["wolt"], "10.00")
        self.assertEqual(january["days"][0]["direct"], "0.00")
        self.assertEqual(january["days"][1]["wolt"], "10.00")
        self.assertEqual(january["days"][1]["direct"], "5.00")

    def test_same_day_order_is_not_a_repeat_order(self):
        client = "555111111"
        _order(date=date(2026, 1, 1), contact=client, cake_price=Decimal("10.00"))
        _order(date=date(2026, 1, 1), contact=client, cake_price=Decimal("8.00"))
        _order(date=date(2026, 1, 3), contact=client, cake_price=Decimal("4.00"))
        report = pace("2026-01", date(2026, 1, 3))
        january = report["months"][0]
        self.assertEqual(january["days"][0]["orders"], 2)
        self.assertEqual(january["days"][0]["repeat_orders"], 0)
        self.assertEqual(january["days"][2]["orders"], 3)
        self.assertEqual(january["days"][2]["repeat_orders"], 1)

    def test_created_orders_count_month_orders_booked_by_day(self):
        fifth = _order(date=date(2026, 1, 5), cake_price=Decimal("10.00"))
        eighth = _order(date=date(2026, 1, 8), cake_price=Decimal("10.00"))
        carried = _order(date=date(2026, 1, 4), cake_price=Decimal("10.00"))
        boundary = _order(date=date(2026, 1, 9), cake_price=Decimal("10.00"))
        removed = _order(date=date(2026, 1, 6), cake_price=Decimal("10.00"), deleted=True)
        february = _order(date=date(2026, 2, 2), cake_price=Decimal("10.00"))
        december_order = _order(date=date(2025, 12, 20), cake_price=Decimal("10.00"))
        CrmOrder.objects.filter(pk=february.pk).update(
            created_at=timezone.make_aware(datetime(2026, 1, 3, 12, 0), _TB)
        )
        CrmOrder.objects.filter(pk=december_order.pk).update(
            created_at=timezone.make_aware(datetime(2025, 12, 10, 12, 0), _TB)
        )
        CrmOrder.objects.filter(pk=fifth.pk).update(
            created_at=timezone.make_aware(datetime(2026, 1, 3, 15, 0), _TB)
        )
        CrmOrder.objects.filter(pk=eighth.pk).update(
            created_at=timezone.make_aware(datetime(2026, 1, 3, 18, 0), _TB)
        )
        CrmOrder.objects.filter(pk=carried.pk).update(
            created_at=timezone.make_aware(datetime(2025, 12, 28, 12, 0), _TB)
        )
        CrmOrder.objects.filter(pk=boundary.pk).update(
            created_at=datetime(2026, 1, 1, 22, 0, tzinfo=_UTC)
        )
        CrmOrder.objects.filter(pk=removed.pk).update(
            created_at=timezone.make_aware(datetime(2026, 1, 3, 10, 0), _TB)
        )
        report = pace("2026-01", date(2026, 1, 3))
        january, december, _november = report["months"]
        self.assertEqual([day["created_orders"] for day in january["days"]], [1, 2, 4])
        self.assertEqual(december["days"][8]["created_orders"], 0)
        self.assertEqual(december["days"][9]["created_orders"], 1)
        self.assertEqual(december["days"][30]["created_orders"], 1)

    def test_zero_cake_price_is_excluded(self):
        paid = _order(date=date(2026, 1, 2), cake_price=Decimal("10.00"))
        free = _order(date=date(2026, 1, 2), cake_price=Decimal("0.00"), delivery_price=Decimal("3.00"))
        created = timezone.make_aware(datetime(2026, 1, 2, 12, 0), _TB)
        CrmOrder.objects.filter(pk__in=[paid.pk, free.pk]).update(created_at=created)
        report = pace("2026-01", date(2026, 1, 3))
        january = report["months"][0]
        self.assertEqual(january["days"][1]["orders"], 1)
        self.assertEqual(january["days"][1]["revenue"], "10.00")
        self.assertEqual(january["days"][2]["created_orders"], 1)


class AnalyticsProductsTests(TestCase):
    def test_zero_cake_price_is_excluded(self):
        paid = _order(date=date(2026, 10, 5), cake_price=Decimal("10.00"))
        CrmOrderItem.objects.create(order=paid, quantity=1, price=Decimal("10.00"))
        free = _order(date=date(2026, 10, 6), cake_price=Decimal("0.00"))
        CrmOrderItem.objects.create(order=free, quantity=3, price=Decimal("0.00"))
        report = products("2026-10", date(2026, 10, 25))
        self.assertEqual(report["coverage"], {"orders": 1, "with_items": 1})


class AnalyticsEmployeesTests(TestCase):
    def test_month_attributes_orders_and_attendance(self):
        placer = User.objects.create_user(username="anna", password="password")
        baker = User.objects.create_user(username="boris", password="password")
        courier = User.objects.create_user(username="vera", password="password")
        UserProfile.objects.create(user=baker, hourly_rate=Decimal("10.00"))
        day = date(2026, 10, 10)
        arrival = timezone.make_aware(datetime(2026, 10, 10, 9, 0), _TB)
        departure = timezone.make_aware(datetime(2026, 10, 10, 17, 0), _TB)
        AttendanceEvent.objects.create(user=baker, event_type=AttendanceEvent.ARRIVAL, timestamp=arrival)
        AttendanceEvent.objects.create(user=baker, event_type=AttendanceEvent.DEPARTURE, timestamp=departure)
        _order(
            date=day,
            created_by=placer,
            taken_by=baker,
            delivered_by=courier,
            weight="1,5 кг",
        )
        _order(
            date=date(2026, 9, 10),
            created_by=placer,
            taken_by=baker,
            delivered_by=courier,
            weight="2 кг",
        )
        _order(
            date=day,
            created_by=placer,
            taken_by=baker,
            delivered_by=courier,
            weight="3 кг",
            deleted=True,
        )
        report = employees("2026-10", date(2026, 10, 10))
        self.assertEqual(
            [
                (
                    row["name"],
                    row["made"],
                    row["made_kilograms"],
                    row["hours"],
                    row["money"],
                    row["shifts"],
                    row["arrival"],
                    row["departure"],
                )
                for row in report["employees"]
            ],
            [("boris", 1, "1.5", "8.00", "80.00", 1, "09:00", "17:00")],
        )
        self.assertEqual(report["totals"]["hours"], "8.00")
        self.assertEqual(report["totals"]["money"], "80.00")
        self.assertEqual(report["totals"]["hourly_money"], "80.00")
        self.assertEqual(report["totals"]["monthly_money"], "0.00")
        self.assertEqual(report["totals"]["kilograms"], "1.5")
        self.assertEqual(report["totals"]["revenue"], "10.00")
        self.assertEqual(report["totals"]["salary_share"], "8")
        self.assertEqual(report["totals"]["money_per_kg"], "53.33")
        self.assertEqual(report["totals"]["kg_per_hour"], "0.188")
        self.assertEqual(report["totals"]["shifts"], 1)
        self.assertEqual(report["previous"]["revenue"], "10.00")
        self.assertEqual(report["previous"]["kilograms"], "2")
        self.assertEqual(report["previous"]["money"], "0.00")
        self.assertEqual(
            [(row["month"], row["partial"], row["kilograms"], row["bakers"][0]["kilograms"]) for row in report["months"]],
            [("2026-09", False, "2", "2"), ("2026-10", True, "1.5", "1.5")],
        )
        saturday = next(row for row in report["weekdays"] if row["weekday"] == 5)
        self.assertEqual(saturday["hours"], "4.00")
        self.assertEqual(saturday["kilograms"], "0.75")
        worked = next(row for row in report["days"] if row["date"] == "2026-10-10")
        self.assertEqual(worked["kg_per_hour"], "0.188")
        self.assertEqual(worked["bakers"], [{"id": baker.id, "name": "boris", "kilograms": "1.5"}])

    def test_monthly_rate_stops_at_today(self):
        worker = User.objects.create_user(username="anna", password="password")
        UserProfile.objects.create(user=worker, monthly_rate=Decimal("310.00"))
        _order(date=date(2026, 10, 10), weight="—")
        report = employees("2026-10", date(2026, 10, 10))
        expected = sum(
            (daily_monthly_share(Decimal("310.00"), date(2026, 10, day)) for day in range(1, 11)),
            Decimal("0.00"),
        )
        self.assertEqual(report["totals"]["monthly_money"], format(expected, "f"))
        self.assertEqual(report["totals"]["monthly_money"], "100.00")
        self.assertEqual(report["employees"][0]["monthly"], True)
        self.assertEqual(report["employees"][0]["hours"], "0.00")
        self.assertIsNone(report["totals"]["money_per_kg"])

    def test_unclosed_shift_and_missing_baker(self):
        worker = User.objects.create_user(username="boris", password="password")
        UserProfile.objects.create(user=worker, hourly_rate=Decimal("10.00"))
        AttendanceEvent.objects.create(
            user=worker,
            event_type=AttendanceEvent.ARRIVAL,
            timestamp=timezone.make_aware(datetime(2026, 10, 9, 9, 0), _TB),
        )
        _order(date=date(2026, 10, 10), weight="1 кг")
        report = employees("2026-10", date(2026, 10, 10))
        self.assertEqual(report["gaps"]["without_baker"], 1)
        self.assertEqual(report["gaps"]["unclosed_shifts"], 1)
        self.assertEqual(report["days"][-1]["unassigned_kilograms"], "1")
        self.assertEqual(report["employees"][0]["hours"], "0.00")
        opened = next(day for day in report["timesheet"][0]["days"] if day["date"] == "2026-10-09")
        self.assertEqual(opened["open"], True)
        self.assertEqual(opened["hours"], "0.00")

    def test_kinds_and_production_time(self):
        baker = User.objects.create_user(username="boris", password="password")
        made = _order(date=date(2026, 10, 10), taken_by=baker, weight="1 кг")
        composition = AnalyticsOrderComposition.objects.create(
            order=made,
            source_hash="hash",
            parser=AnalyticsOrderComposition.PARSER_RULES,
        )
        AnalyticsOrderCompositionItem.objects.create(
            composition=composition,
            kind=AnalyticsOrderCompositionItem.KIND_CAKE,
            name="Cake",
            quantity=2,
        )
        AnalyticsOrderCompositionItem.objects.create(
            composition=composition,
            kind=AnalyticsOrderCompositionItem.KIND_BENTO,
            name="Bento",
            quantity=1,
        )
        CrmOrderEvent.objects.create(
            order=made,
            action=CrmOrderEvent.ACTION_UPDATED,
            source=CrmOrderEvent.SOURCE_CRM,
            created_at=timezone.make_aware(datetime(2026, 10, 10, 9, 0), _TB),
            changes={"status": {"old": "new", "new": "in_work"}},
        )
        CrmOrderEvent.objects.create(
            order=made,
            action=CrmOrderEvent.ACTION_UPDATED,
            source=CrmOrderEvent.SOURCE_CRM,
            created_at=timezone.make_aware(datetime(2026, 10, 10, 11, 0), _TB),
            changes={"status": {"old": "in_work", "new": "ready"}},
        )
        _order(date=date(2026, 10, 10), taken_by=baker, weight="1 кг")
        report = employees("2026-10", date(2026, 10, 10))
        row = report["employees"][0]
        self.assertEqual(row["made"], 2)
        self.assertEqual(row["made_kilograms"], "2")
        self.assertEqual(row["kinds"], [{"kind": "cake", "quantity": 2}, {"kind": "bento", "quantity": 1}])
        self.assertEqual(row["production_minutes"], "120")
        self.assertEqual(row["production_orders"], 1)
        self.assertEqual(report["gaps"]["without_composition"], 1)
        self.assertEqual(report["gaps"]["without_production"], 1)


class AnalyticsCogsTests(TestCase):
    def test_ingredients_sorted_by_cost(self):
        flour_category = IngredientCategory.objects.create(name="Мука")
        flour = Ingredient.objects.create(
            name="Мука пшеничная",
            category=flour_category,
            unit=UNIT_GRAM,
            avg_cost=Decimal("0.050000"),
        )
        sugar = Ingredient.objects.create(name="Сахар", unit=UNIT_GRAM, avg_cost=Decimal("0.020000"))
        card = TechCard.objects.create(name="Медовик", kind=TechCard.KIND_PIECE, basis_quantity=1)
        TechCardLine.objects.create(
            tech_card=card,
            ingredient=flour,
            quantity=Decimal("200"),
            quantity_unit=UNIT_GRAM,
        )
        TechCardLine.objects.create(
            tech_card=card,
            ingredient=sugar,
            quantity=Decimal("100"),
            quantity_unit=UNIT_GRAM,
        )
        order = _order(date=date(2026, 10, 3))
        item = CrmOrderItem.objects.create(
            order=order,
            tech_card=card,
            quantity=1,
            price=Decimal("40.00"),
        )
        _order(date=date(2026, 10, 4))
        _order(date=date(2026, 9, 1))
        deleted = _order(date=date(2026, 10, 5), deleted=True)
        CrmOrderItem.objects.create(order=deleted, tech_card=card, quantity=10, price=Decimal("1.00"))
        report = cogs("2026-10", date(2026, 10, 25))
        self.assertEqual([row["name"] for row in report["ingredients"]], ["Мука пшеничная", "Сахар"])
        self.assertEqual(report["ingredients"][0]["cost"], "10.00")
        self.assertEqual(report["ingredients"][0]["quantity"], "200")
        self.assertEqual(report["ingredients"][0]["category"], "Мука")
        self.assertEqual(report["ingredients"][1]["cost"], "2.00")
        self.assertEqual(report["ingredients"][1]["quantity"], "100")
        self.assertEqual(report["food_cost"], "12.00")
        self.assertEqual(report["food_cost"], format(item_food_cost(item), "f"))
        self.assertEqual(report["coverage"], {"orders": 2, "with_cost": 1})
        self.assertEqual(report["tech_cards"][0]["name"], "Медовик")
        self.assertEqual(report["tech_cards"][0]["cost"], "12.00")
        self.assertEqual(report["tech_cards"][0]["share"], "0.3")

    def test_zero_cake_price_stays_in_cogs(self):
        flour = Ingredient.objects.create(name="Мука", unit=UNIT_GRAM, avg_cost=Decimal("0.010000"))
        card = TechCard.objects.create(name="Торт", kind=TechCard.KIND_PIECE, basis_quantity=1)
        TechCardLine.objects.create(
            tech_card=card,
            ingredient=flour,
            quantity=Decimal("100"),
            quantity_unit=UNIT_GRAM,
        )
        free = _order(date=date(2026, 10, 5), cake_price=Decimal("0.00"))
        CrmOrderItem.objects.create(order=free, tech_card=card, quantity=1, price=Decimal("0.00"))
        report = cogs("2026-10", date(2026, 10, 25))
        self.assertEqual(report["coverage"], {"orders": 1, "with_cost": 1})
        self.assertEqual(report["food_cost"], "1.00")

    def test_produced_semi_without_stock_cost_is_priced_from_recipe(self):
        flour = Ingredient.objects.create(name="Мука", unit=UNIT_GRAM, avg_cost=Decimal("0.010000"))
        sugar = Ingredient.objects.create(name="Сахар", unit=UNIT_GRAM, avg_cost=Decimal("0.005000"))
        sponge = SemiProduct.objects.create(
            name="Бисквит",
            unit=UNIT_GRAM,
            yield_quantity=Decimal("1000"),
            is_produced=True,
        )
        SemiProductLine.objects.create(
            parent=sponge,
            ingredient=flour,
            quantity=Decimal("600"),
            quantity_unit=UNIT_GRAM,
        )
        SemiProductLine.objects.create(
            parent=sponge,
            ingredient=sugar,
            quantity=Decimal("400"),
            quantity_unit=UNIT_GRAM,
        )
        card = TechCard.objects.create(name="Торт из бисквита", kind=TechCard.KIND_PIECE, basis_quantity=1)
        TechCardLine.objects.create(
            tech_card=card,
            semi_product=sponge,
            quantity=Decimal("400"),
            quantity_unit=UNIT_GRAM,
        )
        order = _order(date=date(2026, 10, 6))
        item = CrmOrderItem.objects.create(order=order, tech_card=card, quantity=1, price=Decimal("20.00"))
        report = cogs("2026-10", date(2026, 10, 25))
        self.assertEqual(report["food_cost"], "3.20")
        self.assertEqual(report["food_cost"], format(item_food_cost(item), "f"))
        self.assertEqual(report["ingredients"], [
            {
                "name": "Бисквит",
                "category": "",
                "unit": UNIT_GRAM,
                "quantity": "400",
                "cost": "3.20",
                "share": "1",
            }
        ])
