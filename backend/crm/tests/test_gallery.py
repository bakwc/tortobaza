import io
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.models import CrmOrder, CrmOrderReadyImage


def _jpeg(name: str) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color="pink").save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def _order(*, day: date, deleted: bool = False, status: str = CrmOrder.STATUS_READY) -> CrmOrder:
    return CrmOrder.objects.create(
        date=day,
        time_start=time(12, 0),
        contact="Customer",
        fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
        weight="2kg",
        filling="Vanilla",
        cake_price=Decimal("120.00"),
        prepayment=Decimal("0.00"),
        is_paid=False,
        payment_type=CrmOrder.PAYMENT_CASH,
        status=status,
        deleted=deleted,
    )


class CrmGalleryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user(username="gallery-view", password="password")
        self.stranger = User.objects.create_user(username="gallery-none", password="password")
        grant(self.viewer, "view_gallery")

    def test_forbidden_without_permission(self):
        self.client.force_authenticate(user=self.stranger)
        response = self.client.get("/api/crm/gallery/")
        self.assertEqual(response.status_code, 403)

    def test_last_photo_per_order_newest_first(self):
        first = _order(day=date(2026, 11, 1), status=CrmOrder.STATUS_NEW)
        second = _order(day=date(2026, 11, 2), status=CrmOrder.STATUS_READY)
        CrmOrderReadyImage.objects.create(order=first, image=_jpeg("old.jpg"), position=0)
        latest_first = CrmOrderReadyImage.objects.create(order=first, image=_jpeg("new.jpg"), position=1)
        only_second = CrmOrderReadyImage.objects.create(order=second, image=_jpeg("only.jpg"), position=0)
        bare = _order(day=date(2026, 11, 3))
        removed = _order(day=date(2026, 11, 4), deleted=True)
        CrmOrderReadyImage.objects.create(order=removed, image=_jpeg("gone.jpg"), position=0)
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get("/api/crm/gallery/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["page"], 1)
        self.assertEqual(body["pages"], 1)
        self.assertEqual(
            [(row["id"], row["order_id"], row["order_date"]) for row in body["results"]],
            [
                (only_second.id, second.id, "2026-11-02"),
                (latest_first.id, first.id, "2026-11-01"),
            ],
        )
        self.assertNotIn(bare.id, [row["order_id"] for row in body["results"]])
        image = body["results"][0]["image"]
        self.assertIn("?w=400", image["src"])
        self.assertIn("200w", image["srcset"])
        self.assertIn("800w", image["srcset"])
        self.assertNotIn("1200w", image["srcset"])
        self.assertNotIn("1600w", image["srcset"])

    def test_pagination(self):
        start = date(2026, 1, 1)
        for offset in range(25):
            order = _order(day=start + timedelta(days=offset))
            CrmOrderReadyImage.objects.create(order=order, image=_jpeg(f"{offset}.jpg"), position=0)
        self.client.force_authenticate(user=self.viewer)
        first = self.client.get("/api/crm/gallery/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["page"], 1)
        self.assertEqual(first.json()["pages"], 2)
        self.assertEqual(len(first.json()["results"]), 24)
        second = self.client.get("/api/crm/gallery/", {"page": 2})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["page"], 2)
        self.assertEqual(len(second.json()["results"]), 1)
        shown = {row["order_id"] for row in first.json()["results"] + second.json()["results"]}
        self.assertEqual(len(shown), 25)
