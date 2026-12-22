from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.history import record_crm_order_event, snapshot_crm_order
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderItem, CrmOrderReview, CrmOrderSms
from crm.review_sms import send_due_review_sms
from menu.models import TechCard, TechCardCategory

_TB = ZoneInfo("Asia/Tbilisi")


def _at(hour: int, minute: int = 0, day: int = 22) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=_TB)


@override_settings(SITE_URL="https://sweet-chill.ge")
class ReviewSmsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker", password="password")
        self.cakes = TechCardCategory.objects.create(
            name="Торты",
            review_kind=TechCardCategory.REVIEW_KIND_CAKE,
        )
        self.pies = TechCardCategory.objects.create(
            name="Пироги",
            review_kind=TechCardCategory.REVIEW_KIND_PIE,
        )
        self.desserts = TechCardCategory.objects.create(
            name="Картошка",
            review_kind=TechCardCategory.REVIEW_KIND_DESSERT,
        )
        self.other = TechCardCategory.objects.create(name="Упаковка")
        self.cake = TechCard.objects.create(
            name="Торт 1,5 кг",
            kind=TechCard.KIND_PIECE,
            basis_quantity=1,
            category=self.cakes,
        )
        self.pie = TechCard.objects.create(
            name="Пирог с вишней",
            kind=TechCard.KIND_PIECE,
            basis_quantity=1,
            category=self.pies,
        )
        self.dessert = TechCard.objects.create(
            name="Картошка Медовик",
            kind=TechCard.KIND_PIECE,
            basis_quantity=1,
            category=self.desserts,
        )
        self.pack = TechCard.objects.create(
            name="Коробка",
            kind=TechCard.KIND_PIECE,
            basis_quantity=1,
            category=self.other,
        )

    def _order(self, **overrides) -> CrmOrder:
        fields = {
            "date": _at(12).date(),
            "contact": "+995599875273",
            "nickname": "",
            "delivery_address": "Rustaveli 12",
            "fulfillment_type": CrmOrder.FULFILLMENT_DELIVERY,
            "cake_price": Decimal("80.00"),
            "status": CrmOrder.STATUS_IN_DELIVERY,
        }
        fields.update(overrides)
        return CrmOrder.objects.create(**fields)

    def _deliver(self, order: CrmOrder, when: datetime) -> None:
        before = snapshot_crm_order(order)
        order.status = CrmOrder.STATUS_DELIVERED
        order.save(update_fields=["status", "updated_at"])
        event = record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.user,
            before,
        )
        CrmOrderEvent.objects.filter(pk=event.pk).update(created_at=when)

    def _item(self, order: CrmOrder, tech_card: TechCard) -> None:
        CrmOrderItem.objects.create(order=order, tech_card=tech_card, quantity=1)

    def _send(self, now: datetime):
        with patch("crm.review_sms.send_sms", return_value="ok") as send_sms:
            send_due_review_sms(now)
            return send_sms

    def test_before_1600_sends_same_day_at_1900(self):
        order = self._order()
        self._item(order, self.cake)
        self._deliver(order, _at(15, 59))
        send_sms = self._send(_at(19, 0))
        send_sms.assert_called_once_with(
            "599875273",
            f"Здравствуйте! Как вам торт? Оцените заказ: https://sweet-chill.ge/r/{order.review_token}",
        )
        sms = CrmOrderSms.objects.get(order=order)
        self.assertTrue(sms.review_requested)
        self.assertEqual(sms.destination, "599875273")
        self.assertEqual(sms.response, "ok")
        self.assertIsNone(sms.sent_by)

    def test_at_1600_sends_next_day_at_noon(self):
        order = self._order()
        self._deliver(order, _at(16, 0))
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)
        send_sms = self._send(_at(12, 0, day=23))
        send_sms.assert_called_once()
        self.assertEqual(CrmOrderSms.objects.filter(order=order, review_requested=True).count(), 1)

    def test_gift_sends_next_day_at_noon(self):
        order = self._order(is_gift=True, nickname="+995555111222")
        self._deliver(order, _at(11, 0))
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)
        send_sms = self._send(_at(12, 10, day=23))
        send_sms.assert_called_once_with(
            "555111222",
            f"Здравствуйте! Оцените заказ: https://sweet-chill.ge/r/{order.review_token}",
        )

    def test_pickup_uses_same_schedule(self):
        order = self._order(fulfillment_type=CrmOrder.FULFILLMENT_PICKUP, delivery_address="")
        self._deliver(order, _at(14, 0))
        send_sms = self._send(_at(19, 5))
        send_sms.assert_called_once()

    def test_sends_to_sender_when_present(self):
        order = self._order(nickname="+995555111222")
        self._deliver(order, _at(14, 0))
        send_sms = self._send(_at(19, 0))
        send_sms.assert_called_once_with(
            "555111222",
            f"Здравствуйте! Оцените заказ: https://sweet-chill.ge/r/{order.review_token}",
        )

    def test_gift_without_sender_is_skipped(self):
        order = self._order(is_gift=True)
        self._deliver(order, _at(11, 0))
        send_sms = self._send(_at(12, 0, day=23))
        send_sms.assert_not_called()
        self.assertEqual(CrmOrderSms.objects.count(), 0)

    def test_foreign_number_is_skipped(self):
        order = self._order(contact="+79161234567")
        self._deliver(order, _at(14, 0))
        send_sms = self._send(_at(19, 0))
        send_sms.assert_not_called()

    def test_skips_before_due_and_after_window(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        self.assertEqual(self._send(_at(18, 59)).call_count, 0)
        self.assertEqual(self._send(_at(22, 0)).call_count, 0)
        self.assertEqual(CrmOrderSms.objects.count(), 0)

    def test_skips_when_review_exists(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        CrmOrderReview.objects.create(order=order, rating=5, text="")
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)

    def test_skips_deleted_order(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        order.deleted = True
        order.save(update_fields=["deleted", "updated_at"])
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)

    def test_skips_when_status_is_not_delivered(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        order.status = CrmOrder.STATUS_IN_DELIVERY
        order.save(update_fields=["status", "updated_at"])
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)

    def test_skips_problem_order(self):
        order = self._order(is_problem=True)
        self._deliver(order, _at(14, 0))
        self.assertEqual(self._send(_at(19, 0)).call_count, 0)

    def test_skips_when_problem_cleared_after_due(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        before = snapshot_crm_order(order)
        order.is_problem = True
        order.save(update_fields=["is_problem", "updated_at"])
        marked = record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.user,
            before,
        )
        CrmOrderEvent.objects.filter(pk=marked.pk).update(created_at=_at(19, 10))
        before = snapshot_crm_order(order)
        order.is_problem = False
        order.save(update_fields=["is_problem", "updated_at"])
        cleared = record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.user,
            before,
        )
        CrmOrderEvent.objects.filter(pk=cleared.pk).update(created_at=_at(19, 20))
        self.assertEqual(self._send(_at(19, 30)).call_count, 0)

    def test_sends_when_problem_cleared_before_due(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        before = snapshot_crm_order(order)
        order.is_problem = True
        order.save(update_fields=["is_problem", "updated_at"])
        marked = record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.user,
            before,
        )
        CrmOrderEvent.objects.filter(pk=marked.pk).update(created_at=_at(18, 0))
        before = snapshot_crm_order(order)
        order.is_problem = False
        order.save(update_fields=["is_problem", "updated_at"])
        cleared = record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.user,
            before,
        )
        CrmOrderEvent.objects.filter(pk=cleared.pk).update(created_at=_at(18, 30))
        self.assertEqual(self._send(_at(19, 0)).call_count, 1)

    def test_second_run_does_not_resend(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        self.assertEqual(self._send(_at(19, 0)).call_count, 1)
        self.assertEqual(self._send(_at(19, 10)).call_count, 0)
        self.assertEqual(CrmOrderSms.objects.filter(order=order).count(), 1)

    def test_failed_send_keeps_reservation(self):
        order = self._order()
        self._deliver(order, _at(14, 0))
        with patch("crm.review_sms.send_sms", side_effect=RuntimeError("gateway down")):
            with self.assertRaises(RuntimeError):
                send_due_review_sms(_at(19, 0))
        sms = CrmOrderSms.objects.get(order=order)
        self.assertTrue(sms.review_requested)
        self.assertEqual(sms.response, "")
        self.assertEqual(self._send(_at(19, 10)).call_count, 0)

    def test_pie_and_dessert_and_mixed_priority(self):
        pie_order = self._order()
        self._item(pie_order, self.pie)
        self._deliver(pie_order, _at(14, 0))
        dessert_order = self._order(contact="+995599000002")
        self._item(dessert_order, self.dessert)
        self._deliver(dessert_order, _at(14, 0))
        mixed = self._order(contact="+995599000003")
        self._item(mixed, self.dessert)
        self._item(mixed, self.pie)
        self._item(mixed, self.cake)
        self._deliver(mixed, _at(14, 0))
        other = self._order(contact="+995599000004")
        self._item(other, self.pack)
        self._deliver(other, _at(14, 0))
        send_sms = self._send(_at(19, 0))
        contents = {call.args[0]: call.args[1] for call in send_sms.call_args_list}
        self.assertEqual(
            contents["599875273"],
            f"Здравствуйте! Как вам пирог? Оцените заказ: https://sweet-chill.ge/r/{pie_order.review_token}",
        )
        self.assertEqual(
            contents["599000002"],
            f"Здравствуйте! Как вам десерт? Оцените заказ: https://sweet-chill.ge/r/{dessert_order.review_token}",
        )
        self.assertEqual(
            contents["599000003"],
            f"Здравствуйте! Как вам торт? Оцените заказ: https://sweet-chill.ge/r/{mixed.review_token}",
        )
        self.assertEqual(
            contents["599000004"],
            f"Здравствуйте! Оцените заказ: https://sweet-chill.ge/r/{other.review_token}",
        )


class ProblemOrderApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user(username="viewer", password="password")
        self.editor = User.objects.create_user(username="editor", password="password")
        grant(self.viewer, "view_orders")
        grant(self.editor, "view_orders", "edit_orders")
        self.order = CrmOrder.objects.create(
            date=_at(12).date(),
            contact="+995599875273",
            cake_price=Decimal("80.00"),
            status=CrmOrder.STATUS_DELIVERED,
        )

    def test_editor_sets_and_clears_problem_and_history_records_it(self):
        self.client.force_authenticate(user=self.editor)
        marked = self.client.patch(
            f"/api/crm/orders/{self.order.pk}/",
            {"is_problem": True},
            format="json",
        )
        self.assertEqual(marked.status_code, 200)
        self.assertTrue(marked.json()["is_problem"])
        event = CrmOrderEvent.objects.get(order=self.order)
        self.assertEqual(event.actor, self.editor)
        self.assertEqual(event.changes["is_problem"], {"old": False, "new": True})
        cleared = self.client.patch(
            f"/api/crm/orders/{self.order.pk}/",
            {"is_problem": False},
            format="json",
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(cleared.json()["is_problem"])
        events = list(CrmOrderEvent.objects.filter(order=self.order).order_by("id"))
        self.assertEqual(events[1].changes["is_problem"], {"old": True, "new": False})

    def test_viewer_cannot_set_problem(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.patch(
            f"/api/crm/orders/{self.order.pk}/",
            {"is_problem": True},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.assertFalse(self.order.is_problem)
