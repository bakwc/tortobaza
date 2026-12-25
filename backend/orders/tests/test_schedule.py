from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase
from rest_framework import serializers

from cart.models import Cart, CartItem, CartItemOption
from catalog.models import Category, Option, OptionGroup, Product
from orders.schedule import build_fulfillment_options, resolve_schedule_selection

_TB = ZoneInfo("Asia/Tbilisi")


class ScheduleRulesTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Cat", slug="cat", position=0)
        self.prod_same = Product.objects.create(
            category=self.cat,
            name="Same",
            slug="same-p",
            description="",
            base_price=Decimal("10.00"),
            delivery_schedule_tier=Product.DELIVERY_SCHEDULE_SAME_DAY,
        )
        self.prod_p2 = Product.objects.create(
            category=self.cat,
            name="Late",
            slug="late-p",
            description="",
            base_price=Decimal("10.00"),
            delivery_schedule_tier=Product.DELIVERY_SCHEDULE_PLUS_2,
        )
        self.prod_all_day = Product.objects.create(
            category=self.cat,
            name="AllDay",
            slug="all-day-p",
            description="",
            base_price=Decimal("10.00"),
            delivery_schedule_tier=Product.DELIVERY_SCHEDULE_ALL_DAY,
        )
        self.prod_express = Product.objects.create(
            category=self.cat,
            name="Express",
            slug="express-p",
            description="",
            base_price=Decimal("10.00"),
            delivery_schedule_tier=Product.DELIVERY_SCHEDULE_EXPRESS,
        )
        self.cart = Cart.objects.create()

    def _add_item(self, product: Product) -> None:
        CartItem.objects.create(cart=self.cart, product=product, quantity=1)

    def _add_weighted_item(self, product: Product, slug: str, weights: list[Decimal | None]) -> None:
        item = CartItem.objects.create(cart=self.cart, product=product, quantity=1)
        for index, weight in enumerate(weights):
            option_slug = f"{slug}-{index}"
            group = OptionGroup.objects.create(name=option_slug, slug=option_slug)
            option = Option.objects.create(group=group, name=option_slug, weight_kg=weight)
            CartItemOption.objects.create(cart_item=item, option=option)

    @staticmethod
    def _frozen_now(y: int, mo: int, d: int, hh: int, mm: int = 0) -> datetime:
        return datetime(y, mo, d, hh, mm, tzinfo=_TB)

    @patch("django.utils.timezone.now")
    def test_same_day_before_cutoff_today_available(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 11, 30)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["timezone"], "Asia/Tbilisi")
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")

    @patch("django.utils.timezone.now")
    def test_before_work_hours_first_slot_after_lead_time(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 30)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")
        today_slots = opts["dates"][0]["slots"]
        self.assertEqual(today_slots[0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_scheduled_slots_on_today_skip_next_three_hours(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 11, 0)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        today_slots = opts["dates"][0]["slots"]
        self.assertFalse(any(s["start_time"] == "11:00" for s in today_slots))
        self.assertFalse(any(s["start_time"] == "12:00" for s in today_slots))
        self.assertFalse(any(s["start_time"] == "13:00" for s in today_slots))
        self.assertTrue(any(s["start_time"] == "14:00" for s in today_slots))

    @patch("django.utils.timezone.now")
    def test_same_day_after_cutoff_min_tomorrow(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 16, 0)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-22")

    @patch("django.utils.timezone.now")
    def test_plus_2_starts_two_days_out(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_p2)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-23")

    @patch("django.utils.timezone.now")
    def test_all_day_after_cutoff_today_available(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 16, 0)
        self._add_item(self.prod_all_day)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")

    @patch("django.utils.timezone.now")
    def test_all_day_one_hour_lead_on_today(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 11, 0)
        self._add_item(self.prod_all_day)
        opts = build_fulfillment_options(self.cart)
        today_slots = opts["dates"][0]["slots"]
        self.assertFalse(any(s["start_time"] == "11:00" for s in today_slots))
        self.assertTrue(any(s["start_time"] == "12:00" for s in today_slots))

    @patch("django.utils.timezone.now")
    def test_mixed_cart_uses_strictest_tier(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_same)
        self._add_item(self.prod_p2)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-23")

    @patch("django.utils.timezone.now")
    def test_invalid_slot_rejected(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_same)
        with self.assertRaises(serializers.ValidationError):
            resolve_schedule_selection(
                self.cart,
                "slot",
                date(2026, 5, 21),
                time(9, 0),
                time(10, 0),
            )

    @patch("django.utils.timezone.now")
    def test_valid_slot_resolves(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        first = opts["dates"][0]["slots"][0]
        st = time.fromisoformat(first["start_time"])
        et = time.fromisoformat(first["end_time"])
        d = date.fromisoformat(opts["dates"][0]["date"])
        s, e = resolve_schedule_selection(self.cart, "slot", d, st, et)
        self.assertIsNotNone(s.tzinfo)
        self.assertIsNotNone(e.tzinfo)

    @patch("django.utils.timezone.now")
    def test_product_inherits_tier_from_category(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self.cat.delivery_schedule_tier = Product.DELIVERY_SCHEDULE_PLUS_2
        self.cat.save()
        inherited = Product.objects.create(
            category=self.cat,
            name="Inherited",
            slug="inherited-p",
            description="",
            base_price=Decimal("10.00"),
        )
        self._add_item(inherited)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-23")

    @patch("django.utils.timezone.now")
    def test_product_override_beats_category(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self.cat.delivery_schedule_tier = Product.DELIVERY_SCHEDULE_SAME_DAY
        self.cat.save()
        overridden = Product.objects.create(
            category=self.cat,
            name="Override",
            slug="override-p",
            description="",
            base_price=Decimal("10.00"),
            delivery_schedule_tier=Product.DELIVERY_SCHEDULE_PLUS_3,
        )
        self._add_item(overridden)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-24")

    @patch("django.utils.timezone.now")
    def test_future_day_slots_from_eleven_to_midnight(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_p2)
        opts = build_fulfillment_options(self.cart)
        slots = opts["dates"][0]["slots"]
        self.assertEqual(slots[0], {"start_time": "11:00", "end_time": "12:00"})
        self.assertEqual(slots[-1], {"start_time": "23:00", "end_time": "00:00"})

    @patch("django.utils.timezone.now")
    def test_midnight_slot_end_is_next_calendar_day(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_p2)
        d = date.fromisoformat(build_fulfillment_options(self.cart)["dates"][0]["date"])
        start, end = resolve_schedule_selection(
            self.cart,
            "slot",
            d,
            time(23, 0),
            time(0, 0),
        )
        start_tb = start.astimezone(_TB)
        end_tb = end.astimezone(_TB)
        self.assertEqual(start_tb.date(), d)
        self.assertEqual(start_tb.hour, 23)
        self.assertEqual(end_tb.date(), d + timedelta(days=1))
        self.assertEqual(end_tb.hour, 0)

    @patch("django.utils.timezone.now")
    def test_heavy_cake_after_eighteen_starts_tomorrow_at_fourteen(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_weighted_item(self.prod_same, "heavy", [Decimal("1.500")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-22")
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")
        self.assertEqual(opts["dates"][1]["date"], "2026-05-23")
        self.assertEqual(opts["dates"][1]["slots"][0]["start_time"], "11:00")
        with self.assertRaises(serializers.ValidationError):
            resolve_schedule_selection(
                self.cart,
                "slot",
                date(2026, 5, 22),
                time(11, 0),
                time(12, 0),
            )

    @patch("django.utils.timezone.now")
    def test_exactly_eighteen_keeps_tomorrow_at_eleven(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 0)
        self._add_weighted_item(self.prod_same, "cutoff", [Decimal("1.500")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-22")
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_explicit_light_cake_keeps_tomorrow_at_eleven(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_weighted_item(self.prod_same, "light", [Decimal("1.499")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_before_eighteen_heavy_or_unspecified_keeps_eleven(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 17, 30)
        self._add_weighted_item(self.prod_same, "early-heavy", [Decimal("2.000")])
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-22")
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_missing_weight_after_eighteen_starts_tomorrow_at_fourteen(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_blank_weight_options_after_eighteen_start_at_fourteen(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_weighted_item(self.prod_same, "blank", [None])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_one_heavy_line_shifts_the_cart(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_weighted_item(self.prod_same, "mixed-heavy", [Decimal("1.500")])
        self._add_weighted_item(self.prod_same, "mixed-light", [Decimal("1.000")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_one_unspecified_line_shifts_the_cart(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_item(self.prod_same)
        self._add_weighted_item(self.prod_same, "known-light", [Decimal("1.000")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_blank_option_beside_light_weight_keeps_eleven(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self._add_weighted_item(self.prod_same, "pair", [Decimal("1.000"), None])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_product_light_weight_without_option_keeps_eleven(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self.prod_same.weight_kg = Decimal("1.499")
        self.prod_same.save(update_fields=["weight_kg"])
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_product_heavy_weight_without_option_starts_at_fourteen(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self.prod_same.weight_kg = Decimal("1.500")
        self.prod_same.save(update_fields=["weight_kg"])
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "14:00")

    @patch("django.utils.timezone.now")
    def test_option_weight_overrides_product_weight(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 18, 1)
        self.prod_same.weight_kg = Decimal("2.000")
        self.prod_same.save(update_fields=["weight_kg"])
        self._add_weighted_item(self.prod_same, "light-option", [Decimal("1.000")])
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["slots"][0]["start_time"], "11:00")

    @patch("django.utils.timezone.now")
    def test_express_before_window_starts_at_twelve_thirty(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_express)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")
        self.assertEqual(
            opts["dates"][0]["slots"][0],
            {"start_time": "12:30", "end_time": "13:00"},
        )

    @patch("django.utils.timezone.now")
    def test_express_lead_rounds_up_to_half_hour(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 14, 10)
        self._add_item(self.prod_express)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(
            opts["dates"][0]["slots"][0],
            {"start_time": "16:00", "end_time": "16:30"},
        )

    @patch("django.utils.timezone.now")
    def test_express_near_cutoff_clamps_to_last_window(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 20, 10)
        self._add_item(self.prod_express)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")
        self.assertEqual(
            opts["dates"][0]["slots"],
            [{"start_time": "21:30", "end_time": "22:00"}],
        )

    @patch("django.utils.timezone.now")
    def test_express_after_cutoff_starts_tomorrow(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 20, 20)
        self.prod_express.weight_kg = Decimal("1.000")
        self.prod_express.save(update_fields=["weight_kg"])
        self._add_item(self.prod_express)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2026-05-22")
        slots = opts["dates"][0]["slots"]
        self.assertEqual(slots[0], {"start_time": "12:30", "end_time": "13:00"})
        self.assertEqual(slots[-1], {"start_time": "21:30", "end_time": "22:00"})

    @patch("django.utils.timezone.now")
    def test_express_with_same_day_uses_hourly_slots(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_express)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        slots = opts["dates"][0]["slots"]
        self.assertEqual(opts["dates"][0]["date"], "2026-05-21")
        self.assertEqual(slots[0], {"start_time": "13:00", "end_time": "14:00"})
        self.assertFalse(any(slot["start_time"].endswith(":30") for slot in slots))

    @patch("django.utils.timezone.now")
    def test_express_with_all_day_uses_express_windows(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 10, 0)
        self._add_item(self.prod_express)
        self._add_item(self.prod_all_day)
        opts = build_fulfillment_options(self.cart)
        slots = opts["dates"][0]["slots"]
        self.assertEqual(slots[0], {"start_time": "12:30", "end_time": "13:00"})
        self.assertTrue(any(slot["start_time"] == "16:30" for slot in slots))

    @patch("django.utils.timezone.now")
    def test_express_half_hour_slot_resolves(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 5, 21, 14, 10)
        self._add_item(self.prod_express)
        start, end = resolve_schedule_selection(
            self.cart,
            "slot",
            date(2026, 5, 21),
            time(16, 30),
            time(17, 0),
        )
        self.assertEqual(start.astimezone(_TB).time(), time(16, 30))
        self.assertEqual(end.astimezone(_TB).time(), time(17, 0))

    @patch("django.utils.timezone.now")
    def test_closed_holiday_dates_are_skipped_before_closure(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 12, 29, 10, 0)
        self._add_item(self.prod_same)
        dates = [entry["date"] for entry in build_fulfillment_options(self.cart)["dates"]]
        self.assertIn("2026-12-29", dates)
        self.assertNotIn("2026-12-30", dates)
        self.assertNotIn("2026-12-31", dates)
        self.assertNotIn("2027-01-01", dates)
        self.assertNotIn("2027-01-02", dates)
        self.assertNotIn("2027-01-03", dates)
        self.assertIn("2027-01-04", dates)

    @patch("django.utils.timezone.now")
    def test_website_orders_closed_on_december_thirtieth(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 12, 30, 10, 0)
        self._add_item(self.prod_same)
        self.assertEqual(build_fulfillment_options(self.cart)["dates"], [])

    @patch("django.utils.timezone.now")
    def test_website_orders_closed_on_january_third(self, mock_now):
        mock_now.return_value = self._frozen_now(2027, 1, 3, 10, 0)
        self._add_item(self.prod_same)
        self.assertEqual(build_fulfillment_options(self.cart)["dates"], [])

    @patch("django.utils.timezone.now")
    def test_website_orders_reopen_on_january_fourth(self, mock_now):
        mock_now.return_value = self._frozen_now(2027, 1, 4, 10, 0)
        self._add_item(self.prod_same)
        opts = build_fulfillment_options(self.cart)
        self.assertEqual(opts["dates"][0]["date"], "2027-01-04")

    @patch("django.utils.timezone.now")
    def test_closed_holiday_slot_is_rejected(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 12, 29, 10, 0)
        self._add_item(self.prod_same)
        with self.assertRaises(serializers.ValidationError):
            resolve_schedule_selection(
                self.cart,
                "slot",
                date(2026, 12, 31),
                time(14, 0),
                time(15, 0),
            )

    @patch("django.utils.timezone.now")
    def test_order_during_closure_is_rejected(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 12, 31, 10, 0)
        self._add_item(self.prod_same)
        with self.assertRaises(serializers.ValidationError):
            resolve_schedule_selection(
                self.cart,
                "slot",
                date(2027, 1, 4),
                time(14, 0),
                time(15, 0),
            )

    @patch("django.utils.timezone.now")
    def test_january_fourth_slot_resolves_before_closure(self, mock_now):
        mock_now.return_value = self._frozen_now(2026, 12, 29, 10, 0)
        self._add_item(self.prod_same)
        start, end = resolve_schedule_selection(
            self.cart,
            "slot",
            date(2027, 1, 4),
            time(14, 0),
            time(15, 0),
        )
        self.assertEqual(start.astimezone(_TB).date(), date(2027, 1, 4))
        self.assertEqual(end.astimezone(_TB).time(), time(15, 0))
