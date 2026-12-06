import io
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from accounts.permissions import grant
from catalog.models import Category, Product, ProductImage
from crm.models import CrmOrder, CrmOrderImage, CrmOrderItem
from menu.models import TechCard


def _jpeg(name: str) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color="pink").save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def _order() -> CrmOrder:
    return CrmOrder.objects.create(
        date=date(2026, 12, 6),
        contact="Customer",
        fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
        cake_price=Decimal("120.00"),
    )


def _card(name: str) -> TechCard:
    return TechCard.objects.create(name=name, kind=TechCard.KIND_PIECE, basis_quantity=1)


def _product(
    category: Category,
    card: TechCard,
    slug: str,
    name: str,
    position: int,
    is_active: bool,
) -> Product:
    return Product.objects.create(
        category=category,
        name=name,
        slug=slug,
        description="",
        base_price=Decimal("10.00"),
        position=position,
        is_active=is_active,
        tech_card=card,
    )


def _image(
    product: Product,
    name: str,
    position: int,
    crop_left: float | None,
    crop_top: float | None,
    crop_size: float | None,
) -> ProductImage:
    return ProductImage.objects.create(
        product=product,
        image=_jpeg(name),
        position=position,
        crop_left=crop_left,
        crop_top=crop_top,
        crop_size=crop_size,
    )


class CrmOrderFallbackImageTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user(username="fallback-view", password="password")
        grant(self.viewer, "view_orders")
        self.client.force_authenticate(user=self.viewer)
        self.category = Category.objects.create(name="Cakes", slug="cakes")

    def test_one_image_per_tech_card_in_item_order(self):
        honey = _card("Медовик")
        bare = _card("Без товара")
        blank = _card("Без фото")
        napoleon = _card("Наполеон")
        honey_product = _product(self.category, honey, "honey", "Honey", 0, True)
        _product(self.category, blank, "blank", "Blank", 0, True)
        napoleon_product = _product(self.category, napoleon, "napoleon", "Napoleon", 0, True)
        _image(honey_product, "honey.jpg", 0, None, None, None)
        _image(napoleon_product, "napoleon.jpg", 0, None, None, None)
        order = _order()
        CrmOrderItem.objects.create(order=order, tech_card=napoleon, position=3)
        CrmOrderItem.objects.create(order=order, tech_card=honey, position=0)
        CrmOrderItem.objects.create(order=order, tech_card=bare, position=1)
        CrmOrderItem.objects.create(order=order, tech_card=blank, position=2)
        CrmOrderItem.objects.create(order=order, tech_card=honey, position=4)
        CrmOrderImage.objects.create(order=order, image=_jpeg("manual.jpg"), position=0)

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 200)
        images = response.json()["images"]
        self.assertEqual(len(images), 2)
        self.assertIn("honey", images[0]["src"])
        self.assertIn("napoleon", images[1]["src"])
        self.assertIn("?w=1200", images[0]["src"])
        self.assertIn("1200w", images[0]["srcset"])
        self.assertNotIn("manual", images[0]["src"] + images[1]["src"])
        self.assertEqual(CrmOrderImage.objects.filter(order=order).count(), 1)

    def test_uses_first_image_and_crop(self):
        card = _card("Медовик")
        product = _product(self.category, card, "honey", "Honey", 0, True)
        _image(product, "second.jpg", 1, None, None, None)
        _image(product, "first.jpg", 0, 0.1, 0.2, 0.5)
        order = _order()
        CrmOrderItem.objects.create(order=order, tech_card=card, position=0)

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 200)
        image = response.json()["images"][0]
        self.assertIn("first", image["src"])
        self.assertNotIn("second", image["src"])
        self.assertIn("crop=0.1,0.2,0.5", image["src"])
        self.assertIn("crop=0.1,0.2,0.5", image["srcset"])
        self.assertEqual(CrmOrderImage.objects.count(), 0)

    def test_picks_active_product_with_lower_position(self):
        card = _card("Медовик")
        idle = _product(self.category, card, "idle", "Idle", 0, False)
        later = _product(self.category, card, "later", "Later", 3, True)
        early = _product(self.category, card, "early", "Early", 1, True)
        _image(idle, "idle.jpg", 0, None, None, None)
        _image(later, "later.jpg", 0, None, None, None)
        _image(early, "early.jpg", 0, None, None, None)
        order = _order()
        CrmOrderItem.objects.create(order=order, tech_card=card, position=0)

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 200)
        images = response.json()["images"]
        self.assertEqual(len(images), 1)
        self.assertIn("early", images[0]["src"])

    def test_empty_when_nothing_matches(self):
        order = _order()
        CrmOrderItem.objects.create(order=order, tech_card=None, position=0)

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"images": []})
        self.assertEqual(CrmOrderImage.objects.count(), 0)

    def test_deleted_order_not_found(self):
        order = _order()
        order.deleted = True
        order.save(update_fields=["deleted"])

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_forbidden(self):
        order = _order()
        self.client.force_authenticate(user=None)

        response = self.client.get(f"/api/crm/orders/{order.id}/fallback-image/")

        self.assertEqual(response.status_code, 403)
