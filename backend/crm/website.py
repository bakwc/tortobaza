from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from crm.history import record_crm_order_event, snapshot_crm_order
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderImage, CrmOrderItem, CrmOrderItemModifier
from crm.late_prep_alerts import schedule_crm_order_telegram_sync
from delivery.interface import sync_order_delivery
from inventory.services import sync_order_write_off
from menu.models import Modifier, TechCard
from menu.recipes import order_item_errors
from orders.models import Order, OrderItem

_TB = ZoneInfo("Asia/Tbilisi")

_WEIGHT_GROUPS = frozenset({"weight", "size", "вес", "размер"})
_FILLING_GROUPS = frozenset({"filling", "начинка", "flavor", "flovers bento"})

_PAYMENT_MAP = {
    Order.PAYMENT_PAYPAL: CrmOrder.PAYMENT_ONLINE,
    Order.PAYMENT_CARD: CrmOrder.PAYMENT_ONLINE,
    Order.PAYMENT_CASH: CrmOrder.PAYMENT_CASH,
    Order.PAYMENT_BANK_TRANSFER: CrmOrder.PAYMENT_UNKNOWN,
}

_STATUS_MAP = {
    CrmOrder.STATUS_UNCONFIRMED: Order.STATUS_PENDING,
    CrmOrder.STATUS_NEW: Order.STATUS_PENDING,
    CrmOrder.STATUS_IN_WORK: Order.STATUS_PREPARING,
    CrmOrder.STATUS_READY: Order.STATUS_READY,
    CrmOrder.STATUS_CLIENT_APPROVED: Order.STATUS_READY,
    CrmOrder.STATUS_IN_DELIVERY: Order.STATUS_READY,
    CrmOrder.STATUS_DELIVERED: Order.STATUS_DELIVERED,
    CrmOrder.STATUS_EATEN_BY_OPOSSUMS: Order.STATUS_DELIVERED,
}


def create_crm_order_from_website_order(order: Order) -> CrmOrder | None:
    if order.environment == Order.ENV_DEV:
        return None
    start = timezone.localtime(order.timeslot_start, _TB)
    end = timezone.localtime(order.timeslot_end, _TB)
    weight_parts = _option_names(order, _WEIGHT_GROUPS)
    filling = filling_for_website_order(order)
    product_names = [_item_label(item) for item in order.items.all()]
    nickname = order.customer_instagram or order.customer_telegram
    with transaction.atomic():
        crm_order = CrmOrder.objects.create(
            date=start.date(),
            time_start=start.time().replace(second=0, microsecond=0),
            time_end=end.time().replace(second=0, microsecond=0),
            when_ready=False,
            contact=f"{order.customer_name} {order.customer_phone}".strip(),
            nickname=nickname,
            delivery_address=_format_address(order),
            fulfillment_type=order.fulfillment_type,
            weight=", ".join(weight_parts) if weight_parts else "—",
            filling=filling if filling is not None else ", ".join(product_names),
            description=_build_description(order),
            cake_price=order.total - order.delivery_fee,
            delivery_price=order.delivery_fee,
            prepayment=Decimal("0"),
            is_paid=False,
            status=CrmOrder.STATUS_UNCONFIRMED,
            payment_type=_PAYMENT_MAP[order.payment_method],
            website_order=order,
        )
        _copy_product_images(order, crm_order)
        _create_crm_items(order, crm_order)
        sync_order_write_off(crm_order)
        record_crm_order_event(
            crm_order,
            CrmOrderEvent.ACTION_CREATED,
            CrmOrderEvent.SOURCE_WEBSITE,
            None,
            None,
        )
        schedule_crm_order_telegram_sync(crm_order.pk)
        sync_order_delivery(crm_order.pk)
    return crm_order


def mark_crm_order_paid_for_website_order(order: Order) -> None:
    if order.environment == Order.ENV_DEV:
        return
    with transaction.atomic():
        crm_order = CrmOrder.objects.get(website_order=order)
        before = snapshot_crm_order(crm_order)
        crm_order.is_paid = True
        crm_order.prepayment = crm_order.total_price
        crm_order.save(update_fields=["is_paid", "prepayment", "updated_at"])
        record_crm_order_event(
            crm_order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_WEBSITE,
            None,
            before,
        )
        schedule_crm_order_telegram_sync(crm_order.pk)
        sync_order_delivery(crm_order.pk)


def sync_website_order_status_from_crm(crm_order: CrmOrder) -> None:
    website_order = crm_order.website_order
    if website_order is None:
        return
    mapped = _STATUS_MAP[crm_order.status]
    if website_order.status == mapped:
        return
    website_order.status = mapped
    website_order.save(update_fields=["status"])


def filling_for_website_order(order: Order) -> str | None:
    filling_parts = _option_names(order, _FILLING_GROUPS)
    if not filling_parts:
        return None
    return ", ".join(filling_parts)


def _option_names(order: Order, groups: frozenset[str]) -> list[str]:
    names: list[str] = []
    for item in order.items.all():
        for opt in item.options.all():
            if opt.group_name.casefold() in groups:
                names.append(opt.option_name)
    return names


def _item_label(item: OrderItem) -> str:
    if item.quantity == 1:
        return item.product_name
    return f"{item.product_name} × {item.quantity}"


def _format_address(order: Order) -> str:
    if order.fulfillment_type == Order.FULFILLMENT_PICKUP:
        loc = order.pickup_location
        return f"{loc.name}, {loc.address}"
    addr = order.delivery_address
    parts = [addr.street]
    if addr.building:
        parts.append(addr.building)
    if addr.apartment:
        parts.append(addr.apartment)
    line = ", ".join(parts)
    if addr.city:
        line = f"{line}, {addr.city}"
    if addr.notes:
        line = f"{line} ({addr.notes})"
    return line


def _build_description(order: Order) -> str:
    lines = [f"Сайт заказ #{order.number}"]
    for item in order.items.all():
        line = f"{item.product_name} × {item.quantity} — {item.line_total}"
        options = list(item.options.all())
        if options:
            opt_parts = [f"{o.group_name}: {o.option_name}" for o in options]
            line += f"\n  {', '.join(opt_parts)}"
        if item.comment:
            line += f"\n  {item.comment}"
        lines.append(line)
    if order.customer_email:
        lines.append(f"Email: {order.customer_email}")
    if order.promo_code_id:
        lines.append(f"Промокод: {order.promo_code.code}")
    if order.delivery_fee > 0:
        lines.append(f"Доставка: {order.delivery_fee}")
    if order.comment:
        lines.append(order.comment)
    return "\n".join(lines)


def _create_crm_items(order: Order, crm_order: CrmOrder) -> None:
    items = list(
        order.items.select_related("product__tech_card").prefetch_related(
            "options__option__group",
            "options__option__tech_card",
            "options__option__modifiers",
        )
    )
    for position, item in enumerate(items):
        tech_card = item.product.tech_card if item.product is not None else None
        needs_review = False
        weight_kg = None
        option_tech_cards: dict[int, TechCard] = {}
        modifiers: list[tuple[Modifier, int]] = []
        for opt in item.options.all():
            option = opt.option
            if option is None:
                needs_review = True
                continue
            if not option.group.affects_production:
                continue
            if option.tech_card is not None:
                option_tech_cards[option.tech_card.pk] = option.tech_card
            if option.weight_kg is not None:
                weight_kg = option.weight_kg
            linked = list(option.modifiers.all())
            if not linked and option.tech_card is None and option.weight_kg is None:
                needs_review = True
                continue
            for modifier in linked:
                modifiers.append((modifier, 1))
        if len(option_tech_cards) > 1:
            tech_card = None
        elif option_tech_cards:
            tech_card = next(iter(option_tech_cards.values()))
        if weight_kg is None and item.product is not None:
            weight_kg = item.product.weight_kg
        if tech_card is None:
            modifiers = []
            needs_review = True
        elif tech_card.kind == TechCard.KIND_WEIGHTED and weight_kg is None:
            tech_card = None
            modifiers = []
            needs_review = True
        elif order_item_errors(tech_card, weight_kg, modifiers):
            needs_review = True
        crm_item = CrmOrderItem.objects.create(
            order=crm_order,
            tech_card=tech_card,
            quantity=item.quantity,
            weight_kg=weight_kg,
            price=item.line_total,
            comment=item.comment,
            needs_review=needs_review,
            position=position,
        )
        for modifier, quantity in modifiers:
            CrmOrderItemModifier.objects.create(item=crm_item, modifier=modifier, quantity=quantity)


def _copy_product_images(order: Order, crm_order: CrmOrder) -> None:
    position = 0
    for item in order.items.all():
        product = item.product
        if product is None:
            continue
        for pimg in product.images.all():
            pimg.image.open("rb")
            content = pimg.image.read()
            pimg.image.close()
            name = Path(pimg.image.name).name
            CrmOrderImage.objects.create(
                order=crm_order,
                image=ContentFile(content, name=name),
                position=position,
            )
            position += 1
