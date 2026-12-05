import io
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.permissions import grant
from catalog.models import (
    Category,
    FlowwowSettings,
    Option,
    OptionGroup,
    Product,
    ProductFlowwowListing,
    ProductImage,
    ProductOptionGroup,
    flowwow_offer_id,
)
from crm.flowwow_publish import archive_flowwow_listings, publish_product
from crm.models import FlowwowFilling, FlowwowProduct, FlowwowSubcategory
from menu.models import (
    UNIT_GRAM,
    UNIT_PIECE,
    Ingredient,
    Modifier,
    ModifierGroup,
    SemiProduct,
    SemiProductLine,
    TechCard,
    TechCardLine,
    TechCardModifierLine,
)

_TOKEN = "secret-token"
_SHOP_ID = "395006"


def _response(payload: dict) -> MagicMock:
    response = MagicMock()
    response.json.return_value = payload
    response.ok = True
    return response


def _jpeg(name: str) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(10, 20, 30)).save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


@override_settings(
    FLOWWOW_API_TOKEN=_TOKEN,
    FLOWWOW_SHOP_ID=_SHOP_ID,
    SITE_URL="https://sweet-chill.ge",
)
class FlowwowPublishTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(
            name="Cakes",
            slug="cakes-flow",
            name_ru="Торты",
            flowwow_sub_category_id=385,
        )
        self.subcategory = FlowwowSubcategory.objects.create(
            sub_category_id=385,
            category_id=5,
            category_name="Confectionery",
            name="Bento",
        )
        self.product_card = TechCard.objects.create(
            name="Cake card",
            kind=TechCard.KIND_PIECE,
            basis_quantity=1,
        )
        flour = Ingredient.objects.create(name="Мука", unit=UNIT_GRAM)
        honey = Ingredient.objects.create(name="Мёд", unit=UNIT_GRAM)
        TechCardLine.objects.create(
            tech_card=self.product_card,
            ingredient=flour,
            quantity=Decimal("100"),
            quantity_unit=UNIT_GRAM,
        )
        TechCardLine.objects.create(
            tech_card=self.product_card,
            ingredient=honey,
            quantity=Decimal("50"),
            quantity_unit=UNIT_GRAM,
        )
        self.honey = honey
        self.option_card = TechCard.objects.create(name="Weight card", kind=TechCard.KIND_PIECE)
        self.weight_group = OptionGroup.objects.create(
            slug="weight-flow",
            name="Weight",
            name_ru="Вес",
            selection_type=OptionGroup.SELECTION_SINGLE,
            flowwow_role=OptionGroup.FLOWWOW_ROLE_WEIGHT,
        )
        self.weight = Option.objects.create(
            group=self.weight_group,
            name="600 g",
            name_ru="600 г",
            price_delta=Decimal("15.00"),
            weight_kg=Decimal("0.600"),
            tech_card=self.option_card,
            position=0,
        )
        self.filling_group = OptionGroup.objects.create(
            slug="filling-flow",
            name="Filling",
            name_ru="Начинка",
            selection_type=OptionGroup.SELECTION_SINGLE,
            flowwow_role=OptionGroup.FLOWWOW_ROLE_FILLING,
        )
        modifier_group = ModifierGroup.objects.create(name="Taste", selection_type=ModifierGroup.SELECTION_SINGLE)
        self.modifier = Modifier.objects.create(group=modifier_group, name="Berry")
        self.filling = Option.objects.create(
            group=self.filling_group,
            name="Strawberry",
            name_ru="Клубника",
            price_delta=Decimal("0.00"),
            position=0,
        )
        self.filling.modifiers.add(self.modifier)
        self.product = Product.objects.create(
            category=self.category,
            name="Honey",
            name_ru="Медовик",
            slug="medovik-flow",
            description_ru="Вкусный торт",
            base_price=Decimal("100.00"),
            weight_kg=Decimal("1.500"),
            tech_card=self.product_card,
            flowwow_publish=True,
            flowwow_production_minutes=240,
            flowwow_width_cm=16,
            flowwow_height_cm=8,
            flowwow_stock=None,
            flowwow_min_order=1,
        )
        ProductOptionGroup.objects.create(product=self.product, option_group=self.weight_group, position=0)
        ProductOptionGroup.objects.create(product=self.product, option_group=self.filling_group, position=1)
        self.listing = ProductFlowwowListing.objects.create(
            product=self.product,
            option=self.weight,
            enabled=True,
            offer_id=flowwow_offer_id(self.product.pk, self.weight.pk),
        )
        self.manual = FlowwowProduct.objects.create(
            product_id=77,
            offer_id="",
            name="Old cake",
            type=1,
            category_id=5,
            sub_category_id=385,
            volume_grams=500,
            fillings=[],
            is_active=True,
            is_archived=False,
            synced_at=timezone.now(),
        )
        ProductImage.objects.create(product=self.product, image=_jpeg("site.jpg"), position=0)

    def _posts(self, payloads: dict[str, dict]):
        def post(url, **kwargs):
            self.assertNotIn("offersMappings", url)
            for suffix, payload in payloads.items():
                if url.endswith(suffix):
                    return _response(payload)
            raise AssertionError(url)

        return post

    def _offer(self, calls, suffix: str) -> dict:
        matched = [body for url, body in calls if url.endswith(suffix)]
        self.assertEqual(len(matched), 1)
        return matched[0]

    @patch("crm.flowwow_publish.requests.post")
    def test_create_saves_product_id_and_tech_card(self, mock_post):
        calls = []

        def post(url, **kwargs):
            self.assertNotIn("offersMappings", url)
            calls.append((url, kwargs["json"]))
            if url.endswith("/products/create"):
                offer_id = kwargs["json"]["products"][0]["offerId"]
                return _response({"data": [{"offerId": offer_id, "productId": 501}], "errors": []})
            raise AssertionError(url)

        mock_post.side_effect = post
        publish_product(self.product)
        offer = self._offer(calls, "/products/create")["products"][0]
        self.assertEqual(offer["offerId"], self.listing.offer_id)
        self.assertEqual(offer["productType"], 1)
        self.assertEqual(offer["subCategoryId"], 385)
        self.assertEqual(offer["name"], "Медовик 600 г")
        self.assertEqual(offer["price"], "115.00")
        self.assertEqual(offer["description"], "Вкусный торт")
        self.assertNotIn("stock", offer)
        self.assertEqual(offer["minOrderCount"], 1)
        self.assertEqual(offer["productionTime"], {"val": 240, "measure": 7})
        self.assertEqual(offer["width"], {"val": 16, "measure": 3})
        self.assertEqual(offer["height"], {"val": 8, "measure": 3})
        self.assertEqual(offer["volume"], {"val": 600, "measure": 2})
        self.assertEqual(offer["composition"], "Мука, Мёд")
        self.assertEqual(offer["filling"], ["Клубника"])
        self.assertEqual(len(offer["images"]), 1)
        self.assertIn("/api/img/", offer["images"][0])
        self.assertNotIn("/media/", offer["images"][0])
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.flowwow_product_id, 501)
        self.assertEqual(self.listing.last_error, "")
        stored = FlowwowProduct.objects.get(product_id=501)
        self.assertEqual(stored.tech_card_id, self.option_card.pk)
        self.assertEqual(stored.offer_id, self.listing.offer_id)
        self.assertEqual(stored.volume_grams, 600)
        filling = FlowwowFilling.objects.get(title="Клубника")
        self.assertEqual(list(filling.modifiers.all()), [self.modifier])
        self.manual.refresh_from_db()
        self.assertEqual(self.manual.name, "Old cake")
        self.assertEqual(self.manual.offer_id, "")

    @patch("crm.flowwow_publish.requests.post")
    def test_flowwow_image_replaces_site_images(self, mock_post):
        self.product.flowwow_image = _jpeg("flow.jpg")
        self.product.save(update_fields=["flowwow_image"])
        calls = []

        def post(url, **kwargs):
            calls.append((url, kwargs["json"]))
            offer_id = kwargs["json"]["products"][0]["offerId"]
            return _response({"data": [{"offerId": offer_id, "productId": 502}], "errors": []})

        mock_post.side_effect = post
        publish_product(self.product)
        images = self._offer(calls, "/products/create")["products"][0]["images"]
        self.assertEqual(len(images), 1)
        self.assertIn("/media/", images[0])
        self.assertNotIn("/api/img/", images[0])

    @patch("crm.flowwow_publish.requests.post")
    def test_stock_replaces_production_time(self, mock_post):
        self.product.flowwow_production_minutes = None
        self.product.flowwow_stock = 5
        self.product.save(update_fields=["flowwow_production_minutes", "flowwow_stock"])
        calls = []

        def post(url, **kwargs):
            calls.append((url, kwargs["json"]))
            offer_id = kwargs["json"]["products"][0]["offerId"]
            return _response({"data": [{"offerId": offer_id, "productId": 503}], "errors": []})

        mock_post.side_effect = post
        publish_product(self.product)
        offer = self._offer(calls, "/products/create")["products"][0]
        self.assertEqual(offer["stock"], 5)
        self.assertNotIn("productionTime", offer)

    @patch("crm.flowwow_publish.requests.post")
    def test_update_sends_full_payload_then_unhides(self, mock_post):
        self.listing.flowwow_product_id = 501
        self.listing.save(update_fields=["flowwow_product_id"])
        calls = []

        def post(url, **kwargs):
            self.assertNotIn("offersMappings", url)
            calls.append((url, kwargs["json"]))
            if url.endswith("/products/update"):
                return _response({"data": [{"offerId": self.listing.offer_id, "productId": 501}], "errors": []})
            if url.endswith("/products/unhide"):
                return _response({"data": [{"offerId": self.listing.offer_id, "updated": True}], "errors": []})
            raise AssertionError(url)

        mock_post.side_effect = post
        publish_product(self.product)
        offer = self._offer(calls, "/products/update")["products"][0]
        self.assertEqual(offer["offerId"], self.listing.offer_id)
        self.assertEqual(offer["price"], "115.00")
        self.assertEqual(offer["volume"]["val"], 600)
        self.assertEqual(self._offer(calls, "/products/unhide")["offers"], [{"offerId": self.listing.offer_id}])
        self.assertFalse(any(url.endswith("/products/create") for url, _body in calls))

    @patch("crm.flowwow_publish.requests.post")
    def test_disabled_publish_hides_existing_card(self, mock_post):
        self.product.flowwow_publish = False
        self.product.save(update_fields=["flowwow_publish"])
        self.listing.flowwow_product_id = 501
        self.listing.save(update_fields=["flowwow_product_id"])
        calls = []

        def post(url, **kwargs):
            calls.append((url, kwargs["json"]))
            return _response({"data": [{"offerId": self.listing.offer_id, "updated": True}], "errors": []})

        mock_post.side_effect = post
        publish_product(self.product)
        self.assertEqual([url for url, _body in calls], ["https://apis.flowwow.com/apiseller/products/hide"])
        self.assertEqual(calls[0][1], {"offers": [{"offerId": self.listing.offer_id}]})

    @patch("crm.flowwow_publish.requests.post")
    def test_disabled_weight_hides_card(self, mock_post):
        self.listing.enabled = False
        self.listing.flowwow_product_id = 501
        self.listing.save(update_fields=["enabled", "flowwow_product_id"])
        mock_post.side_effect = self._posts(
            {"/products/hide": {"data": [{"offerId": self.listing.offer_id}], "errors": []}}
        )
        publish_product(self.product)
        self.assertTrue(mock_post.call_args[0][0].endswith("/products/hide"))

    @patch("crm.flowwow_publish.requests.post")
    def test_listing_without_flowwow_id_is_not_updated_or_hidden(self, mock_post):
        self.product.flowwow_publish = False
        self.product.save(update_fields=["flowwow_publish"])
        publish_product(self.product)
        mock_post.assert_not_called()
        self.listing.enabled = False
        self.listing.save(update_fields=["enabled"])
        self.product.flowwow_publish = True
        self.product.save(update_fields=["flowwow_publish"])
        publish_product(self.product)
        mock_post.assert_not_called()

    @patch("crm.flowwow_publish.requests.post")
    def test_archive_sends_only_our_offer(self, mock_post):
        self.listing.flowwow_product_id = 501
        self.listing.save(update_fields=["flowwow_product_id"])
        calls = []

        def post(url, **kwargs):
            self.assertNotIn("offersMappings", url)
            calls.append((url, kwargs["json"]))
            return _response({"updated": True})

        mock_post.side_effect = post
        archive_flowwow_listings(self.product)
        self.assertEqual(
            calls,
            [("https://apis.flowwow.com/apiseller/products/archive", {"offerId": self.listing.offer_id})],
        )
        self.manual.refresh_from_db()
        self.assertEqual(self.manual.offer_id, "")

    @patch("crm.flowwow_publish.requests.post")
    def test_item_error_is_stored(self, mock_post):
        mock_post.side_effect = self._posts(
            {
                "/products/create": {
                    "data": [],
                    "errors": [{"offerId": self.listing.offer_id, "message": "Price is invalid"}],
                }
            }
        )
        publish_product(self.product)
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.flowwow_product_id)
        self.assertEqual(self.listing.last_error, "Price is invalid")
        self.assertFalse(FlowwowProduct.objects.filter(product_id=501).exists())
        self.manual.refresh_from_db()
        self.assertEqual(self.manual.offer_id, "")

    @patch("crm.flowwow_publish.requests.post")
    def test_markup_rounds_price_up_and_composition_skips_excluded(self, mock_post):
        settings_row = FlowwowSettings.load()
        settings_row.markup_percent = Decimal("7.50")
        settings_row.save()
        self.weight.price_delta = Decimal("0")
        self.weight.save(update_fields=["price_delta"])
        cream = Ingredient.objects.create(name="Сливки", unit=UNIT_GRAM)
        starch = Ingredient.objects.create(name="Крахмал", unit=UNIT_GRAM)
        berry = Ingredient.objects.create(name="Ягода", unit=UNIT_GRAM)
        semi = SemiProduct.objects.create(name="Крем", unit=UNIT_GRAM, yield_quantity=Decimal("100"))
        SemiProductLine.objects.create(
            parent=semi,
            ingredient=cream,
            quantity=Decimal("100"),
            quantity_unit=UNIT_GRAM,
        )
        nested = TechCard.objects.create(name="Прослойка", kind=TechCard.KIND_PIECE, basis_quantity=1)
        TechCardLine.objects.create(
            tech_card=nested,
            ingredient=starch,
            quantity=Decimal("10"),
            quantity_unit=UNIT_GRAM,
        )
        TechCardLine.objects.create(
            tech_card=self.product_card,
            semi_product=semi,
            quantity=Decimal("50"),
            quantity_unit=UNIT_GRAM,
        )
        TechCardLine.objects.create(
            tech_card=self.option_card,
            nested_tech_card=nested,
            quantity=Decimal("1"),
            quantity_unit=UNIT_PIECE,
        )
        TechCardModifierLine.objects.create(
            tech_card=self.product_card,
            modifier=self.modifier,
            ingredient=berry,
            quantity=Decimal("20"),
            quantity_unit=UNIT_GRAM,
        )
        self.product.flowwow_excluded_ingredients.add(self.honey)
        calls = []

        def post(url, **kwargs):
            calls.append((url, kwargs["json"]))
            offer_id = kwargs["json"]["products"][0]["offerId"]
            return _response({"data": [{"offerId": offer_id, "productId": 601}], "errors": []})

        mock_post.side_effect = post
        publish_product(self.product)
        offer = self._offer(calls, "/products/create")["products"][0]
        self.assertEqual(offer["price"], "108.00")
        self.assertEqual(offer["composition"], "Мука, Сливки, Крахмал, Ягода")


@override_settings(FLOWWOW_API_TOKEN=_TOKEN, FLOWWOW_SHOP_ID=_SHOP_ID)
class FlowwowProductApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.editor = User.objects.create_user(username="flow-edit", password="password")
        grant(self.editor, "edit_catalog")
        self.client.force_authenticate(user=self.editor)
        self.category = Category.objects.create(
            name="Cakes",
            slug="cakes-api",
            name_ru="Торты",
            flowwow_sub_category_id=28,
        )
        FlowwowSubcategory.objects.create(
            sub_category_id=28,
            category_id=5,
            category_name="Confectionery",
            name="Cakes",
        )
        self.card = TechCard.objects.create(name="Api card", kind=TechCard.KIND_PIECE, basis_quantity=1)
        flour = Ingredient.objects.create(name="Мука", unit=UNIT_GRAM)
        TechCardLine.objects.create(
            tech_card=self.card,
            ingredient=flour,
            quantity=Decimal("100"),
            quantity_unit=UNIT_GRAM,
        )
        self.product = Product.objects.create(
            category=self.category,
            name="Honey",
            name_ru="Медовик",
            slug="medovik-api",
            description_ru="Вкусный",
            base_price=Decimal("100.00"),
            weight_kg=Decimal("1.000"),
            tech_card=self.card,
        )

    def _body(self, **extra):
        body = {
            "slug": self.product.slug,
            "name_en": "Honey",
            "name_ka": "Honey",
            "name_ru": "Медовик",
            "description_en": "",
            "description_ka": "",
            "description_ru": "Вкусный",
            "base_price": "100.00",
            "weight_kg": "1.000",
            "category": self.category.pk,
            "delivery_schedule_tier": None,
            "tech_card": self.card.pk,
            "position": 0,
            "is_active": True,
            "option_groups": [],
            "flowwow_publish": True,
            "flowwow_production_minutes": 120,
            "flowwow_width_cm": 18,
            "flowwow_height_cm": 8,
            "flowwow_excluded_ingredients": [],
            "flowwow_stock": None,
            "flowwow_min_order": 1,
            "flowwow_listings": [{"option": None, "enabled": True}],
        }
        body.update(extra)
        return body

    def _category_body(self, **extra):
        body = {
            "slug": self.category.slug,
            "name_en": "Cakes",
            "name_ka": "",
            "name_ru": "Торты",
            "page_slug_en": "",
            "page_slug_ka": "",
            "page_slug_ru": "",
            "page_heading_en": "",
            "page_heading_ka": "",
            "page_heading_ru": "",
            "page_description_en": "",
            "page_description_ka": "",
            "page_description_ru": "",
            "seo_title_en": "",
            "seo_title_ka": "",
            "seo_title_ru": "",
            "seo_description_en": "",
            "seo_description_ka": "",
            "seo_description_ru": "",
            "position": 0,
            "is_active": True,
            "delivery_schedule_tier": "same_day",
            "flowwow_sub_category_id": 28,
        }
        body.update(extra)
        return body

    def test_category_subcategory_locked_after_card_created(self):
        ProductFlowwowListing.objects.create(
            product=self.product,
            option=None,
            enabled=True,
            offer_id=flowwow_offer_id(self.product.pk, None),
            flowwow_product_id=501,
        )
        FlowwowSubcategory.objects.create(
            sub_category_id=29,
            category_id=5,
            category_name="Confectionery",
            name="Pies",
        )
        response = self.client.put(
            f"/api/site/categories/{self.category.pk}/",
            self._category_body(flowwow_sub_category_id=29),
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.content)

    def test_product_category_change_locked_after_card_created(self):
        ProductFlowwowListing.objects.create(
            product=self.product,
            option=None,
            enabled=True,
            offer_id=flowwow_offer_id(self.product.pk, None),
            flowwow_product_id=501,
        )
        FlowwowSubcategory.objects.create(
            sub_category_id=29,
            category_id=5,
            category_name="Confectionery",
            name="Pies",
        )
        other = Category.objects.create(
            name="Pies",
            slug="pies-api",
            name_ru="Пироги",
            flowwow_sub_category_id=29,
        )
        response = self.client.put(
            f"/api/site/products/{self.product.pk}/",
            self._body(category=other.pk),
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.content)

    def test_publish_requires_flowwow_fields(self):
        response = self.client.put(
            f"/api/site/products/{self.product.pk}/",
            self._body(description_ru=""),
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_publish_rejects_both_stock_and_production_time(self):
        response = self.client.put(
            f"/api/site/products/{self.product.pk}/",
            self._body(flowwow_stock=3),
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_flowwow_product_id_from_client_is_ignored(self):
        response = self.client.put(
            f"/api/site/products/{self.product.pk}/",
            self._body(flowwow_listings=[{"option": None, "enabled": True, "flowwow_product_id": 99999}]),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        listing = ProductFlowwowListing.objects.get(product=self.product, option=None)
        self.assertIsNone(listing.flowwow_product_id)
        self.assertEqual(listing.offer_id, flowwow_offer_id(self.product.pk, None))

    @patch("catalog.site_views.archive_flowwow_listings")
    def test_delete_archives_our_cards(self, archive):
        ProductFlowwowListing.objects.create(
            product=self.product,
            option=None,
            enabled=True,
            offer_id=flowwow_offer_id(self.product.pk, None),
            flowwow_product_id=501,
        )
        response = self.client.delete(f"/api/site/products/{self.product.pk}/?confirm=1")
        self.assertEqual(response.status_code, 204, response.content)
        archive.assert_called_once()
        self.assertEqual(archive.call_args[0][0].slug, "medovik-api")
