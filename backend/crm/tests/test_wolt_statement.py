import csv
import io
from datetime import date, time
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from catalog.models import Category, Product
from crm.models import Client, CrmOrder, CrmOrderEvent, WoltProduct
from crm.wolt_statement import import_wolt_statement
from inventory.models import StockMovement
from inventory.services import stock_levels, stock_of
from inventory.tests.test_services import produce_finished, supply
from menu.models import TechCard, TechCardModifierGroup
from menu.tests.fixtures import MenuFixture

HEADER = [
    "Order placed",
    "Order number",
    "Delivery status",
    "Delivery time",
    "Delivery type",
    "Items",
    "POS IDs",
    "Price",
    "Cash Amount",
    "Courier Tip Amount",
    "Currency",
    "Review score",
    "Review comment",
    "Review attributions",
    "Venue",
]


def _statement(rows: list[list[str]]) -> io.BytesIO:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADER)
    writer.writerows(rows)
    return io.BytesIO(buffer.getvalue().encode("utf-8"))


def _row(
    number: int,
    items: str,
    price: str,
    status: str = "delivered",
    delivery_time: str = "24.12.26, 21:05",
) -> list[str]:
    return [
        "24.12.26, 19:57",
        f"#{number}",
        status,
        delivery_time if status == "delivered" else "",
        "wolt delivery",
        items,
        "",
        price,
        "Inapplicable",
        "Inapplicable",
        "GEL",
        "",
        "",
        "",
        "Sweet&Chill",
    ]


def _piece_card(name: str, menu: MenuFixture) -> TechCard:
    card = TechCard.objects.create(name=name, kind=TechCard.KIND_PIECE, basis_quantity=1)
    card.lines.create(ingredient=menu.sugar, quantity=Decimal("10"), quantity_unit="g")
    return card


class WoltStatementImportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="importer", password="x", is_staff=True)
        self.menu = MenuFixture()
        self.cherry = _piece_card("Пирог с вишней", self.menu)
        self.mousse = _piece_card("Пирог с вишней и шоколадным муссом", self.menu)

    def _import(self, rows: list[list[str]]):
        return import_wolt_statement(_statement(rows), self.user)

    def test_delivered_order_is_created_with_items_and_history(self):
        result = self._import(
            [
                _row(
                    318,
                    "1x Пирог с вишней 49 GEL, 2x Пирог с вишней и шоколадным муссом 35 GEL",
                    "119",
                )
            ]
        )
        self.assertEqual(result.error, "")
        self.assertEqual(result.created, 1)
        order = CrmOrder.objects.get(wolt_order_id=318)
        self.assertEqual(order.date, date(2026, 12, 24))
        self.assertEqual(order.time_start, time(21, 5))
        self.assertEqual(order.status, CrmOrder.STATUS_DELIVERED)
        self.assertEqual(order.fulfillment_type, CrmOrder.FULFILLMENT_PICKUP)
        self.assertEqual(order.contact, "Wolt #318")
        self.assertEqual(order.cake_price, Decimal("119.00"))
        self.assertEqual(order.prepayment, Decimal("119.00"))
        self.assertTrue(order.is_paid)
        self.assertEqual(order.payment_type, CrmOrder.PAYMENT_WOLT)
        self.assertIsNone(order.client_id)
        items = list(order.items.order_by("position"))
        self.assertEqual(
            [(item.tech_card, item.quantity, item.price) for item in items],
            [(self.cherry, 1, Decimal("49.00")), (self.mousse, 2, Decimal("70.00"))],
        )
        event = order.events.get()
        self.assertEqual(event.action, CrmOrderEvent.ACTION_CREATED)
        self.assertEqual(event.source, CrmOrderEvent.SOURCE_ADMIN)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.changes["wolt_order_id"], {"old": None, "new": 318})

    def test_import_writes_off_ingredients_and_finished_goods(self):
        supply(self.menu.flour, "1000", "10.00", date(2026, 12, 1))
        supply(self.menu.sugar, "1000", "5.00", date(2026, 12, 1))
        _, good = produce_finished(self.menu.bento, None, [], 3, date(2026, 12, 2))
        WoltProduct.objects.filter(name="Bento Cake Doggy").update(tech_card=self.menu.bento)
        flour_before = stock_of(self.menu.flour, stock_levels(None, None))
        result = self._import([_row(320, "2x Bento Cake Doggy 70 GEL, 1x Пирог с вишней 49 GEL", "189")])
        self.assertEqual(result.error, "")
        order = CrmOrder.objects.get(wolt_order_id=320)
        movements = StockMovement.objects.filter(crm_order=order)
        self.assertEqual({movement.date for movement in movements}, {date(2026, 12, 24)})
        levels = stock_levels(None, None)
        self.assertEqual(stock_of(good, levels), Decimal("1"))
        self.assertEqual(stock_of(self.menu.flour, levels), flour_before)
        self.assertEqual(stock_of(self.menu.sugar, levels), Decimal("990"))

    def test_second_import_skips_existing_and_deleted_orders(self):
        rows = [_row(318, "1x Пирог с вишней 49 GEL", "49"), _row(319, "1x Пирог с вишней 49 GEL", "49")]
        self._import(rows)
        CrmOrder.objects.filter(wolt_order_id=319).update(deleted=True)
        movements = StockMovement.objects.count()
        result = self._import(rows)
        self.assertEqual(result.error, "")
        self.assertEqual(result.created, 0)
        self.assertEqual(result.skipped, 2)
        self.assertEqual(CrmOrder.objects.filter(wolt_order_id__isnull=False).count(), 2)
        self.assertEqual(StockMovement.objects.count(), movements)

    def test_rejected_orders_are_skipped(self):
        result = self._import(
            [
                _row(323, "1x Unknown thing 32 GEL", "32", status="rejected"),
                _row(325, "1x Пирог с вишней 49 GEL", "49"),
            ]
        )
        self.assertEqual(result.error, "")
        self.assertEqual(result.created, 1)
        self.assertEqual(result.rejected, 1)
        self.assertFalse(CrmOrder.objects.filter(wolt_order_id=323).exists())
        self.assertFalse(WoltProduct.objects.filter(name="Unknown thing").exists())

    def test_unmatched_item_rejects_whole_import(self):
        result = self._import(
            [
                _row(318, "1x Пирог с вишней 49 GEL", "49"),
                _row(325, "1x Совершенно новый десерт 32 GEL", "32", delivery_time="25.12.26, 12:00"),
            ]
        )
        self.assertIn("Совершенно новый десерт", result.error)
        self.assertEqual(result.created, 0)
        self.assertFalse(CrmOrder.objects.filter(wolt_order_id__isnull=False).exists())
        self.assertFalse(StockMovement.objects.exists())
        self.assertIsNone(WoltProduct.objects.get(name="Совершенно новый десерт").tech_card)

    def test_ambiguous_name_rejects_import(self):
        _piece_card("Пирог вишневый", self.menu)
        result = self._import([_row(318, "1x Пирог с вишней 49 GEL", "49")])
        self.assertIn("Пирог с вишней", result.error)
        self.assertFalse(CrmOrder.objects.filter(wolt_order_id=318).exists())

    def test_auto_match_ignores_word_order_endings_and_parentheses(self):
        category = Category.objects.create(name="Potato", slug="potato-wolt")
        Product.objects.create(
            category=category,
            name="Dubai Potato Cake",
            slug="dubai-wolt",
            base_price=Decimal("8.00"),
            name_en="Dubai Potato Cake",
            name_ru="Картошка Дубай",
            name_ka="დუბაი",
            tech_card=self.menu.bento,
        )
        result = self._import([_row(330, "1x Dubai potato cake (Kartoshka) 8 GEL", "8")])
        self.assertEqual(result.error, "")
        self.assertEqual(CrmOrder.objects.get(wolt_order_id=330).items.get().tech_card, self.menu.bento)

    def test_similar_names_do_not_match_each_other(self):
        result = self._import([_row(317, "1x Пирог с вишней и шоколадным муссом 35 GEL", "35")])
        self.assertEqual(result.error, "")
        self.assertEqual(CrmOrder.objects.get(wolt_order_id=317).items.get().tech_card, self.mousse)

    def test_stored_mapping_wins_over_auto_match(self):
        WoltProduct.objects.create(name="Вишнёвый пирог Wolt", tech_card=self.mousse)
        result = self._import([_row(318, "1x Вишнёвый пирог Wolt 49 GEL", "49")])
        self.assertEqual(result.error, "")
        self.assertEqual(CrmOrder.objects.get(wolt_order_id=318).items.get().tech_card, self.mousse)

    def test_weighted_card_needs_weight_and_modifiers_in_mapping(self):
        product = WoltProduct.objects.get(name="Bento Cake Happy Birthday")
        product.tech_card = self.menu.cake
        product.save(update_fields=["tech_card"])
        result = self._import([_row(340, "1x Bento Cake Happy Birthday 60 GEL", "60")])
        self.assertIn("Bento Cake Happy Birthday", result.error)
        self.assertFalse(CrmOrder.objects.filter(wolt_order_id=340).exists())
        product.weight_kg = Decimal("0.600")
        product.save(update_fields=["weight_kg"])
        product.modifiers.add(self.menu.raspberry_filling)
        result = self._import([_row(340, "1x Bento Cake Happy Birthday 60 GEL", "60")])
        self.assertEqual(result.error, "")
        item = CrmOrder.objects.get(wolt_order_id=340).items.get()
        self.assertEqual(item.weight_kg, Decimal("0.600"))
        self.assertEqual(item.modifiers.get().modifier, self.menu.raspberry_filling)

    def test_piece_card_with_required_modifier_rejects_import(self):
        TechCardModifierGroup.objects.create(tech_card=self.menu.bento, group=self.menu.filling)
        WoltProduct.objects.filter(name="Bento Cake Doggy").update(tech_card=self.menu.bento)
        result = self._import([_row(341, "1x Bento Cake Doggy 70 GEL", "70")])
        self.assertIn("Bento Cake Doggy", result.error)
        self.assertFalse(CrmOrder.objects.exists())

    def test_broken_rows_reject_import(self):
        cases = [
            _row(318, "1x Пирог с вишней 49 GEL", "50"),
            _row(318, "Пирог с вишней", "49"),
            _row(318, "1x Пирог с вишней 49 GEL", "49", status="refunded"),
            _row(318, "1x Пирог с вишней 49 GEL", "49", delivery_time=""),
        ]
        for row in cases:
            result = self._import([row])
            self.assertIn("2", result.error)
            self.assertFalse(CrmOrder.objects.exists())

    def test_regular_orders_still_get_clients(self):
        CrmOrder.objects.create(date=date(2026, 12, 24), contact="Anna", cake_price=Decimal("10.00"))
        self.assertEqual(Client.objects.count(), 1)

    def test_admin_upload_creates_orders(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.client.force_login(self.user)
        upload = SimpleUploadedFile(
            "wolt.csv",
            _statement([_row(318, "1x Пирог с вишней 49 GEL", "49")]).getvalue(),
            content_type="text/csv",
        )
        response = self.client.post("/admin/crm/crmorder/upload-wolt/", {"file": upload})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(CrmOrder.objects.filter(wolt_order_id=318).exists())

    def test_menu_migration_created_wolt_products(self):
        self.assertEqual(WoltProduct.objects.count(), 35)
        self.assertIsNone(WoltProduct.objects.get(name="Bento Cake Doggy").tech_card)
        self.assertEqual(WoltProduct.objects.get(name="Штоллен").tech_card, None)
