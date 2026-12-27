from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderReview, CrmOrderSms
from crm.views import CLIENTS_PAGE_SIZE

_TB = ZoneInfo("Asia/Tbilisi")


def _order(
    *,
    day: date,
    contact: str,
    nickname: str = "",
    deleted: bool = False,
) -> CrmOrder:
    return CrmOrder.objects.create(
        date=day,
        contact=contact,
        nickname=nickname,
        fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
        weight="1kg",
        filling="Vanilla",
        cake_price=Decimal("80.00"),
        delivery_price=Decimal("0.00"),
        prepayment=Decimal("0.00"),
        is_paid=False,
        payment_type=CrmOrder.PAYMENT_CASH,
        deleted=deleted,
    )


def _sms(
    order: CrmOrder,
    *,
    created_at: datetime,
    review_requested: bool,
    destination: str = "+995555111222",
    content: str = "Please leave a review",
) -> CrmOrderSms:
    return CrmOrderSms.objects.create(
        order=order,
        destination=destination,
        content=content,
        response="",
        review_requested=review_requested,
        created_at=created_at,
    )


def _delivered(order: CrmOrder, created_at: datetime) -> CrmOrderEvent:
    return CrmOrderEvent.objects.create(
        order=order,
        action=CrmOrderEvent.ACTION_UPDATED,
        source=CrmOrderEvent.SOURCE_CRM,
        created_at=created_at,
        changes={"status": {"old": CrmOrder.STATUS_IN_DELIVERY, "new": CrmOrder.STATUS_DELIVERED}},
    )


class CrmClientReviewsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user(username="reviews-view", password="password")
        self.stranger = User.objects.create_user(username="reviews-none", password="password")
        grant(self.viewer, "view_clients")

    def test_forbidden_without_permission(self):
        self.client.force_authenticate(user=self.stranger)
        reviews = self.client.get("/api/crm/clients/reviews/")
        sms = self.client.get("/api/crm/clients/review-sms/")
        self.assertEqual(reviews.status_code, 403)
        self.assertEqual(sms.status_code, 403)

    def test_reviews_newest_first_and_pagination(self):
        first = _order(day=date(2026, 8, 1), contact="Anna Petrova +995555111222", nickname="anny")
        second = _order(day=date(2026, 8, 2), contact="Boris Ivanov +995555333444", nickname="borya")
        older = CrmOrderReview.objects.create(order=first, rating=4, text="Good")
        newer = CrmOrderReview.objects.create(order=second, rating=5, text="Great")
        CrmOrderReview.objects.filter(pk=older.pk).update(
            created_at=datetime(2026, 8, 3, 10, 0, tzinfo=_TB),
        )
        CrmOrderReview.objects.filter(pk=newer.pk).update(
            created_at=datetime(2026, 8, 4, 10, 0, tzinfo=_TB),
        )
        delivered_at = datetime(2026, 8, 2, 14, 30, tzinfo=_TB)
        sent_at = datetime(2026, 8, 2, 19, 0, tzinfo=_TB)
        _delivered(second, delivered_at)
        _sms(second, created_at=sent_at, review_requested=True)
        _sms(second, created_at=sent_at + timedelta(hours=1), review_requested=False)
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get("/api/crm/clients/reviews/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["page"], 1)
        self.assertEqual(payload["pages"], 1)
        self.assertEqual([row["id"] for row in payload["results"]], [newer.id, older.id])
        self.assertEqual(payload["results"][0]["rating"], 5)
        self.assertEqual(payload["results"][0]["text"], "Great")
        self.assertEqual(payload["results"][0]["order_id"], second.id)
        self.assertEqual(payload["results"][0]["order_date"], "2026-08-02")
        self.assertEqual(payload["results"][0]["client_id"], second.client_id)
        self.assertEqual(payload["results"][0]["client_name"], "Boris Ivanov")
        self.assertEqual(payload["results"][0]["contact"], "Boris Ivanov +995555333444")
        self.assertEqual(payload["results"][0]["nickname"], "borya")
        self.assertEqual(datetime.fromisoformat(payload["results"][0]["delivered_at"]), delivered_at)
        self.assertEqual(datetime.fromisoformat(payload["results"][0]["sms_sent_at"]), sent_at)
        self.assertIsNone(payload["results"][1]["delivered_at"])
        self.assertIsNone(payload["results"][1]["sms_sent_at"])
        for index in range(CLIENTS_PAGE_SIZE):
            order = _order(day=date(2026, 9, 1), contact=f"Guest{index:03d}Name +995555{index:06d}")
            CrmOrderReview.objects.create(order=order, rating=3, text="")
        page_one = self.client.get("/api/crm/clients/reviews/")
        self.assertEqual(page_one.json()["page"], 1)
        self.assertGreater(page_one.json()["pages"], 1)
        self.assertEqual(len(page_one.json()["results"]), CLIENTS_PAGE_SIZE)
        page_two = self.client.get("/api/crm/clients/reviews/", {"page": 2})
        self.assertEqual(page_two.json()["page"], 2)
        self.assertGreater(len(page_two.json()["results"]), 0)

    def test_review_sms_without_and_with_review(self):
        without = _order(day=date(2026, 8, 10), contact="Anna Petrova +995555111222", nickname="anny")
        with_review = _order(day=date(2026, 8, 11), contact="Boris Ivanov +995555333444", nickname="borya")
        regular = _order(day=date(2026, 8, 12), contact="Clara +995555444555")
        older = _sms(
            without,
            created_at=datetime(2026, 8, 13, 12, 0, tzinfo=_TB),
            review_requested=True,
            destination="+995555111222",
            content="Review please Anna",
        )
        newer = _sms(
            with_review,
            created_at=datetime(2026, 8, 14, 12, 0, tzinfo=_TB),
            review_requested=True,
            destination="+995555333444",
            content="Review please Boris",
        )
        _sms(
            regular,
            created_at=datetime(2026, 8, 15, 12, 0, tzinfo=_TB),
            review_requested=False,
            destination="+995555444555",
            content="Your order is ready",
        )
        review = CrmOrderReview.objects.create(order=with_review, rating=5, text="Wonderful")
        delivered_at = datetime(2026, 8, 11, 15, 0, tzinfo=_TB)
        _delivered(with_review, delivered_at)
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get("/api/crm/clients/review-sms/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual([row["id"] for row in payload["results"]], [newer.id, older.id])
        self.assertEqual(payload["results"][0]["destination"], "+995555333444")
        self.assertEqual(payload["results"][0]["content"], "Review please Boris")
        self.assertEqual(payload["results"][0]["order_id"], with_review.id)
        self.assertEqual(payload["results"][0]["order_date"], "2026-08-11")
        self.assertEqual(payload["results"][0]["client_id"], with_review.client_id)
        self.assertEqual(payload["results"][0]["client_name"], "Boris Ivanov")
        self.assertEqual(payload["results"][0]["contact"], "Boris Ivanov +995555333444")
        self.assertEqual(payload["results"][0]["nickname"], "borya")
        self.assertTrue(payload["results"][0]["review_left"])
        self.assertEqual(payload["results"][0]["review"]["rating"], 5)
        self.assertEqual(payload["results"][0]["review"]["text"], "Wonderful")
        self.assertEqual(
            datetime.fromisoformat(payload["results"][0]["review"]["created_at"]),
            review.created_at,
        )
        self.assertEqual(datetime.fromisoformat(payload["results"][0]["delivered_at"]), delivered_at)
        self.assertIsNone(payload["results"][1]["delivered_at"])
        self.assertEqual(payload["results"][1]["review_left"], False)
        self.assertIsNone(payload["results"][1]["review"])
        self.assertEqual(review.order_id, with_review.id)

    def test_review_sms_pagination(self):
        start = datetime(2026, 10, 1, 12, 0, tzinfo=_TB)
        for index in range(CLIENTS_PAGE_SIZE + 1):
            order = _order(day=date(2026, 10, 1), contact=f"Sms{index:03d}Name +995555{index:06d}")
            _sms(
                order,
                created_at=start + timedelta(minutes=index),
                review_requested=True,
                destination=f"+995555{index:06d}",
            )
        self.client.force_authenticate(user=self.viewer)
        page_one = self.client.get("/api/crm/clients/review-sms/")
        self.assertEqual(page_one.status_code, 200)
        self.assertEqual(page_one.json()["page"], 1)
        self.assertGreater(page_one.json()["pages"], 1)
        self.assertEqual(len(page_one.json()["results"]), CLIENTS_PAGE_SIZE)
        page_two = self.client.get("/api/crm/clients/review-sms/", {"page": 2})
        self.assertEqual(page_two.json()["page"], 2)
        self.assertEqual(len(page_two.json()["results"]), 1)
