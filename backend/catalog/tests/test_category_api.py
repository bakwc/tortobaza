from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from catalog.models import Category, CategoryLanding, CategoryLandingSource, Product


def add_landing_sources(landing: CategoryLanding, categories: list[Category]) -> None:
    for position, category in enumerate(categories):
        CategoryLandingSource.objects.create(
            landing=landing,
            category=category,
            position=position,
        )


class CategoryApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.active = Category.objects.create(
            name="Wedding",
            slug="wedding",
            page_slug_en="wedding-cakes",
            page_slug_ru="svadebnye-torty",
            page_slug_ka="sartuli-tortebi",
            page_heading_en="Wedding cakes",
            page_heading_ru="Свадебные торты",
            seo_title_en="Wedding cakes Batumi",
            seo_title_ru="Свадебные торты Батуми",
            page_description_en="Handcrafted wedding cakes",
            page_description_ru="Авторские свадебные торты",
            position=1,
            is_active=True,
        )
        self.inactive = Category.objects.create(
            name="Hidden",
            slug="hidden",
            page_slug_en="hidden-cakes",
            page_slug_ru="skrytye-torty",
            page_slug_ka="damalebuli-tortebi",
            position=2,
            is_active=False,
        )
        self.active_product = Product.objects.create(
            category=self.active,
            name="Roses",
            slug="roses",
            description="",
            base_price=Decimal("100.00"),
            is_active=True,
        )
        self.inactive_category_product = Product.objects.create(
            category=self.inactive,
            name="Ghost",
            slug="ghost",
            description="",
            base_price=Decimal("50.00"),
            is_active=True,
        )
        self.second = Category.objects.create(
            name="Bento",
            slug="bento",
            page_slug_en="bento-cakes",
            page_slug_ru="bento-torty",
            page_slug_ka="bento-tortebi",
            position=3,
            is_active=True,
        )
        self.active_landing = CategoryLanding.objects.create(
            slug="b-day-wedding",
            page_slug_en="b-day-cakes",
            page_slug_ru="torty-na-dr",
            page_slug_ka="dabadebis-tortebi",
            page_heading_en="Birthday Wedding Cakes",
            page_heading_ru="Торты на др",
            seo_title_en="Birthday Wedding Cakes Batumi",
            seo_title_ru="Торты на др Батуми",
            page_description_en="Special birthday collection",
            page_description_ru="Специальная коллекция",
            is_active=True,
        )
        add_landing_sources(self.active_landing, [self.active])
        self.inactive_landing = CategoryLanding.objects.create(
            slug="inactive-landing",
            page_slug_en="inactive-landing-cakes",
            is_active=False,
        )
        add_landing_sources(self.inactive_landing, [self.active])
        self.landing_with_inactive_source = CategoryLanding.objects.create(
            slug="orphan-landing",
            page_slug_en="orphan-cakes",
            is_active=True,
        )
        add_landing_sources(self.landing_with_inactive_source, [self.inactive])

    def test_category_detail_en(self):
        response = self.client.get(
            "/api/categories/wedding-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "wedding")
        self.assertEqual(data["page_slug"], "wedding-cakes")
        self.assertEqual([item["slug"] for item in data["sources"]], ["wedding"])
        self.assertEqual(data["sources"][0]["page_slug"], "wedding-cakes")
        self.assertEqual(data["page_heading"], "Wedding cakes")
        self.assertEqual(data["seo_title"], "Wedding cakes Batumi")
        self.assertEqual(
            data["page_slugs"],
            {
                "en": "wedding-cakes",
                "ru": "svadebnye-torty",
                "ka": "sartuli-tortebi",
            },
        )

    def test_category_detail_ru(self):
        response = self.client.get(
            "/api/categories/svadebnye-torty/",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "wedding")
        self.assertEqual(data["page_slug"], "svadebnye-torty")
        self.assertEqual([item["slug"] for item in data["sources"]], ["wedding"])
        self.assertEqual(data["sources"][0]["page_slug"], "svadebnye-torty")
        self.assertEqual(data["page_heading"], "Свадебные торты")
        self.assertEqual(data["seo_title"], "Свадебные торты Батуми")

    def test_category_detail_ka(self):
        response = self.client.get(
            "/api/categories/sartuli-tortebi/",
            HTTP_ACCEPT_LANGUAGE="ka",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["slug"], "wedding")

    def test_category_detail_wrong_locale_slug_resolves_category(self):
        response = self.client.get(
            "/api/categories/svadebnye-torty/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["page_slug"], "wedding-cakes")

    def test_landing_detail_en(self):
        response = self.client.get(
            "/api/categories/b-day-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "b-day-wedding")
        self.assertEqual(data["name"], "Birthday Wedding Cakes")
        self.assertEqual(data["page_slug"], "b-day-cakes")
        self.assertEqual([item["slug"] for item in data["sources"]], ["wedding"])
        self.assertEqual(data["sources"][0]["page_slug"], "wedding-cakes")
        self.assertEqual(data["page_heading"], "Birthday Wedding Cakes")
        self.assertEqual(data["seo_title"], "Birthday Wedding Cakes Batumi")
        self.assertEqual(
            data["page_slugs"],
            {
                "en": "b-day-cakes",
                "ru": "torty-na-dr",
                "ka": "dabadebis-tortebi",
            },
        )

    def test_landing_detail_ru(self):
        response = self.client.get(
            "/api/categories/torty-na-dr/",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "b-day-wedding")
        self.assertEqual(data["name"], "Торты на др")
        self.assertEqual(data["page_slug"], "torty-na-dr")
        self.assertEqual([item["slug"] for item in data["sources"]], ["wedding"])
        self.assertEqual(data["sources"][0]["page_slug"], "svadebnye-torty")
        self.assertEqual(data["page_heading"], "Торты на др")
        self.assertEqual(data["seo_title"], "Торты на др Батуми")

    def test_landing_detail_wrong_locale_slug_resolves_landing(self):
        response = self.client.get(
            "/api/categories/torty-na-dr/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["page_slug"], "b-day-cakes")

    def test_inactive_landing_404(self):
        response = self.client.get(
            "/api/categories/inactive-landing-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 404)

    def test_landing_with_inactive_source_404(self):
        response = self.client.get(
            "/api/categories/orphan-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 404)

    def test_landing_not_in_categories_list(self):
        response = self.client.get("/api/categories/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        slugs = [item["page_slug"] for item in data]
        self.assertIn("wedding-cakes", slugs)
        self.assertNotIn("b-day-cakes", slugs)

    def test_landing_in_category_landings_list(self):
        response = self.client.get("/api/category-landings/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["slug"], "b-day-wedding")
        self.assertEqual(data[0]["page_slug"], "b-day-cakes")
        self.assertEqual(data[0]["page_heading"], "Birthday Wedding Cakes")
        self.assertEqual(data[0]["source_slugs"], ["wedding"])
        self.assertEqual(
            data[0]["page_slugs"],
            {
                "en": "b-day-cakes",
                "ru": "torty-na-dr",
                "ka": "dabadebis-tortebi",
            },
        )

    def test_landing_slug_collision_with_category_fails_validation(self):
        landing = CategoryLanding(
            slug="collision-landing",
            page_slug_en="wedding-cakes",
        )
        with self.assertRaises(ValidationError):
            landing.clean()

    def test_category_slug_collision_with_landing_fails_validation(self):
        category = Category(
            name="Collision Category",
            slug="collision-category",
            page_slug_en="b-day-cakes",
        )
        with self.assertRaises(ValidationError):
            category.clean()

    def test_inactive_category_404(self):
        response = self.client.get(
            "/api/categories/wedding-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "wedding")
        self.assertEqual(data["page_slug"], "wedding-cakes")
        self.assertEqual(data["page_heading"], "Wedding cakes")
        self.assertEqual(data["seo_title"], "Wedding cakes Batumi")
        self.assertEqual(
            data["page_slugs"],
            {
                "en": "wedding-cakes",
                "ru": "svadebnye-torty",
                "ka": "sartuli-tortebi",
            },
        )

    def test_category_detail_ru(self):
        response = self.client.get(
            "/api/categories/svadebnye-torty/",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["slug"], "wedding")
        self.assertEqual(data["page_slug"], "svadebnye-torty")
        self.assertEqual(data["page_heading"], "Свадебные торты")
        self.assertEqual(data["seo_title"], "Свадебные торты Батуми")

    def test_category_detail_ka(self):
        response = self.client.get(
            "/api/categories/sartuli-tortebi/",
            HTTP_ACCEPT_LANGUAGE="ka",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["slug"], "wedding")

    def test_category_detail_wrong_locale_slug_resolves_category(self):
        response = self.client.get(
            "/api/categories/svadebnye-torty/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["page_slug"], "wedding-cakes")

    def test_inactive_category_404(self):
        response = self.client.get(
            "/api/categories/hidden-cakes/",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 404)

    def test_products_exclude_inactive_category(self):
        response = self.client.get("/api/products/")
        self.assertEqual(response.status_code, 200)
        slugs = {item["slug"] for item in response.json()["results"]}
        self.assertIn("roses", slugs)
        self.assertNotIn("ghost", slugs)

    def test_products_filter_by_category_slug(self):
        response = self.client.get("/api/products/", {"category": "wedding"})
        self.assertEqual(response.status_code, 200)
        results = response.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["slug"], "roses")

    def test_products_filter_inactive_category_returns_empty(self):
        response = self.client.get("/api/products/", {"category": "hidden"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

    def test_category_list_includes_page_slug(self):
        response = self.client.get("/api/categories/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["page_slug"], "wedding-cakes")
        self.assertEqual(data[0]["page_slugs"]["ru"], "svadebnye-torty")
        self.assertEqual(data[1]["page_slug"], "bento-cakes")

    def test_landing_with_two_sources_keeps_order_and_lists_once(self):
        landing = CategoryLanding.objects.create(
            slug="cakes-group",
            page_slug_en="all-cakes",
            page_heading_en="All cakes",
            is_active=True,
        )
        add_landing_sources(landing, [self.second, self.active])
        detail = self.client.get("/api/categories/all-cakes/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(detail.status_code, 200)
        data = detail.json()
        self.assertEqual(data["slug"], "cakes-group")
        self.assertEqual([item["slug"] for item in data["sources"]], ["bento", "wedding"])
        listed = self.client.get("/api/category-landings/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(listed.status_code, 200)
        rows = [item for item in listed.json() if item["slug"] == "cakes-group"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_slugs"], ["bento", "wedding"])
        self.assertEqual(rows[0]["page_heading"], "All cakes")

    def test_landing_hides_inactive_source_and_404_when_all_inactive(self):
        mixed = CategoryLanding.objects.create(
            slug="mixed-landing",
            page_slug_en="mixed-cakes",
            page_heading_en="Mixed cakes",
            is_active=True,
        )
        add_landing_sources(mixed, [self.active, self.inactive])
        detail = self.client.get("/api/categories/mixed-cakes/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual([item["slug"] for item in detail.json()["sources"]], ["wedding"])
        listed = self.client.get("/api/category-landings/", HTTP_ACCEPT_LANGUAGE="en")
        mixed_row = next(item for item in listed.json() if item["slug"] == "mixed-landing")
        self.assertEqual(mixed_row["source_slugs"], ["wedding"])
        hidden = self.client.get("/api/categories/orphan-cakes/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(hidden.status_code, 404)
