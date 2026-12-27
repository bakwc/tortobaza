import hashlib
import io
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import requests
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from crm.google_maps import SWEET_CHILL_COORDS
from crm.models import (
    CrmOrder,
    CrmOrderImage,
    CrmOrderItem,
    CrmOrderReadyImage,
    CrmOrderItemLine,
    CrmOrderItemModifier,
    DeliveryRouteResolveFailure,
    FinancialAccount,
    GoogleAddressResolveFailure,
    ResolvedGoogleAddress,
    ResolvedYandexAddress,
    YandexAddressResolveFailure,
)
from crm.telegram import (
    _persist_telegram_state,
    _telegram_post,
    build_crm_order_telegram_html,
    build_crm_order_telegram_payload,
    crm_order_in_telegram_window,
    crm_order_slot_datetime,
    crm_order_telegram_hash,
    crm_order_telegram_items,
    sync_crm_order_to_telegram,
    sync_ready_photos_to_telegram,
)
from menu.models import Ingredient, Modifier, ModifierGroup, TechCard

_TB = ZoneInfo("Asia/Tbilisi")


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


def _jpeg(name: str) -> SimpleUploadedFile:
    buf = io.BytesIO()
    im = Image.new("RGB", (40, 40), color="pink")
    im.save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


@override_settings(
    TELEGRAM_BOT_TOKEN="bot-token",
    TELEGRAM_CHAT_ID="site-chat",
    TELEGRAM_CRM_CHAT_ID="crm-chat",
)
class CrmTelegramTests(TestCase):
    def setUp(self):
        self.calls = []
        self._next_id = 100
        self.urlopen_patcher = patch(
            "crm.telegram.requests.post",
            side_effect=self._post,
        )
        self.urlopen_patcher.start()
        self.addCleanup(self.urlopen_patcher.stop)
        self.card_sms_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.import_card_sms",
            lambda: None,
        )
        self.card_sms_patcher.start()
        self.addCleanup(self.card_sms_patcher.stop)
        self.wolt_reports_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.import_wolt_reports",
            lambda: None,
        )
        self.wolt_reports_patcher.start()
        self.addCleanup(self.wolt_reports_patcher.stop)
        self.wolt_order_links_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_wolt_order_links",
            lambda: None,
        )
        self.wolt_order_links_patcher.start()
        self.addCleanup(self.wolt_order_links_patcher.stop)
        self.wolt_bog_transfers_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_wolt_bog_transfers",
            lambda: None,
        )
        self.wolt_bog_transfers_patcher.start()
        self.addCleanup(self.wolt_bog_transfers_patcher.stop)
        self.flowwow_sync_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_flowwow_orders"
        )
        self.flowwow_sync_patcher.start()
        self.addCleanup(self.flowwow_sync_patcher.stop)
        self.flowwow_catalog_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_flowwow_catalog_if_stale",
            lambda: None,
        )
        self.flowwow_catalog_patcher.start()
        self.addCleanup(self.flowwow_catalog_patcher.stop)
        self.waybill_sync_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_waybills",
            lambda: None,
        )
        self.waybill_sync_patcher.start()
        self.addCleanup(self.waybill_sync_patcher.stop)
        self.invoice_sync_patcher = patch(
            "crm.management.commands.sync_crm_orders_to_telegram.sync_invoices",
            lambda: None,
        )
        self.invoice_sync_patcher.start()
        self.addCleanup(self.invoice_sync_patcher.stop)
        FinancialAccount.objects.create(
            name="PayPal",
            kind=FinancialAccount.KIND_VIRTUAL,
            currency="USD",
        )
        self.google_get_patcher = patch("crm.google_maps.requests.get")
        self.google_get = self.google_get_patcher.start()
        self.addCleanup(self.google_get_patcher.stop)
        google_response = MagicMock()
        google_response.text = '"coordinates":[41.645449,41.623987]'
        google_response.url = "https://yandex.com/maps/?text=Rustaveli"
        google_response.raise_for_status = MagicMock()
        self.google_get.return_value = google_response
        self.routes_post = MagicMock()
        route_response = MagicMock()
        route_response.raise_for_status = MagicMock()
        route_response.json.return_value = [
            {
                "originIndex": 0,
                "destinationIndex": 0,
                "status": {},
                "condition": "ROUTE_EXISTS",
                "distanceMeters": 4200,
                "duration": "165s",
                "staticDuration": "150s",
            }
        ]
        self.routes_post.return_value = route_response

    def _next_message_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _post(self, url, **kwargs):
        if "api.telegram.org" not in url:
            return self.routes_post(url, **kwargs)
        json_body = kwargs.get("json")
        data = kwargs.get("data")
        files = kwargs.get("files")
        timeout = kwargs.get("timeout")
        method = url.rsplit("/", 1)[-1]
        if json_body is not None:
            chat_id = str(json_body["chat_id"])
            self.calls.append({"method": method, "payload": json_body, "chat_id": chat_id, "timeout": timeout})
            if method == "deleteMessage":
                return FakeResponse({"ok": True, "result": True})
            if method == "sendMediaGroup":
                raise AssertionError("sendMediaGroup must be multipart")
            mid = self._next_message_id()
            return FakeResponse({"ok": True, "result": {"message_id": mid}})
        chat_id = data["chat_id"]
        caption = data.get("caption", "")
        parse_mode = data.get("parse_mode", "")
        if data.get("media"):
            first = json.loads(data["media"])[0]
            if not caption:
                caption = first.get("caption", "")
            if not parse_mode:
                parse_mode = first.get("parse_mode", "")
        self.calls.append(
            {
                "method": method,
                "payload": None,
                "chat_id": chat_id,
                "caption": caption,
                "parse_mode": parse_mode,
                "timeout": timeout,
            }
        )
        if method == "sendMediaGroup":
            ids = [self._next_message_id() for _ in files]
            return FakeResponse({"ok": True, "result": [{"message_id": i} for i in ids]})
        mid = self._next_message_id()
        return FakeResponse({"ok": True, "result": {"message_id": mid}})

    def _slot(self, delta: timedelta):
        point = timezone.now().astimezone(_TB) + delta
        return point.date(), point.time().replace(microsecond=0)

    def _create_order(self, *, delta: timedelta, **kwargs) -> CrmOrder:
        d, t = self._slot(delta)
        defaults = {
            "date": d,
            "time_start": t,
            "contact": "Customer",
            "nickname": "@nick",
            "delivery_address": "Rustaveli 1",
            "fulfillment_type": CrmOrder.FULFILLMENT_DELIVERY,
            "weight": "2kg",
            "filling": "Vanilla",
            "description": "Note",
            "cake_price": Decimal("120.00"),
            "prepayment": Decimal("30.00"),
            "is_paid": False,
            "payment_type": CrmOrder.PAYMENT_CASH,
        }
        defaults.update(kwargs)
        return CrmOrder.objects.create(**defaults)

    def test_outside_future_window_does_not_post(self):
        now_tb = timezone.now().astimezone(_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date() + timedelta(days=2),
        )
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertIsNone(order.telegram_message_id)

    def test_next_calendar_day_before_16_does_not_post(self):
        now_tb = timezone.now().astimezone(_TB)
        frozen = datetime.combine(now_tb.date(), time(15, 59), tzinfo=_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date() + timedelta(days=1),
            time_start=time(23, 0),
            time_end=None,
        )
        with patch("crm.telegram.timezone.now", return_value=frozen):
            sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertIsNone(order.telegram_message_id)

    def test_next_calendar_day_from_16_posts(self):
        now_tb = timezone.now().astimezone(_TB)
        frozen = datetime.combine(now_tb.date(), time(16, 0), tzinfo=_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date() + timedelta(days=1),
            time_start=time(23, 0),
            time_end=None,
        )
        with patch("crm.telegram.timezone.now", return_value=frozen):
            sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")

    def test_within_window_posts_to_crm_chat(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")
        self.assertEqual(self.calls[0]["chat_id"], "crm-chat")
        self.assertNotEqual(self.calls[0]["chat_id"], "site-chat")
        order.refresh_from_db()
        self.assertIsNotNone(order.telegram_message_id)
        html = self.calls[0]["payload"]["text"]
        self.assertIn("Customer", html)
        self.assertIn("Note", html)
        self.assertEqual(order.telegram_payload_hash, crm_order_telegram_hash(order))

    def test_past_within_seven_days_posts(self):
        order = self._create_order(delta=timedelta(days=-3))
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")

    def test_older_than_seven_days_does_not_post(self):
        order = self._create_order(delta=timedelta(days=-8))
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertIsNone(order.telegram_message_id)

    def test_explicit_midnight_slot_is_end_of_specified_day(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            date=date(2026, 8, 28),
            time_start=time(0, 0),
            time_end=None,
        )
        self.assertEqual(
            crm_order_slot_datetime(order),
            datetime(2026, 8, 29, 0, 0, tzinfo=_TB),
        )

    def test_missing_time_slot_stays_start_of_specified_day(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            date=date(2026, 8, 28),
            time_start=None,
            time_end=None,
        )
        self.assertEqual(
            crm_order_slot_datetime(order),
            datetime(2026, 8, 28, 0, 0, tzinfo=_TB),
        )

    def test_seven_day_window_includes_midnight_order_from_seven_days_ago(self):
        frozen = datetime(2026, 8, 28, 16, 53, tzinfo=_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=date(2026, 8, 21),
            time_start=time(0, 0),
            time_end=None,
        )
        self.assertTrue(crm_order_in_telegram_window(order, frozen))
        with patch("crm.telegram.timezone.now", return_value=frozen):
            sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")

    def test_today_midnight_posts_before_16(self):
        now_tb = timezone.now().astimezone(_TB)
        frozen = datetime.combine(now_tb.date(), time(15, 59), tzinfo=_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date(),
            time_start=time(0, 0),
            time_end=None,
        )
        with patch("crm.telegram.timezone.now", return_value=frozen):
            sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")

    def test_second_sync_without_changes_skips_http(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])

    def test_persist_retries_on_database_locked(self):
        order = self._create_order(delta=timedelta(hours=2))
        attempts = {"n": 0}

        def flaky(persist_order, message_id, media, payload_hash):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise OperationalError("database is locked")
            _persist_telegram_state(persist_order, message_id, media, payload_hash)

        with patch("crm.telegram._persist_telegram_state", side_effect=flaky):
            with patch("crm.telegram.time_module.sleep") as slept:
                sync_crm_order_to_telegram(order.pk)
        order.refresh_from_db()
        self.assertIsNotNone(order.telegram_message_id)
        self.assertEqual(attempts["n"], 2)
        slept.assert_called_once_with(0.3)
        self.assertEqual([c["method"] for c in self.calls], ["sendMessage"])

    def test_is_paid_change_edits_message(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        order.is_paid = True
        order.save(update_fields=["is_paid", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText"])
        self.assertIn("Оплачен:</b> да", self.calls[0]["payload"]["text"])

    def test_taken_by_telegram_nick_in_html_and_edits(self):
        chef = User.objects.create_user(username="chef", password="password")
        UserProfile.objects.create(user=chef, telegram_username="chef_anna")
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        html = build_crm_order_telegram_html(order)
        self.assertNotIn("Готовит шеф", html)
        self.assertNotIn("готовит лапками", html)
        self.calls.clear()
        order.taken_by = chef
        order.save(update_fields=["taken_by", "updated_at"])
        html = build_crm_order_telegram_html(order)
        self.assertIn(
            '<a href="https://t.me/chef_anna">chef_anna</a> готовит лапками (@chef_anna)',
            html,
        )
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText"])
        self.assertIn("@chef_anna", self.calls[0]["payload"]["text"])

    def test_taken_by_falls_back_to_username_without_link(self):
        chef = User.objects.create_user(username="site_chef", password="password")
        order = self._create_order(delta=timedelta(hours=2), taken_by=chef)
        html = build_crm_order_telegram_html(order)
        self.assertIn("site_chef готовит лапками", html)
        self.assertNotIn("t.me", html)
        self.assertNotIn("(@", html)

    def test_taken_by_internal_name_in_html(self):
        chef = User.objects.create_user(username="chef", password="password")
        UserProfile.objects.create(
            user=chef,
            telegram_username="chef_anna",
            internal_name="Енот Даша",
        )
        order = self._create_order(delta=timedelta(hours=2), taken_by=chef)
        html = build_crm_order_telegram_html(order)
        self.assertIn(
            '<a href="https://t.me/chef_anna">Енот Даша</a> готовит лапками (@chef_anna)',
            html,
        )

    def test_taken_by_cooked_female_when_ready(self):
        chef = User.objects.create_user(username="chef", password="password")
        UserProfile.objects.create(user=chef, telegram_username="chef_anna")
        order = self._create_order(
            delta=timedelta(hours=2),
            taken_by=chef,
            status=CrmOrder.STATUS_READY,
        )
        html = build_crm_order_telegram_html(order)
        self.assertIn("приготовила лапками", html)
        self.assertNotIn("готовит лапками", html)

    def test_taken_by_cooked_male_when_ready(self):
        chef = User.objects.create_user(username="chef", password="password")
        UserProfile.objects.create(
            user=chef,
            telegram_username="chef_anna",
            gender=UserProfile.GENDER_MALE,
        )
        order = self._create_order(
            delta=timedelta(hours=2),
            taken_by=chef,
            status=CrmOrder.STATUS_READY,
        )
        html = build_crm_order_telegram_html(order)
        self.assertIn("приготовил лапками", html)
        self.assertNotIn("приготовила лапками", html)

    def test_created_by_telegram_nick_in_html(self):
        staff = User.objects.create_user(username="staff", password="password")
        UserProfile.objects.create(user=staff, telegram_username="staff_anna")
        order = self._create_order(delta=timedelta(hours=2), created_by=staff)
        html = build_crm_order_telegram_html(order)
        self.assertIn(
            'оформила <a href="https://t.me/staff_anna">staff_anna</a> (@staff_anna)',
            html,
        )
        payload = build_crm_order_telegram_payload(order)
        self.assertEqual(payload["created_by_name"], "staff_anna")
        self.assertEqual(payload["created_by_telegram_url"], "https://t.me/staff_anna")

    def test_created_by_falls_back_to_username_without_link(self):
        staff = User.objects.create_user(username="site_staff", password="password")
        order = self._create_order(delta=timedelta(hours=2), created_by=staff)
        html = build_crm_order_telegram_html(order)
        self.assertIn("оформила site_staff", html)
        self.assertNotIn("t.me", html)

    def test_created_by_male_uses_masculine_verb(self):
        staff = User.objects.create_user(username="staff", password="password")
        UserProfile.objects.create(
            user=staff,
            telegram_username="staff_bob",
            gender=UserProfile.GENDER_MALE,
        )
        order = self._create_order(delta=timedelta(hours=2), created_by=staff)
        html = build_crm_order_telegram_html(order)
        self.assertIn("оформил ", html)
        self.assertNotIn("оформила", html)

    def test_delivered_by_telegram_nick_in_html(self):
        courier = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(user=courier, telegram_username="courier_anna")
        order = self._create_order(
            delta=timedelta(hours=2),
            delivered_by=courier,
            status=CrmOrder.STATUS_IN_DELIVERY,
        )
        html = build_crm_order_telegram_html(order)
        self.assertIn(
            '<a href="https://t.me/courier_anna">courier_anna</a> доставляет (@courier_anna)',
            html,
        )
        payload = build_crm_order_telegram_payload(order)
        self.assertEqual(payload["delivered_by_name"], "courier_anna")
        self.assertEqual(payload["delivered_by_telegram_url"], "https://t.me/courier_anna")

    def test_delivered_by_male_when_delivered(self):
        courier = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(
            user=courier,
            telegram_username="courier_bob",
            gender=UserProfile.GENDER_MALE,
        )
        order = self._create_order(
            delta=timedelta(hours=2),
            delivered_by=courier,
            status=CrmOrder.STATUS_DELIVERED,
        )
        html = build_crm_order_telegram_html(order)
        self.assertIn("доставил (@courier_bob)", html)
        self.assertNotIn("доставила", html)
        self.assertNotIn("доставляет", html)

    def test_delivered_by_female_when_delivered(self):
        courier = User.objects.create_user(username="courier", password="password")
        UserProfile.objects.create(user=courier, telegram_username="courier_anna")
        order = self._create_order(
            delta=timedelta(hours=2),
            delivered_by=courier,
            status=CrmOrder.STATUS_DELIVERED,
        )
        html = build_crm_order_telegram_html(order)
        self.assertIn("доставила (@courier_anna)", html)
        self.assertNotIn("доставляет", html)

    def test_slot_change_edits_and_replies(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        original_id = CrmOrder.objects.get(pk=order.pk).telegram_message_id
        self.calls.clear()
        new_date, new_time = self._slot(timedelta(hours=5))
        order.date = new_date
        order.time_start = new_time
        order.save(update_fields=["date", "time_start", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        reply = self.calls[1]["payload"]
        self.assertEqual(reply["reply_to_message_id"], original_id)
        self.assertIn("время доставки / выдачи поменялось на", reply["text"])
        self.assertIn("исходное сообщение", reply["text"])

    def test_address_change_edits_and_replies(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        original_id = CrmOrder.objects.get(pk=order.pk).telegram_message_id
        self.calls.clear()
        order.delivery_address = "Gorgiladze 15"
        order.save(update_fields=["delivery_address", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        reply = self.calls[1]["payload"]
        self.assertEqual(reply["reply_to_message_id"], original_id)
        self.assertIn("адрес поменялся на Gorgiladze 15", reply["text"])
        self.assertIn("исходное сообщение", reply["text"])
        order.refresh_from_db()
        self.assertEqual(order.telegram_posted_delivery_address, "Gorgiladze 15")

    def test_html_lists_items_without_weight_and_filling(self):
        order = self._create_order(delta=timedelta(hours=2))
        item = CrmOrderItem.objects.create(
            order=order,
            tech_card=TechCard.objects.create(name="Медовик", kind=TechCard.KIND_PIECE, basis_quantity=1),
            quantity=2,
            weight_kg=Decimal("1.500"),
            comment="С днем рождения",
            position=0,
        )
        group = ModifierGroup.objects.create(
            name="Decor",
            selection_type=ModifierGroup.SELECTION_MULTI,
        )
        modifier = Modifier.objects.create(group=group, name="Надпись")
        CrmOrderItemModifier.objects.create(item=item, modifier=modifier, quantity=2)
        ingredient = Ingredient.objects.create(name="Свечи", unit="pcs")
        CrmOrderItemLine.objects.create(item=item, ingredient=ingredient, quantity=Decimal("1"))
        html = build_crm_order_telegram_html(order)
        self.assertIn("<b>Позиции:</b>", html)
        self.assertIn("• 2 × Медовик · 1.5 кг", html)
        self.assertIn("   Надпись × 2", html)
        self.assertIn("   Свечи", html)
        self.assertIn("   С днем рождения", html)
        self.assertNotIn("<b>Вес:</b>", html)
        self.assertNotIn("<b>Начинка:</b>", html)

    def test_items_change_edits_and_replies(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderItem.objects.create(
            order=order,
            tech_card=TechCard.objects.create(name="Медовик", kind=TechCard.KIND_PIECE, basis_quantity=1),
            quantity=1,
            position=0,
        )
        sync_crm_order_to_telegram(order.pk)
        original_id = CrmOrder.objects.get(pk=order.pk).telegram_message_id
        self.calls.clear()
        CrmOrderItem.objects.create(
            order=order,
            tech_card=TechCard.objects.create(name="Бенто", kind=TechCard.KIND_PIECE, basis_quantity=1),
            quantity=1,
            position=1,
        )
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        reply = self.calls[1]["payload"]
        self.assertEqual(reply["reply_to_message_id"], original_id)
        self.assertIn("позиции поменялись", reply["text"])
        self.assertIn("Бенто", reply["text"])
        self.assertIn("исходное сообщение", reply["text"])
        order.refresh_from_db()
        self.assertEqual(order.telegram_posted_items, crm_order_telegram_items(order))
        self.calls.clear()
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])

    def test_posted_order_moved_beyond_horizon_still_edits(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        new_date, new_time = self._slot(timedelta(days=5))
        order.date = new_date
        order.time_start = new_time
        order.save(update_fields=["date", "time_start", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        order.refresh_from_db()
        self.assertEqual(order.telegram_posted_date, new_date)

    def test_delete_after_post_edits_cancelled(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        order.deleted = True
        order.save(update_fields=["deleted", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual([c["method"] for c in self.calls], ["editMessageText"])
        self.assertIn("ОТМЕНЁН", self.calls[0]["payload"]["text"])

    def test_deleted_unposted_does_not_post(self):
        order = self._create_order(delta=timedelta(hours=2), deleted=True)
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])

    def test_delivered_wolt_unposted_does_not_post(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            wolt_order_id=318,
            payment_type=CrmOrder.PAYMENT_WOLT,
            status=CrmOrder.STATUS_DELIVERED,
        )
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertIsNone(order.telegram_message_id)

    def test_delivered_wolt_already_posted_still_edits(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            wolt_order_id=319,
            payment_type=CrmOrder.PAYMENT_WOLT,
            status=CrmOrder.STATUS_DELIVERED,
        )
        order.telegram_message_id = 1
        order.telegram_payload_hash = crm_order_telegram_hash(order)
        order.telegram_posted_date = order.date
        order.telegram_posted_time_start = order.time_start
        order.telegram_posted_time_end = order.time_end
        order.telegram_posted_delivery_address = order.delivery_address
        order.telegram_posted_items = crm_order_telegram_items(order)
        order.save(
            update_fields=[
                "telegram_message_id",
                "telegram_payload_hash",
                "telegram_posted_date",
                "telegram_posted_time_start",
                "telegram_posted_time_end",
                "telegram_posted_delivery_address",
                "telegram_posted_items",
            ]
        )
        order.is_paid = True
        order.save(update_fields=["is_paid", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual([c["method"] for c in self.calls], ["editMessageText"])
        self.assertIn("Оплачен:</b> да", self.calls[0]["payload"]["text"])

    def test_delivered_without_wolt_id_posts(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            status=CrmOrder.STATUS_DELIVERED,
        )
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendMessage")
        order.refresh_from_db()
        self.assertIsNotNone(order.telegram_message_id)

    def test_command_posts_unposted_in_window(self):
        posted = self._create_order(delta=timedelta(hours=2))
        posted.telegram_message_id = 1
        posted.telegram_payload_hash = crm_order_telegram_hash(posted)
        posted.telegram_posted_date = posted.date
        posted.telegram_posted_time_start = posted.time_start
        posted.telegram_posted_time_end = posted.time_end
        posted.telegram_posted_delivery_address = posted.delivery_address
        posted.telegram_posted_items = crm_order_telegram_items(posted)
        posted.save(
            update_fields=[
                "telegram_message_id",
                "telegram_payload_hash",
                "telegram_posted_date",
                "telegram_posted_time_start",
                "telegram_posted_time_end",
                "telegram_posted_delivery_address",
                "telegram_posted_items",
            ]
        )
        pending = self._create_order(delta=timedelta(hours=3))
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Rustaveli"
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
        pending.refresh_from_db()
        self.assertIsNotNone(pending.telegram_message_id)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])

    def test_command_edits_posted_order_moved_beyond_horizon(self):
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        new_date, new_time = self._slot(timedelta(days=5))
        order.date = new_date
        order.time_start = new_time
        order.save(update_fields=["date", "time_start", "updated_at"])
        call_command("sync_crm_orders_to_telegram")
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        self.assertIn("время доставки / выдачи поменялось на", self.calls[1]["payload"]["text"])
        order.refresh_from_db()
        self.assertEqual(order.telegram_posted_date, new_date)
        self.calls.clear()
        call_command("sync_crm_orders_to_telegram")
        self.assertEqual(self.calls, [])

    def test_single_photo_uses_send_photo(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderImage.objects.create(order=order, image=_jpeg("one.jpg"), position=0)
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["sendPhoto", "sendMessage"])
        self.assertEqual(self.calls[0]["chat_id"], "crm-chat")
        order.refresh_from_db()
        self.assertEqual(len(order.telegram_media_ids), 1)

    def test_multiple_photos_uses_media_group(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderImage.objects.create(order=order, image=_jpeg("a.jpg"), position=0)
        CrmOrderImage.objects.create(order=order, image=_jpeg("b.jpg"), position=1)
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["sendMediaGroup", "sendMessage"])
        order.refresh_from_db()
        self.assertEqual(len(order.telegram_media_ids), 2)

    def test_no_photos_sends_text_only(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual([c["method"] for c in self.calls], ["sendMessage"])

    def test_skips_when_settings_empty(self):
        order = self._create_order(delta=timedelta(hours=2))
        with override_settings(TELEGRAM_BOT_TOKEN="", TELEGRAM_CRM_CHAT_ID="crm-chat"):
            sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])

    def test_html_contains_useful_fields(self):
        order = self._create_order(
            delta=timedelta(hours=2),
            status=CrmOrder.STATUS_DELIVERED,
            is_paid=True,
        )
        text = build_crm_order_telegram_html(order)
        self.assertIn("Доставка", text)
        self.assertIn("Оплачен:</b> да", text)
        self.assertIn("🔵 <b>CRM заказ #", text)
        self.assertIn("Статус:</b> 🔵 Доставлен", text)
        self.assertIn(
            f"https://sweet-chill.ge/ru/crm?date={order.date.isoformat()}&amp;order={order.pk}",
            text,
        )
        self.assertIn(f"https://sweet-chill.ge/ru/crm/{order.pk}/edit", text)
        self.assertIn(">смотреть</a>", text)
        self.assertIn(">редактировать</a>", text)
        self.assertIn("<b>Адрес:</b> Rustaveli 1", text)
        self.assertIn("<b>Получатель:</b> Customer", text)
        self.assertNotIn("WhatsApp", text)
        self.assertNotIn("wa.me", text)
        self.assertNotIn("t.me", text)

    def test_html_new_status_includes_take_in_work(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_NEW)
        text = build_crm_order_telegram_html(order)
        self.assertIn("⚪ <b>CRM заказ #", text)
        self.assertIn("Статус:</b> ⚪ Новый", text)
        self.assertIn(f"https://sweet-chill.ge/ru/crm/{order.pk}/take", text)
        self.assertIn(">взять в работу</a>", text)

    def test_html_status_marks(self):
        cases = [
            (CrmOrder.STATUS_UNCONFIRMED, "⚫", "Не подтвержденный"),
            (CrmOrder.STATUS_NEW, "⚪", "Новый"),
            (CrmOrder.STATUS_IN_WORK, "🟠", "В работе"),
            (CrmOrder.STATUS_READY, "🟡", "Готов"),
            (CrmOrder.STATUS_CLIENT_APPROVED, "🟢", "Одобрен клиентом"),
            (CrmOrder.STATUS_IN_DELIVERY, "🟣", "В доставке"),
            (CrmOrder.STATUS_DELIVERED, "🔵", "Доставлен"),
            (CrmOrder.STATUS_EATEN_BY_OPOSSUMS, "🟣", "Поедается Опоссумами"),
        ]
        for status, mark, label in cases:
            order = self._create_order(delta=timedelta(hours=2), status=status)
            text = build_crm_order_telegram_html(order)
            self.assertIn(f"{mark} <b>CRM заказ #{order.pk}</b>", text)
            self.assertIn(f"Статус:</b> {mark} {label}", text)

    def test_html_delivered_omits_take_in_work_link(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_DELIVERED)
        text = build_crm_order_telegram_html(order)
        self.assertNotIn("/take", text)
        self.assertNotIn("взять в работу", text)
        self.assertNotIn("take_in_work_url", build_crm_order_telegram_payload(order))

    def test_unconfirmed_omits_take_in_work_url(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_UNCONFIRMED)
        text = build_crm_order_telegram_html(order)
        self.assertNotIn("/take", text)
        self.assertNotIn("взять в работу", text)
        self.assertNotIn("take_in_work_url", build_crm_order_telegram_payload(order))

    def test_delivered_stale_hash_without_take_url_skips_edit(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_DELIVERED)
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        order.refresh_from_db()
        order.telegram_payload_hash = crm_order_telegram_hash(order)
        order.save(update_fields=["telegram_payload_hash", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual(self.calls, [])

    def test_edit_message_not_modified_still_persists_hash(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_DELIVERED)
        sync_crm_order_to_telegram(order.pk)
        order.refresh_from_db()
        order.telegram_payload_hash = "0" * 64
        order.save(update_fields=["telegram_payload_hash", "updated_at"])
        self.calls.clear()
        original = self._post

        def boom(url, json=None, data=None, files=None, timeout=None):
            method = url.rsplit("/", 1)[-1]
            if method == "editMessageText":
                return FakeResponse(
                    {
                        "ok": False,
                        "error_code": 400,
                        "description": "Bad Request: message is not modified",
                    },
                    status_code=400,
                )
            return original(url, json=json, data=data, files=files, timeout=timeout)

        with patch("crm.telegram.requests.post", side_effect=boom):
            sync_crm_order_to_telegram(order.pk)
        order.refresh_from_db()
        self.assertEqual(order.telegram_payload_hash, crm_order_telegram_hash(order))

    def test_stale_hash_without_take_url_edits_message(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_crm_order_to_telegram(order.pk)
        self.calls.clear()
        payload = build_crm_order_telegram_payload(order)
        payload.pop("take_in_work_url")
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        order.telegram_payload_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        order.save(update_fields=["telegram_payload_hash", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        self.assertEqual([c["method"] for c in self.calls], ["editMessageText"])
        self.assertIn("взять в работу", self.calls[0]["payload"]["text"])

    def test_html_adds_e164_and_whatsapp_for_phone_contact(self):
        order = self._create_order(delta=timedelta(hours=2), contact="+7 916 123 45 67 Иван")
        text = build_crm_order_telegram_html(order)
        self.assertIn("<b>Получатель:</b> +7 916 123 45 67 Иван", text)
        self.assertIn("+79161234567", text)
        self.assertIn('<a href="https://wa.me/79161234567">WhatsApp</a>', text)
        self.assertNotIn("t.me", text)
        self.assertNotIn("tel:", text)

    def test_html_includes_prep_and_delivery_times(self):
        now_tb = timezone.now().astimezone(_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date(),
            time_start=time(13, 0),
            time_end=time(14, 0),
        )
        text = build_crm_order_telegram_html(order)
        date_part = order.date.strftime("%d.%m.%Y")
        self.assertIn(f"<b>Время доставки:</b> {date_part}, 13:00 – 14:00", text)
        self.assertIn(f"<b>Приготовить к:</b> {date_part}, 12:30", text)

    def test_html_prep_uses_route_duration(self):
        now_tb = timezone.now().astimezone(_TB)
        order = self._create_order(
            delta=timedelta(hours=2),
            date=now_tb.date(),
            time_start=time(13, 0),
            time_end=time(14, 0),
        )
        order.delivery_duration_seconds = 20 * 60
        text = build_crm_order_telegram_html(order)
        date_part = order.date.strftime("%d.%m.%Y")
        self.assertIn(f"<b>Приготовить к:</b> {date_part}, 12:20", text)

    def test_layout_key_changes_hash(self):
        order = self._create_order(delta=timedelta(hours=2))
        payload = build_crm_order_telegram_payload(order)
        self.assertEqual(payload["time_lines"], "delivery_prep_two_lines")
        encoded_old = json.dumps(
            {k: v for k, v in payload.items() if k != "time_lines"},
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        old_hash = hashlib.sha256(encoded_old.encode("utf-8")).hexdigest()
        self.assertNotEqual(old_hash, crm_order_telegram_hash(order))
        payload_only = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        payload_only_hash = hashlib.sha256(payload_only.encode("utf-8")).hexdigest()
        self.assertNotEqual(payload_only_hash, crm_order_telegram_hash(order))

    def test_when_ready_html(self):
        order = self._create_order(delta=timedelta(hours=2), time_start=None, when_ready=True)
        text = build_crm_order_telegram_html(order)
        self.assertIn("по готовности", text)
        self.assertNotIn("время не указано", text)
        self.assertNotIn("Приготовить к", text)

    def test_when_ready_slot_change_from_unknown_replies(self):
        order = self._create_order(delta=timedelta(hours=2), time_start=None)
        sync_crm_order_to_telegram(order.pk)
        original_id = CrmOrder.objects.get(pk=order.pk).telegram_message_id
        self.calls.clear()
        order.when_ready = True
        order.save(update_fields=["when_ready", "updated_at"])
        sync_crm_order_to_telegram(order.pk)
        methods = [c["method"] for c in self.calls]
        self.assertEqual(methods, ["editMessageText", "sendMessage"])
        reply = self.calls[1]["payload"]
        self.assertEqual(reply["reply_to_message_id"], original_id)
        self.assertIn("по готовности", reply["text"])

    def test_create_api_schedules_sync(self):
        user = User.objects.create_user(username="admin", password="password", is_staff=True)
        grant(user, "edit_orders")
        client = APIClient()
        client.force_authenticate(user=user)
        d, t = self._slot(timedelta(hours=2))
        with patch("crm.views.schedule_crm_order_telegram_sync") as scheduled:
            response = client.post(
                "/api/crm/orders/",
                {
                    "date": d.isoformat(),
                    "time_start": t.strftime("%H:%M:%S"),
                    "contact": "Customer",
                    "delivery_address": "Addr",
                    "fulfillment_type": "delivery",
                    "weight": "1kg",
                    "filling": "Choco",
                    "cake_price": "50.00",
                    "prepayment": "10.00",
                    "is_paid": False,
                    "payment_type": "cash",
                },
            )
        self.assertEqual(response.status_code, 201)
        scheduled.assert_called_once_with(response.json()["id"])
        self.assertNotIn("telegram_message_id", response.json())

    def test_html_uses_yandex_link_when_cached(self):
        order = self._create_order(delta=timedelta(hours=2))
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        text = build_crm_order_telegram_html(order)
        self.assertIn(
            '<b>Адрес:</b> <a href="https://yandex.com/maps/?text=Rustaveli">Rustaveli 1</a>',
            text,
        )

    def test_command_resolves_uncached_delivery_address(self):
        posted = self._create_order(delta=timedelta(hours=2))
        posted.telegram_message_id = 1
        posted.telegram_payload_hash = crm_order_telegram_hash(posted)
        posted.telegram_posted_date = posted.date
        posted.telegram_posted_time_start = posted.time_start
        posted.telegram_posted_time_end = posted.time_end
        posted.telegram_posted_delivery_address = posted.delivery_address
        posted.telegram_posted_items = crm_order_telegram_items(posted)
        posted.save(
            update_fields=[
                "telegram_message_id",
                "telegram_payload_hash",
                "telegram_posted_date",
                "telegram_posted_time_start",
                "telegram_posted_time_end",
                "telegram_posted_delivery_address",
                "telegram_posted_items",
            ]
        )
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Rustaveli"
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
        cached = ResolvedYandexAddress.objects.get(address="Rustaveli 1")
        self.assertEqual(cached.yandex_url, "https://yandex.com/maps/?text=Rustaveli")
        self.assertEqual([c["method"] for c in self.calls], ["editMessageText"])
        self.assertIn(
            '<a href="https://yandex.com/maps/?text=Rustaveli">Rustaveli 1</a>',
            self.calls[0]["payload"]["text"],
        )
        self.calls.clear()
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_command_skips_cached_address(self):
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        self._create_order(delta=timedelta(hours=2))
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()

    def test_command_does_not_resolve_pickup_empty_deleted_or_outside_window(self):
        self._create_order(
            delta=timedelta(hours=2),
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            delivery_address="Pickup Street",
        )
        self._create_order(delta=timedelta(hours=2), delivery_address="")
        self._create_order(delta=timedelta(hours=2), deleted=True, delivery_address="Deleted Street")
        self._create_order(delta=timedelta(days=-8), delivery_address="Old Street")
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()

    def test_command_unpublished_send_includes_yandex_link(self):
        self._create_order(delta=timedelta(hours=2))
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Rustaveli"
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
        self.assertEqual(self.calls[0]["method"], "sendMessage")
        self.assertIn(
            '<a href="https://yandex.com/maps/?text=Rustaveli">Rustaveli 1</a>',
            self.calls[0]["payload"]["text"],
        )

    def test_command_resolve_failure_increments_and_stops_after_three(self):
        order = self._create_order(delta=timedelta(hours=2))
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.side_effect = RuntimeError("down")
            call_command("sync_crm_orders_to_telegram")
        failure = YandexAddressResolveFailure.objects.get(address="Rustaveli 1")
        self.assertEqual(failure.failure_count, 1)
        order.refresh_from_db()
        self.assertIsNotNone(order.telegram_message_id)
        for expected in (2, 3):
            with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
                openai_cls.return_value.responses.create.side_effect = RuntimeError("down")
                call_command("sync_crm_orders_to_telegram")
            failure.refresh_from_db()
            self.assertEqual(failure.failure_count, expected)
        self.calls.clear()
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_command_one_address_fails_other_resolves(self):
        self._create_order(delta=timedelta(hours=2), delivery_address="Bad Addr")
        self._create_order(delta=timedelta(hours=3), delivery_address="Good Addr")

        def fake_create(*, model, instructions, tools, input):
            if input == "Bad Addr":
                raise RuntimeError("down")
            fake_response = MagicMock()
            fake_response.output_text = "https://yandex.com/maps/?text=Good"
            return fake_response

        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.side_effect = fake_create
            call_command("sync_crm_orders_to_telegram")
        self.assertEqual(
            YandexAddressResolveFailure.objects.get(address="Bad Addr").failure_count,
            1,
        )
        cached = ResolvedYandexAddress.objects.get(address="Good Addr")
        self.assertEqual(cached.yandex_url, "https://yandex.com/maps/?text=Good")

    def test_command_success_deletes_failure_row(self):
        YandexAddressResolveFailure.objects.create(address="Rustaveli 1", failure_count=2)
        self._create_order(delta=timedelta(hours=2))
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Rustaveli"
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
        self.assertFalse(YandexAddressResolveFailure.objects.filter(address="Rustaveli 1").exists())

    def test_struck_out_address_stays_blocked_for_api(self):
        YandexAddressResolveFailure.objects.create(address="Rustaveli 1", failure_count=3)
        self._create_order(delta=timedelta(hours=2))
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()
        user = User.objects.create_user(username="worker", password="password")
        grant(user, "view_orders")
        client = APIClient()
        client.force_authenticate(user=user)
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            with self.assertRaises(ValueError):
                client.post(
                    "/api/crm/resolve-yandex-address/",
                    {"address": "Rustaveli 1"},
                    format="json",
                )
            openai_cls.assert_not_called()
        self.assertFalse(ResolvedYandexAddress.objects.filter(address="Rustaveli 1").exists())

    def test_command_non_url_output_blocks_address_after_first_call(self):
        self._create_order(delta=timedelta(hours=2))
        fake_response = MagicMock()
        fake_response.output_text = "Не удалось открыть ссылку Apple Maps."
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
            self.assertEqual(openai_cls.return_value.responses.create.call_count, 1)
        failure = YandexAddressResolveFailure.objects.get(address="Rustaveli 1")
        self.assertEqual(failure.failure_count, 3)
        self.assertFalse(ResolvedYandexAddress.objects.filter(address="Rustaveli 1").exists())
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()

    def test_command_resolves_google_after_yandex(self):
        self._create_order(delta=timedelta(hours=2))
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Rustaveli"
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            openai_cls.return_value.responses.create.return_value = fake_response
            call_command("sync_crm_orders_to_telegram")
        cached = ResolvedGoogleAddress.objects.get(address="Rustaveli 1")
        self.assertEqual(
            cached.google_url,
            "https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )
        self.google_get.assert_called()
        self.assertIn(
            '<a href="https://yandex.com/maps/?text=Rustaveli">Rustaveli 1</a>',
            self.calls[0]["payload"]["text"],
        )
        self.assertNotIn("google.com/maps", self.calls[0]["payload"]["text"])

    def test_command_skips_cached_google_address(self):
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        ResolvedGoogleAddress.objects.create(
            address="Rustaveli 1",
            google_url="https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )
        self._create_order(delta=timedelta(hours=2))
        with patch("tortobaza.ai_budget.OpenAI") as openai_cls:
            call_command("sync_crm_orders_to_telegram")
            openai_cls.assert_not_called()
        self.google_get.assert_not_called()

    def test_command_google_resolve_failure_increments_and_stops_after_three(self):
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 1",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        self._create_order(delta=timedelta(hours=2))
        self.google_get.side_effect = RuntimeError("down")
        call_command("sync_crm_orders_to_telegram")
        failure = GoogleAddressResolveFailure.objects.get(address="Rustaveli 1")
        self.assertEqual(failure.failure_count, 1)
        for expected in (2, 3):
            call_command("sync_crm_orders_to_telegram")
            failure.refresh_from_db()
            self.assertEqual(failure.failure_count, expected)
        self.google_get.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.google_get.assert_not_called()

    def _cache_resolved_address(self, address: str) -> None:
        ResolvedYandexAddress.objects.create(
            address=address,
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        ResolvedGoogleAddress.objects.create(
            address=address,
            google_url="https://www.google.com/maps/search/?api=1&query=41.623987,41.645449",
        )

    def test_html_route_line_only_when_distance_and_duration_are_set(self):
        order = self._create_order(delta=timedelta(hours=2))
        text = build_crm_order_telegram_html(order)
        self.assertNotIn("В пути", text)
        order.delivery_distance_meters = 4200
        order.delivery_duration_seconds = None
        self.assertNotIn("В пути", build_crm_order_telegram_html(order))
        order.delivery_duration_seconds = 165
        self.assertIn("<b>В пути:</b> 4.2 км, 3 мин", build_crm_order_telegram_html(order))
        order.delivery_distance_meters = 2000
        order.delivery_duration_seconds = 120
        self.assertIn("<b>В пути:</b> 2 км, 2 мин", build_crm_order_telegram_html(order))
        order.delivery_distance_meters = 800
        order.delivery_duration_seconds = 20
        self.assertIn("<b>В пути:</b> 800 м, 1 мин", build_crm_order_telegram_html(order))

    def test_command_computes_route_once_after_google_address(self):
        self._cache_resolved_address("Rustaveli 1")
        order = self._create_order(delta=timedelta(hours=2))
        call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        self.assertEqual(order.delivery_duration_seconds, 165)
        self.assertIsNotNone(order.delivery_route_computed_at)
        body = self.routes_post.call_args.kwargs["json"]
        self.assertEqual(body["travelMode"], "DRIVE")
        self.assertEqual(body["routingPreference"], "TRAFFIC_AWARE_OPTIMAL")
        self.assertEqual(body["departureTime"], crm_order_slot_datetime(order).isoformat())
        origin = body["origins"][0]["waypoint"]["location"]["latLng"]
        self.assertEqual(origin["latitude"], SWEET_CHILL_COORDS[0])
        self.assertEqual(origin["longitude"], SWEET_CHILL_COORDS[1])
        destination = body["destinations"][0]["waypoint"]["location"]["latLng"]
        self.assertEqual(destination["latitude"], 41.623987)
        self.assertEqual(destination["longitude"], 41.645449)
        self.assertIn("<b>В пути:</b> 4.2 км, 3 мин", self.calls[0]["payload"]["text"])
        self.routes_post.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_not_called()

    def test_command_refreshes_route_once_within_the_last_hour(self):
        self._cache_resolved_address("Rustaveli 1")
        order = self._create_order(delta=timedelta(hours=3))
        call_command("sync_crm_orders_to_telegram")
        self.assertEqual(self.routes_post.call_count, 1)
        order.refresh_from_db()
        slot = crm_order_slot_datetime(order)
        refresh_now = slot - timedelta(minutes=30)
        self.routes_post.reset_mock()
        with patch(
            "crm.management.commands.sync_crm_orders_to_telegram.timezone.now",
            return_value=refresh_now,
        ):
            call_command("sync_crm_orders_to_telegram")
            self.assertEqual(self.routes_post.call_count, 1)
            call_command("sync_crm_orders_to_telegram")
            self.assertEqual(self.routes_post.call_count, 1)

    def _prep_shift_notices(self) -> list[dict]:
        return [
            call
            for call in self.calls
            if call["payload"] is not None
            and call["method"] == "sendMessage"
            and "изменилось" in call["payload"]["text"]
        ]

    def _set_route(self, seconds: int, meters: int) -> None:
        self.routes_post.return_value.json.return_value = [
            {
                "condition": "ROUTE_EXISTS",
                "distanceMeters": meters,
                "duration": f"{seconds}s",
            }
        ]

    def test_refresh_keeps_duration_when_prep_moves_under_ten_minutes(self):
        self._cache_resolved_address("Rustaveli 1")
        self._set_route(20 * 60, 4200)
        order = self._create_order(delta=timedelta(hours=3))
        call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_duration_seconds, 20 * 60)
        self.assertFalse(self._prep_shift_notices())
        slot = crm_order_slot_datetime(order)
        refresh_now = slot - timedelta(minutes=30)
        self.calls.clear()
        self._set_route(24 * 60, 5000)
        with patch(
            "crm.management.commands.sync_crm_orders_to_telegram.timezone.now",
            return_value=refresh_now,
        ):
            call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        self.assertEqual(order.delivery_duration_seconds, 20 * 60)
        self.assertEqual(order.delivery_route_computed_at, refresh_now)
        self.assertFalse(self._prep_shift_notices())

    def test_refresh_shifts_prep_and_notifies_when_lead_grows_by_ten_minutes(self):
        self._cache_resolved_address("Rustaveli 1")
        self._set_route(20 * 60, 4200)
        order = self._create_order(delta=timedelta(hours=3))
        call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_duration_seconds, 20 * 60)
        self.assertFalse(self._prep_shift_notices())
        slot = crm_order_slot_datetime(order)
        refresh_now = slot - timedelta(minutes=30)
        self.calls.clear()
        self._set_route(28 * 60, 5000)
        with patch(
            "crm.management.commands.sync_crm_orders_to_telegram.timezone.now",
            return_value=refresh_now,
        ):
            call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 5000)
        self.assertEqual(order.delivery_duration_seconds, 28 * 60)
        clock = (slot - timedelta(minutes=50)).strftime("%H:%M")
        notices = self._prep_shift_notices()
        self.assertEqual(len(notices), 1)
        payload = notices[0]["payload"]
        self.assertEqual(notices[0]["chat_id"], "crm-chat")
        self.assertEqual(
            payload["text"],
            (
                f"Время готовности заказа #{order.pk} изменилось, "
                f"стало на 10 минут раньше ({clock})\n"
                f'<a href="https://t.me/c/crm-chat/{order.telegram_message_id}">'
                "исходное сообщение</a>"
            ),
        )
        self.assertEqual(payload["reply_to_message_id"], order.telegram_message_id)
        self.assertEqual(payload["parse_mode"], "HTML")

    def test_address_change_clears_route_and_sync_recomputes(self):
        self._cache_resolved_address("Rustaveli 1")
        self._cache_resolved_address("Gorgiladze 15")
        order = self._create_order(delta=timedelta(hours=2))
        call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        DeliveryRouteResolveFailure.objects.create(order=order, failure_count=3)
        order.delivery_address = "Gorgiladze 15"
        order.save(update_fields=["delivery_address", "updated_at"])
        order.refresh_from_db()
        self.assertIsNone(order.delivery_distance_meters)
        self.assertIsNone(order.delivery_duration_seconds)
        self.assertIsNone(order.delivery_route_computed_at)
        self.assertFalse(DeliveryRouteResolveFailure.objects.filter(order=order).exists())
        self.routes_post.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_called_once()
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        self.assertEqual(order.delivery_duration_seconds, 165)

    def test_command_skips_route_without_a_future_delivery_slot(self):
        self._cache_resolved_address("Rustaveli 1")
        self._cache_resolved_address("самовывоз")
        self._cache_resolved_address("Pickup Street")
        now_tb = timezone.now().astimezone(_TB)
        self._create_order(
            delta=timedelta(hours=2),
            fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
            delivery_address="Pickup Street",
        )
        self._create_order(delta=timedelta(hours=2), delivery_address="самовывоз")
        self._create_order(
            delta=timedelta(0),
            date=now_tb.date() - timedelta(days=1),
            time_start=time(12, 0),
        )
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_not_called()

    def test_command_computes_route_once_when_delivery_time_is_unknown(self):
        self._cache_resolved_address("Rustaveli 1")
        frozen = timezone.now()
        order = self._create_order(delta=timedelta(hours=2), time_start=None)
        with patch(
            "crm.management.commands.sync_crm_orders_to_telegram.timezone.now",
            return_value=frozen,
        ):
            call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        self.assertEqual(order.delivery_duration_seconds, 165)
        self.assertIsNotNone(order.delivery_route_computed_at)
        body = self.routes_post.call_args.kwargs["json"]
        self.assertEqual(
            body["departureTime"],
            (frozen.astimezone(_TB) + timedelta(minutes=1)).isoformat(),
        )
        self.routes_post.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_not_called()

    def test_command_computes_route_once_when_order_is_when_ready(self):
        self._cache_resolved_address("Rustaveli 1")
        frozen = timezone.now()
        order = self._create_order(
            delta=timedelta(hours=2),
            time_start=None,
            when_ready=True,
        )
        with patch(
            "crm.management.commands.sync_crm_orders_to_telegram.timezone.now",
            return_value=frozen,
        ):
            call_command("sync_crm_orders_to_telegram")
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)
        self.assertEqual(order.delivery_duration_seconds, 165)
        body = self.routes_post.call_args.kwargs["json"]
        self.assertEqual(
            body["departureTime"],
            (frozen.astimezone(_TB) + timedelta(minutes=1)).isoformat(),
        )
        self.routes_post.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_not_called()

    def test_command_route_failure_stops_after_three(self):
        self._cache_resolved_address("Rustaveli 1")
        order = self._create_order(delta=timedelta(hours=2))
        self.routes_post.side_effect = RuntimeError("down")
        call_command("sync_crm_orders_to_telegram")
        failure = DeliveryRouteResolveFailure.objects.get(order=order)
        self.assertEqual(failure.failure_count, 1)
        for expected in (2, 3):
            call_command("sync_crm_orders_to_telegram")
            failure.refresh_from_db()
            self.assertEqual(failure.failure_count, expected)
        self.routes_post.reset_mock()
        call_command("sync_crm_orders_to_telegram")
        self.routes_post.assert_not_called()

    def test_command_route_success_deletes_failure_row(self):
        self._cache_resolved_address("Rustaveli 1")
        order = self._create_order(delta=timedelta(hours=2))
        DeliveryRouteResolveFailure.objects.create(order=order, failure_count=2)
        call_command("sync_crm_orders_to_telegram")
        self.assertFalse(DeliveryRouteResolveFailure.objects.filter(order=order).exists())
        order.refresh_from_db()
        self.assertEqual(order.delivery_distance_meters, 4200)

    def test_connect_timeout_retries_then_raises(self):
        with patch("crm.telegram.requests.post", side_effect=requests.ConnectTimeout()) as posted:
            with self.assertRaises(requests.ConnectTimeout):
                _telegram_post("sendMessage", 5, {"chat_id": "1", "text": "hi"}, None, None)
        self.assertEqual(posted.call_count, 3)
        self.assertEqual(posted.call_args_list[0].kwargs["timeout"], (3, 5))
        self.assertEqual(posted.call_args_list[1].kwargs["timeout"], (3, 5))
        self.assertEqual(posted.call_args_list[2].kwargs["timeout"], (3, 30))

    def test_read_timeout_retries_once_with_long_read(self):
        with patch("crm.telegram.requests.post", side_effect=requests.ReadTimeout()) as posted:
            with self.assertRaises(requests.ReadTimeout):
                _telegram_post(
                    "sendPhoto",
                    15,
                    None,
                    {"chat_id": "1"},
                    [("photo", ("a.jpg", b"x"))],
                )
        self.assertEqual(posted.call_count, 2)
        self.assertEqual(posted.call_args_list[0].kwargs["timeout"], (3, 15))
        self.assertEqual(posted.call_args_list[1].kwargs["timeout"], (3, 30))

    def test_connection_error_retries_then_raises(self):
        error = requests.ConnectionError(
            ("Connection aborted.", TimeoutError("The write operation timed out"))
        )
        with patch("crm.telegram.requests.post", side_effect=error) as posted:
            with self.assertRaises(requests.ConnectionError):
                _telegram_post(
                    "sendMediaGroup",
                    15,
                    None,
                    {"chat_id": "1"},
                    [("file0", ("a.jpg", b"x"))],
                )
        self.assertEqual(posted.call_count, 3)
        self.assertEqual(posted.call_args_list[0].kwargs["timeout"], (3, 15))
        self.assertEqual(posted.call_args_list[1].kwargs["timeout"], (3, 15))
        self.assertEqual(posted.call_args_list[2].kwargs["timeout"], (3, 30))

    def test_connection_error_retries_then_succeeds(self):
        response = MagicMock()
        response.status_code = 200
        error = requests.ConnectionError(
            ("Connection aborted.", TimeoutError("The write operation timed out"))
        )
        with patch(
            "crm.telegram.requests.post",
            side_effect=[error, response],
        ) as posted:
            result = _telegram_post(
                "sendMediaGroup",
                15,
                None,
                {"chat_id": "1"},
                [("file0", ("a.jpg", b"x"))],
            )
        self.assertIs(result, response)
        self.assertEqual(posted.call_count, 2)
        self.assertEqual(posted.call_args_list[0].kwargs["timeout"], (3, 15))
        self.assertEqual(posted.call_args_list[1].kwargs["timeout"], (3, 15))

    def test_ready_photos_skip_when_chat_missing(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("ready.jpg"), position=0)
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertFalse(order.ready_photos_posted)

    @override_settings(TELEGRAM_READY_CAKES_CHAT_ID="ready-chat")
    def test_ready_photos_post_once_with_caption(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderItem.objects.create(
            order=order,
            tech_card=TechCard.objects.create(name="Медовик", kind=TechCard.KIND_PIECE, basis_quantity=1),
            quantity=1,
            weight_kg=Decimal("1.500"),
            position=0,
        )
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("ready.jpg"), position=0)
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "sendPhoto")
        self.assertEqual(self.calls[0]["chat_id"], "ready-chat")
        self.assertEqual(self.calls[0]["timeout"], (3, 15))
        self.assertEqual(self.calls[0]["parse_mode"], "HTML")
        label = f"#{order.id} · {order.date.strftime('%d.%m.%Y')}"
        href = f"https://sweet-chill.ge/ru/crm?date={order.date.isoformat()}&amp;order={order.id}"
        self.assertIn(f'<a href="{href}">{label}</a>', self.calls[0]["caption"])
        self.assertIn("🟡 ожидает одобрения", self.calls[0]["caption"])
        self.assertIn("Медовик", self.calls[0]["caption"])
        self.assertIn("1.5 кг", self.calls[0]["caption"])
        order.refresh_from_db()
        self.assertTrue(order.ready_photos_posted)
        self.assertIsNotNone(order.ready_photos_message_id)
        self.assertFalse(order.ready_photos_approved)
        self.calls.clear()
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])

    @override_settings(TELEGRAM_READY_CAKES_CHAT_ID="ready-chat")
    def test_ready_photos_group_and_fallback_caption(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("a.jpg"), position=0)
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("b.jpg"), position=1)
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls[0]["method"], "sendMediaGroup")
        self.assertEqual(self.calls[0]["chat_id"], "ready-chat")
        self.assertEqual(self.calls[0]["parse_mode"], "HTML")
        label = f"#{order.id} · {order.date.strftime('%d.%m.%Y')}"
        href = f"https://sweet-chill.ge/ru/crm?date={order.date.isoformat()}&amp;order={order.id}"
        self.assertIn(f'<a href="{href}">{label}</a>', self.calls[0]["caption"])
        self.assertIn("🟡 ожидает одобрения", self.calls[0]["caption"])
        self.assertIn("Vanilla", self.calls[0]["caption"])
        self.assertIn("2kg", self.calls[0]["caption"])

    @override_settings(TELEGRAM_READY_CAKES_CHAT_ID="ready-chat")
    def test_ready_photos_without_images_does_not_post(self):
        order = self._create_order(delta=timedelta(hours=2))
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertFalse(order.ready_photos_posted)

    @override_settings(TELEGRAM_READY_CAKES_CHAT_ID="ready-chat")
    def test_ready_photos_caption_updates_when_approved(self):
        order = self._create_order(delta=timedelta(hours=2))
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("ready.jpg"), position=0)
        sync_ready_photos_to_telegram(order.id)
        order.refresh_from_db()
        message_id = order.ready_photos_message_id
        label = f"#{order.id} · {order.date.strftime('%d.%m.%Y')}"
        href = f"https://sweet-chill.ge/ru/crm?date={order.date.isoformat()}&amp;order={order.id}"
        link = f'<a href="{href}">{label}</a>'
        self.calls.clear()
        order.status = CrmOrder.STATUS_CLIENT_APPROVED
        order.save(update_fields=["status"])
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "editMessageCaption")
        self.assertEqual(self.calls[0]["payload"]["chat_id"], "ready-chat")
        self.assertEqual(self.calls[0]["payload"]["message_id"], message_id)
        self.assertEqual(self.calls[0]["payload"]["parse_mode"], "HTML")
        self.assertIn(link, self.calls[0]["payload"]["caption"])
        self.assertIn("✅ одобрен", self.calls[0]["payload"]["caption"])
        self.assertNotIn("ожидает одобрения", self.calls[0]["payload"]["caption"])
        order.refresh_from_db()
        self.assertTrue(order.ready_photos_approved)
        self.calls.clear()
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])
        order.status = CrmOrder.STATUS_IN_DELIVERY
        order.save(update_fields=["status"])
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])
        order.refresh_from_db()
        self.assertTrue(order.ready_photos_approved)

    @override_settings(TELEGRAM_READY_CAKES_CHAT_ID="ready-chat")
    def test_ready_photos_caption_updates_when_eaten_by_opossums(self):
        order = self._create_order(delta=timedelta(hours=2), status=CrmOrder.STATUS_READY)
        CrmOrderReadyImage.objects.create(order=order, image=_jpeg("ready.jpg"), position=0)
        sync_ready_photos_to_telegram(order.id)
        order.refresh_from_db()
        message_id = order.ready_photos_message_id
        self.calls.clear()
        order.status = CrmOrder.STATUS_EATEN_BY_OPOSSUMS
        order.save(update_fields=["status"])
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["method"], "editMessageCaption")
        self.assertEqual(self.calls[0]["payload"]["chat_id"], "ready-chat")
        self.assertEqual(self.calls[0]["payload"]["message_id"], message_id)
        self.assertIn("🟣 поедается опоссумом", self.calls[0]["payload"]["caption"])
        self.assertNotIn("ожидает одобрения", self.calls[0]["payload"]["caption"])
        self.assertNotIn("✅ одобрен", self.calls[0]["payload"]["caption"])
        self.calls.clear()
        sync_ready_photos_to_telegram(order.id)
        self.assertEqual(self.calls, [])
