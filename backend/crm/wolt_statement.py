import calendar
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Prefetch
from django.utils.translation import gettext as _

from catalog.models import Product
from crm.history import record_crm_order_event, snapshot_crm_order
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderItem, CrmOrderItemModifier, WoltProduct
from inventory.services import sync_order_write_off
from menu.models import Modifier, TechCard
from menu.recipes import order_item_errors

REQUIRED_COLUMNS = (
    "Order number",
    "Delivery status",
    "Delivery time",
    "Items",
    "Price",
    "Currency",
)
STATUS_DELIVERED = "delivered"
STATUS_REJECTED = "rejected"
CURRENCY = "GEL"
_ORDER_NUMBER_RE = re.compile(r"^#(\d+)$")
_DATETIME_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2}), (\d{2}):(\d{2})$")
_PRICE = r"\d+(?:\.\d+)?"
_ITEM_RE = re.compile(rf"(\d+)x (.+?) ({_PRICE}) GEL(?:, |\Z)")
_PARENTHESES_RE = re.compile(r"\([^)]*\)")
_WORD_RE = re.compile(r"[^\W_]+")
_STOP_WORDS = frozenset({"с", "со", "и", "в", "во", "на", "из", "with", "and", "in", "of", "the", "a"})
_STEM_MIN_PREFIX = 5
_STEM_SHORT_PREFIX = 4
_STEM_MAX_ENDING = 3


@dataclass
class ParsedWoltItem:
    name: str
    quantity: int
    unit_price: Decimal


@dataclass
class ParsedWoltOrder:
    row_number: int
    order_id: int
    date: date
    time_start: time
    price: Decimal
    items: list[ParsedWoltItem]


@dataclass
class WoltStatementImportResult:
    created: int
    skipped: int
    rejected: int
    error: str


@dataclass
class _ResolvedProduct:
    tech_card: TechCard
    weight_kg: Decimal | None
    modifiers: list[Modifier] = field(default_factory=list)


def import_wolt_statement(file, user: User | None) -> WoltStatementImportResult:
    orders, rejected, error = parse_wolt_statement(file)
    if error:
        return WoltStatementImportResult(created=0, skipped=0, rejected=0, error=error)
    existing = set(
        CrmOrder.objects.filter(
            wolt_order_id__in=[order.order_id for order in orders],
        ).values_list("wolt_order_id", flat=True)
    )
    pending = [order for order in orders if order.order_id not in existing]
    skipped = len(orders) - len(pending)
    products, unmatched, problems = _resolve_products(pending)
    if unmatched or problems:
        for name in unmatched:
            WoltProduct.objects.get_or_create(name=name)
        lines = []
        if unmatched:
            lines.append(
                _("Wolt items without a tech card: %(items)s") % {"items": "; ".join(unmatched)}
            )
        lines.extend(problems)
        return WoltStatementImportResult(created=0, skipped=skipped, rejected=rejected, error="\n".join(lines))
    with transaction.atomic():
        for order in pending:
            _create_order(order, products, user)
    return WoltStatementImportResult(created=len(pending), skipped=skipped, rejected=rejected, error="")


def parse_wolt_statement(file) -> tuple[list[ParsedWoltOrder], int, str]:
    reader = csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
    missing = [column for column in REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        return [], 0, _("Missing columns: %(columns)s") % {"columns": ", ".join(missing)}
    orders: list[ParsedWoltOrder] = []
    rejected = 0
    seen: set[int] = set()
    for row_number, row in enumerate(reader, start=2):
        status = row["Delivery status"].strip()
        if status == STATUS_REJECTED:
            rejected += 1
            continue
        if status != STATUS_DELIVERED:
            return [], 0, _("Row %(row_number)s: unknown delivery status %(status)s") % {
                "row_number": row_number,
                "status": status,
            }
        order, error = _parse_order(row, row_number)
        if error:
            return [], 0, error
        if order.order_id in seen:
            return [], 0, _("Row %(row_number)s: duplicate order number") % {"row_number": row_number}
        seen.add(order.order_id)
        orders.append(order)
    orders.sort(key=lambda order: (order.date, order.time_start, order.order_id))
    return orders, rejected, ""


def _parse_order(row: dict, row_number: int) -> tuple[ParsedWoltOrder | None, str]:
    number = _ORDER_NUMBER_RE.match(row["Order number"].strip())
    if number is None:
        return None, _("Row %(row_number)s: invalid order number") % {"row_number": row_number}
    delivered = _parse_datetime(row["Delivery time"])
    if delivered is None:
        return None, _("Row %(row_number)s: invalid delivery time") % {"row_number": row_number}
    if row["Currency"].strip() != CURRENCY:
        return None, _("Row %(row_number)s: currency is not GEL") % {"row_number": row_number}
    price = _parse_price(row["Price"])
    if price is None:
        return None, _("Row %(row_number)s: invalid price") % {"row_number": row_number}
    items = _parse_items(row["Items"])
    if items is None:
        return None, _("Row %(row_number)s: cannot parse items") % {"row_number": row_number}
    total = sum((item.unit_price * item.quantity for item in items), Decimal("0"))
    if total != price:
        return None, _("Row %(row_number)s: items total does not match price") % {"row_number": row_number}
    return (
        ParsedWoltOrder(
            row_number=row_number,
            order_id=int(number.group(1)),
            date=delivered[0],
            time_start=delivered[1],
            price=price,
            items=items,
        ),
        "",
    )


def _parse_datetime(value: str) -> tuple[date, time] | None:
    match = _DATETIME_RE.match(value.strip())
    if match is None:
        return None
    day, month, year, hour, minute = (int(part) for part in match.groups())
    year += 2000
    if month < 1 or month > 12:
        return None
    if day < 1 or day > calendar.monthrange(year, month)[1]:
        return None
    if hour > 23 or minute > 59:
        return None
    return date(year, month, day), time(hour, minute)


def _parse_price(value: str) -> Decimal | None:
    text = value.strip()
    if re.fullmatch(_PRICE, text) is None:
        return None
    return Decimal(text)


def _parse_items(value: str) -> list[ParsedWoltItem] | None:
    text = value.strip()
    items = []
    position = 0
    while True:
        match = _ITEM_RE.match(text, position)
        if match is None:
            return None
        quantity = int(match.group(1))
        if quantity < 1:
            return None
        items.append(
            ParsedWoltItem(
                name=match.group(2).strip(),
                quantity=quantity,
                unit_price=Decimal(match.group(3)),
            )
        )
        position = match.end()
        if position == len(text):
            return items


def _resolve_products(
    orders: list[ParsedWoltOrder],
) -> tuple[dict[str, _ResolvedProduct], list[str], list[str]]:
    names: list[str] = []
    for order in orders:
        for item in order.items:
            if item.name not in names:
                names.append(item.name)
    stored = {
        row.name: row
        for row in WoltProduct.objects.filter(name__in=names)
        .select_related("tech_card")
        .prefetch_related(Prefetch("modifiers", queryset=Modifier.objects.select_related("group")))
    }
    candidates = _match_candidates()
    products: dict[str, _ResolvedProduct] = {}
    unmatched: list[str] = []
    problems: list[str] = []
    for name in names:
        row = stored.get(name)
        if row is not None and row.tech_card_id is not None:
            product = _ResolvedProduct(
                tech_card=row.tech_card,
                weight_kg=row.weight_kg,
                modifiers=list(row.modifiers.all()),
            )
        else:
            tech_card = _auto_match(name, candidates)
            if tech_card is None:
                unmatched.append(name)
                continue
            product = _ResolvedProduct(tech_card=tech_card, weight_kg=None)
        errors = order_item_errors(
            product.tech_card,
            product.weight_kg,
            [(modifier, 1) for modifier in product.modifiers],
        )
        if errors:
            problems.append(f"{name}: {' '.join(errors)}")
            continue
        products[name] = product
    return products, unmatched, problems


def _match_candidates() -> dict[int, tuple[TechCard, list[str]]]:
    candidates = {card.pk: (card, [card.name]) for card in TechCard.objects.filter(is_active=True)}
    products = Product.objects.filter(tech_card__is_active=True).values_list(
        "tech_card_id",
        "name_ru",
        "name_en",
        "name_ka",
    )
    for tech_card_id, name_ru, name_en, name_ka in products:
        for name in (name_ru, name_en, name_ka):
            if name:
                candidates[tech_card_id][1].append(name)
    return candidates


def _auto_match(name: str, candidates: dict[int, tuple[TechCard, list[str]]]) -> TechCard | None:
    tokens = _name_tokens(name)
    matched = [
        card
        for card, names in candidates.values()
        if any(_tokens_match(tokens, _name_tokens(candidate)) for candidate in names)
    ]
    if len(matched) != 1:
        return None
    return matched[0]


def _name_tokens(value: str) -> list[str]:
    text = _PARENTHESES_RE.sub(" ", value.casefold().replace("ё", "е"))
    return sorted({word for word in _WORD_RE.findall(text) if word not in _STOP_WORDS})


def _tokens_match(left: list[str], right: list[str]) -> bool:
    if len(left) != len(right) or not left:
        return False
    rest = list(right)
    for word in left:
        hits = [other for other in rest if _words_match(word, other)]
        if not hits:
            return False
        rest.remove(word if word in hits else hits[0])
    return True


def _words_match(left: str, right: str) -> bool:
    if left == right:
        return True
    prefix = 0
    for a, b in zip(left, right):
        if a != b:
            break
        prefix += 1
    shorter = min(len(left), len(right))
    longer = max(len(left), len(right))
    return (prefix >= _STEM_MIN_PREFIX or (prefix >= _STEM_SHORT_PREFIX and prefix == shorter)) and (
        longer - prefix <= _STEM_MAX_ENDING
    )


def _create_order(parsed: ParsedWoltOrder, products: dict[str, _ResolvedProduct], user: User | None) -> None:
    label = f"Wolt #{parsed.order_id}"
    description = [label]
    for item in parsed.items:
        description.append(f"{item.quantity}x {item.name} {item.unit_price} GEL")
    order = CrmOrder.objects.create(
        wolt_order_id=parsed.order_id,
        date=parsed.date,
        time_start=parsed.time_start,
        contact=label,
        fulfillment_type=CrmOrder.FULFILLMENT_PICKUP,
        status=CrmOrder.STATUS_DELIVERED,
        description="\n".join(description),
        cake_price=parsed.price,
        prepayment=parsed.price,
        is_paid=True,
        payment_type=CrmOrder.PAYMENT_WOLT,
        created_by=user,
    )
    for position, item in enumerate(parsed.items):
        product = products[item.name]
        crm_item = CrmOrderItem.objects.create(
            order=order,
            tech_card=product.tech_card,
            quantity=item.quantity,
            weight_kg=product.weight_kg,
            price=item.unit_price * item.quantity,
            position=position,
        )
        for modifier in product.modifiers:
            CrmOrderItemModifier.objects.create(item=crm_item, modifier=modifier, quantity=1)
    sync_order_write_off(order)
    record_crm_order_event(order, CrmOrderEvent.ACTION_CREATED, CrmOrderEvent.SOURCE_ADMIN, user, None)
