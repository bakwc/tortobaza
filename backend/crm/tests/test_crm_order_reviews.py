from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import ORDER_PARTY_CODES, ORDER_STATUS_CODES, grant
from crm.models import CrmOrder, CrmOrderReview


class CrmOrderReviewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        grant(self.user, "view_orders", *ORDER_PARTY_CODES, *ORDER_STATUS_CODES)
        self.order = CrmOrder.objects.create(
            date=date(2026, 12, 18),
            contact="+995555111222",
            cake_price=Decimal("80.00"),
        )

    def test_create_assigns_review_token(self):
        self.assertRegex(self.order.review_token, r"^[A-Za-z0-9]{8}$")
        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/crm/orders/", {"date": "2026-12-18"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["orders"][0]["review_token"], self.order.review_token)

    def test_get_unknown_token_not_found(self):
        response = self.client.get("/api/crm/reviews/missing1/")
        self.assertEqual(response.status_code, 404)

    def test_get_deleted_order_not_found(self):
        self.order.deleted = True
        self.order.save(update_fields=["deleted"])
        response = self.client.get(f"/api/crm/reviews/{self.order.review_token}/")
        self.assertEqual(response.status_code, 404)

    def test_get_without_review(self):
        response = self.client.get(f"/api/crm/reviews/{self.order.review_token}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"rating": None, "text": ""})

    def test_put_creates_and_updates(self):
        url = f"/api/crm/reviews/{self.order.review_token}/"
        created = self.client.put(url, {"rating": 5, "text": "Вкусно"}, format="json")
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.json(), {"rating": 5, "text": "Вкусно"})
        self.assertEqual(CrmOrderReview.objects.filter(order=self.order).count(), 1)

        updated = self.client.put(url, {"rating": 4, "text": "Чуть сухо"}, format="json")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json(), {"rating": 4, "text": "Чуть сухо"})
        self.assertEqual(CrmOrderReview.objects.filter(order=self.order).count(), 1)
        review = CrmOrderReview.objects.get(order=self.order)
        self.assertEqual(review.rating, 4)
        self.assertEqual(review.text, "Чуть сухо")

    def test_put_rejects_invalid_rating_and_text(self):
        url = f"/api/crm/reviews/{self.order.review_token}/"
        for rating in (0, 6):
            response = self.client.put(url, {"rating": rating, "text": ""}, format="json")
            self.assertEqual(response.status_code, 400)
        response = self.client.put(url, {"rating": 5, "text": "а" * 501}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(CrmOrderReview.objects.filter(order=self.order).exists())
