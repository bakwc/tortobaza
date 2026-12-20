import hashlib
import hmac
import logging
import re
from datetime import datetime, timedelta
from decimal import Decimal
from enum import IntEnum
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from crm.flowwow_catalog import sync_flowwow_catalog
from crm.history import record_crm_order_event, snapshot_crm_order
from crm.models import (
    CrmOrder,
    CrmOrderEvent,
    CrmOrderImage,
    CrmOrderItem,
    CrmOrderItemModifier,
    FlowwowFilling,
    FlowwowProduct,
    FlowwowSubcategoryTechCard,
)
from crm.late_prep_alerts import schedule_crm_order_telegram_sync
from delivery.interface import sync_order_delivery
from inventory.services import sync_order_write_off
from menu.models import Modifier, TechCard
from menu.recipes import order_item_errors

logger = logging.getLogger(__name__)

_TB = ZoneInfo("Asia/Tbilisi")
_ORDERS_LIST_URL = "https://apis.flowwow.com/apiseller/orders/list"
_ORDERS_VIEW_URL = "https://apis.flowwow.com/apiseller/orders/view"
_ORDERS_ACCEPT_URL = "https://apis.flowwow.com/apiseller/orders/accept"
_ORDERS_COURIER_LEFT_URL = "https://apis.flowwow.com/apiseller/orders/courierLeft"
_ORDERS_FINISH_URL = "https://apis.flowwow.com/apiseller/orders/finish"
_PRODUCT_TYPE_ADDITIONAL = 3


class FlowwowOrderStatus(IntEnum):
    NEW = 1
    ACCEPTED = 2
    FINISHED = 3
    HANDED_TO_DELIVERY = 4
    PHOTO_BEFORE_DELIVERY = 5
    WAITING_PICKUP = 7
    POST_ASSEMBLED = 10
    POST_DELIVERING = 11
    POST_WAITING_PICKUP = 12


_COURIER_ALREADY_LEFT = frozenset({
    FlowwowOrderStatus.HANDED_TO_DELIVERY,
    FlowwowOrderStatus.POST_DELIVERING,
    FlowwowOrderStatus.FINISHED,
})
_DELIVERY_TYPE_PICKUP = 4
_DELIVERY_TIME_ASAP = 1
_DELIVERY_TIME_INTERVAL = 2
_FILLING_PROPERTY_ID = 45
_FILLING_PROPERTY_TITLES = frozenset({"filling", "flavor", "начинка", "вкус"})
_WEIGHT_PROPERTY_TITLES = frozenset({"weight", "size", "вес", "размер"})
_SYNCED_TEXT_FIELDS = (
    ("description", "flowwow_synced_description"),
    ("internal_description", "flowwow_synced_internal_description"),
)
_GRAMS_PER_KG = Decimal("1000")
_WEIGHT_Q = Decimal("0.001")
_WEIGHT_RE = re.compile(
    r"(?<!\w)\d+(?:[.,]\d+)?\s*"
    r"(?:килограмм(?:а|ов)?|кг|грамм(?:а|ов)?|гр|г|kilograms?|kgs?|kg|grams?|gr|g)"
    r"(?!\w)",
    re.IGNORECASE,
)


def verify_webhook_signature(body: bytes, header: str | None) -> bool:
    secret = settings.FLOWWOW_WEBHOOK_SECRET
    if not secret:
        return False
    if header is None or not header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(header, expected)


def log_webhook(payload: dict, body: bytes) -> None:
    order = payload.get("order") or {}
    logger.info(
        "flowwow webhook uuid=%s event=%s shopId=%s order.id=%s body=%s",
        payload.get("uuid"),
        payload.get("event"),
        payload.get("shopId"),
        order.get("id"),
        body.decode("utf-8"),
    )


def sync_flowwow_order_status_from_crm(crm_order: CrmOrder, previous_status: str) -> None:
    if crm_order.flowwow_order_id is None:
        return
    if crm_order.status == previous_status:
        return
    if (
        previous_status == CrmOrder.STATUS_UNCONFIRMED
        and crm_order.status == CrmOrder.STATUS_NEW
    ):
        _post_order_action(_ORDERS_ACCEPT_URL, crm_order.flowwow_order_id)
        return
    if crm_order.status == CrmOrder.STATUS_IN_DELIVERY:
        _post_order_action(_ORDERS_COURIER_LEFT_URL, crm_order.flowwow_order_id)
        return
    if crm_order.status not in (CrmOrder.STATUS_DELIVERED, CrmOrder.STATUS_EATEN_BY_OPOSSUMS):
        return
    _post_order_action(_ORDERS_FINISH_URL, crm_order.flowwow_order_id)


def _status_already_applied(url: str, order_id: int, status_code: int) -> bool:
    if url == _ORDERS_FINISH_URL and status_code == 409:
        return _fetch_order(order_id)["status"] == FlowwowOrderStatus.FINISHED
    if url == _ORDERS_COURIER_LEFT_URL and status_code in (401, 409):
        return _fetch_order(order_id)["status"] in _COURIER_ALREADY_LEFT
    return False


def _post_order_action(url: str, order_id: int) -> None:
    token = settings.FLOWWOW_API_TOKEN.strip('"')
    for attempt in range(3):
        try:
            response = requests.post(
                url,
                json={"orderId": order_id},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "*/*",
                    "Content-Type": "application/json",
                },
                timeout=60,
            )
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
            continue
        if response.status_code == 400 and url == _ORDERS_ACCEPT_URL:
            logger.warning(
                "flowwow accept skipped order_id=%s body=%s",
                order_id,
                response.text,
            )
            return
        if _status_already_applied(url, order_id, response.status_code):
            logger.warning(
                "flowwow status skipped order_id=%s url=%s body=%s",
                order_id,
                url,
                response.text,
            )
            return
        if response.status_code == 429 or response.status_code >= 500:
            if attempt == 2:
                response.raise_for_status()
            continue
        response.raise_for_status()
        return


def process_flowwow_webhook(payload: dict) -> None:
    event = payload["event"]
    if event == "order.paid":
        item = _fetch_order(payload["order"]["id"])
        with transaction.atomic():
            crm_order = _upsert_crm_order(item)
            schedule_crm_order_telegram_sync(crm_order.pk)
            sync_order_delivery(crm_order.pk)
        return
    if event == "order.cancelled":
        item = _fetch_order(payload["order"]["id"])
        with transaction.atomic():
            crm_order = _upsert_crm_order(item)
            before = snapshot_crm_order(crm_order)
            crm_order.deleted = True
            crm_order.save(update_fields=["deleted", "updated_at"])
            record_crm_order_event(
                crm_order,
                CrmOrderEvent.ACTION_DELETED,
                CrmOrderEvent.SOURCE_FLOWWOW,
                None,
                before,
            )
            schedule_crm_order_telegram_sync(crm_order.pk)
            sync_order_delivery(crm_order.pk)


def sync_flowwow_orders() -> None:
    now = timezone.now().astimezone(_TB)
    cutoff = now - timedelta(hours=24)
    cutoff_ts = int(cutoff.timestamp())
    items = _fetch_orders()
    logger.info(
        "flowwow sync now=%s cutoff=%s fetched=%s",
        now.isoformat(),
        cutoff.isoformat(),
        len(items),
    )
    print(
        f"flowwow sync now={now.isoformat()} cutoff={cutoff.isoformat()} fetched={len(items)}",
        flush=True,
    )
    kept: list[dict] = []
    for item in items:
        created = datetime.fromtimestamp(item["createdDate"], tz=_TB)
        delivery = datetime.fromtimestamp(item["deliveryDateFrom"], tz=_TB)
        logger.info(
            "flowwow order id=%s created=%s delivery_date=%s status=%s",
            item["id"],
            created.isoformat(),
            delivery.date().isoformat(),
            item["status"],
        )
        print(
            f"flowwow order id={item['id']} created={created.isoformat()} "
            f"delivery_date={delivery.date().isoformat()} status={item['status']}",
            flush=True,
        )
        if item["createdDate"] < cutoff_ts and item["deliveryDateFrom"] < cutoff_ts:
            logger.info(
                "flowwow order id=%s skipped created and delivery older than 24h",
                item["id"],
            )
            print(
                f"flowwow order id={item['id']} skipped created and delivery older than 24h",
                flush=True,
            )
            continue
        kept.append(item)
    logger.info("flowwow after filter kept=%s skipped=%s", len(kept), len(items) - len(kept))
    print(
        f"flowwow after filter kept={len(kept)} skipped={len(items) - len(kept)}",
        flush=True,
    )
    for item in kept:
        _upsert_crm_order(item)


def _fetch_orders() -> list[dict]:
    shop_id = int(settings.FLOWWOW_SHOP_ID.strip('"'))
    token = settings.FLOWWOW_API_TOKEN.strip('"')
    logger.info("flowwow fetch shopId=%s", shop_id)
    print(f"flowwow fetch shopId={shop_id}", flush=True)
    response = requests.get(
        _ORDERS_LIST_URL,
        params={"shopId": shop_id},
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "*/*",
        },
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    items = payload["items"]
    logger.info("flowwow response total=%s items=%s", payload.get("total"), len(items))
    print(f"flowwow response total={payload.get('total')} items={len(items)}", flush=True)
    return items


def _fetch_order(order_id: int) -> dict:
    shop_id = int(settings.FLOWWOW_SHOP_ID.strip('"'))
    token = settings.FLOWWOW_API_TOKEN.strip('"')
    logger.info("flowwow fetch order shopId=%s orderId=%s", shop_id, order_id)
    print(f"flowwow fetch order shopId={shop_id} orderId={order_id}", flush=True)
    response = requests.get(
        _ORDERS_VIEW_URL,
        params={"shopId": shop_id, "orderId": order_id},
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "*/*",
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json()


def _mapped_crm_status(flowwow_status: int) -> str | None:
    if flowwow_status == FlowwowOrderStatus.NEW:
        return CrmOrder.STATUS_UNCONFIRMED
    return None


def _apply_synced_text(crm_order: CrmOrder | None, fields: dict) -> None:
    if crm_order is None:
        for field_name, snapshot_name in _SYNCED_TEXT_FIELDS:
            fields[snapshot_name] = fields[field_name]
        return
    for field_name, snapshot_name in _SYNCED_TEXT_FIELDS:
        incoming = fields.pop(field_name)
        if getattr(crm_order, field_name) == getattr(crm_order, snapshot_name):
            fields[field_name] = incoming
            fields[snapshot_name] = incoming


def _flowwow_sync_frozen(crm_order: CrmOrder) -> bool:
    if crm_order.status != CrmOrder.STATUS_UNCONFIRMED:
        return True
    return crm_order.events.filter(
        source__in=(CrmOrderEvent.SOURCE_CRM, CrmOrderEvent.SOURCE_ADMIN),
    ).exists()


def _upsert_crm_order(item: dict) -> CrmOrder:
    crm_order = CrmOrder.objects.filter(flowwow_order_id=item["id"]).first()
    if crm_order is not None and _flowwow_sync_frozen(crm_order):
        return crm_order
    fields = _crm_fields(item)
    before = None if crm_order is None else snapshot_crm_order(crm_order)
    _apply_synced_text(crm_order, fields)
    if crm_order is None:
        crm_order = CrmOrder.objects.create(
            flowwow_order_id=item["id"],
            status=CrmOrder.STATUS_UNCONFIRMED,
            **fields,
        )
        action = CrmOrderEvent.ACTION_CREATED
        logger.info("flowwow order id=%s created crm_id=%s", item["id"], crm_order.pk)
        print(f"flowwow order id={item['id']} created crm_id={crm_order.pk}", flush=True)
    else:
        for name, value in fields.items():
            setattr(crm_order, name, value)
        update_fields = [*fields, "updated_at"]
        mapped_status = _mapped_crm_status(item["status"])
        if mapped_status is not None:
            crm_order.status = mapped_status
            update_fields.append("status")
        crm_order.save(update_fields=update_fields)
        action = CrmOrderEvent.ACTION_UPDATED
        logger.info("flowwow order id=%s updated crm_id=%s", item["id"], crm_order.pk)
        print(f"flowwow order id={item['id']} updated crm_id={crm_order.pk}", flush=True)
    _sync_images(crm_order, item)
    try:
        _sync_items(crm_order, item)
    except Exception:
        logger.exception(
            "flowwow items failed order_id=%s crm_id=%s",
            item["id"],
            crm_order.pk,
        )
    sync_order_write_off(crm_order)
    record_crm_order_event(
        crm_order,
        action,
        CrmOrderEvent.SOURCE_FLOWWOW,
        None,
        before,
    )
    return crm_order


def _sync_items(crm_order: CrmOrder, item: dict) -> None:
    with transaction.atomic():
        _replace_items(crm_order, item)


def _replace_items(crm_order: CrmOrder, item: dict) -> None:
    products = item["products"]
    catalog = _catalog_for(products)
    crm_order.items.all().delete()
    created: list[CrmOrderItem] = []
    for position, product in enumerate(products):
        if product["type"] == _PRODUCT_TYPE_ADDITIONAL:
            continue
        created.append(_create_item(crm_order, product, catalog.get(product["productId"]), position))
    if not created or created[0].tech_card_id is None:
        return
    for modifier in _extra_modifiers(products, catalog):
        CrmOrderItemModifier.objects.create(item=created[0], modifier=modifier, quantity=1)
    first = created[0]
    pairs = [(row.modifier, row.quantity) for row in first.modifiers.select_related("modifier__group")]
    if order_item_errors(first.tech_card, first.weight_kg, pairs):
        first.needs_review = True
        first.save(update_fields=["needs_review"])


def _catalog_for(products: list[dict]) -> dict[int, FlowwowProduct]:
    ids = [product["productId"] for product in products]
    found = _load_catalog(ids)
    missing = [
        product["productId"]
        for product in products
        if product["type"] != _PRODUCT_TYPE_ADDITIONAL and product["productId"] not in found
    ]
    if missing:
        sync_flowwow_catalog()
        found = _load_catalog(ids)
    return found


def _load_catalog(ids: list[int]) -> dict[int, FlowwowProduct]:
    rows = FlowwowProduct.objects.filter(product_id__in=ids).select_related("tech_card").prefetch_related(
        Prefetch("modifiers", queryset=Modifier.objects.select_related("group")),
    )
    return {row.product_id: row for row in rows}


def _create_item(
    crm_order: CrmOrder,
    product: dict,
    catalog_row: FlowwowProduct | None,
    position: int,
) -> CrmOrderItem:
    tech_card, volume_grams = _item_tech_card(catalog_row)
    filling_modifiers, filling_review = _filling_modifiers(product)
    modifiers: list[tuple[Modifier, int]] = []
    if tech_card is not None and catalog_row is not None:
        for modifier in catalog_row.modifiers.all():
            modifiers.append((modifier, 1))
        for modifier in filling_modifiers:
            modifiers.append((modifier, 1))
    weight_kg = _item_weight(tech_card, volume_grams)
    needs_review = tech_card is None or filling_review
    if order_item_errors(tech_card, weight_kg, modifiers):
        needs_review = True
    crm_item = CrmOrderItem.objects.create(
        order=crm_order,
        tech_card=tech_card,
        quantity=product["count"],
        weight_kg=weight_kg,
        price=Decimal(product["price"]) * product["count"],
        needs_review=needs_review,
        position=position,
    )
    for modifier, quantity in modifiers:
        CrmOrderItemModifier.objects.create(item=crm_item, modifier=modifier, quantity=quantity)
    return crm_item


def _item_tech_card(catalog_row: FlowwowProduct | None) -> tuple[TechCard | None, int | None]:
    if catalog_row is None:
        return None, None
    volume_grams = catalog_row.volume_grams
    if catalog_row.tech_card_id is not None:
        return catalog_row.tech_card, volume_grams
    if volume_grams is None:
        return None, None
    rule = (
        FlowwowSubcategoryTechCard.objects.filter(
            sub_category_id=catalog_row.sub_category_id,
            volume_grams=volume_grams,
        )
        .select_related("tech_card")
        .first()
    )
    if rule is None:
        return None, volume_grams
    return rule.tech_card, volume_grams


def _item_weight(tech_card: TechCard | None, volume_grams: int | None) -> Decimal | None:
    if tech_card is None or tech_card.kind != TechCard.KIND_WEIGHTED or volume_grams is None:
        return None
    return (Decimal(volume_grams) / _GRAMS_PER_KG).quantize(_WEIGHT_Q)


def _filling_modifiers(product: dict) -> tuple[list[Modifier], bool]:
    titles = _filling_titles(product)
    if not titles:
        return [], True
    modifiers: list[Modifier] = []
    needs_review = False
    for title in titles:
        filling, _created = FlowwowFilling.objects.get_or_create(title=title)
        linked = list(filling.modifiers.select_related("group"))
        if not linked:
            needs_review = True
            continue
        modifiers.extend(linked)
    return modifiers, needs_review


def _filling_titles(product: dict) -> list[str]:
    values: list[str] = []
    for prop in product.get("selectedProperties") or []:
        title = prop["propertyTitle"].strip().casefold()
        if prop["propertyId"] == _FILLING_PROPERTY_ID or title in _FILLING_PROPERTY_TITLES:
            value = prop["valueTitle"].strip().casefold()
            if value and value not in values:
                values.append(value)
    return values


def _extra_modifiers(products: list[dict], catalog: dict[int, FlowwowProduct]) -> list[Modifier]:
    modifiers: list[Modifier] = []
    for product in products:
        if product["type"] != _PRODUCT_TYPE_ADDITIONAL:
            continue
        row = catalog.get(product["productId"])
        if row is None:
            continue
        modifiers.extend(row.modifiers.all())
    return modifiers


def _crm_fields(item: dict) -> dict:
    start = datetime.fromtimestamp(item["deliveryDateFrom"], tz=_TB)
    end = datetime.fromtimestamp(item["deliveryDateTo"], tz=_TB)
    time_type = item["deliveryTimeType"]
    if time_type == _DELIVERY_TIME_INTERVAL:
        time_start = start.time().replace(second=0, microsecond=0)
        time_end = end.time().replace(second=0, microsecond=0)
        when_ready = False
    elif time_type == _DELIVERY_TIME_ASAP:
        time_start = None
        time_end = None
        when_ready = True
    else:
        time_start = None
        time_end = None
        when_ready = False
    if item["deliveryType"] == _DELIVERY_TYPE_PICKUP:
        fulfillment_type = CrmOrder.FULFILLMENT_PICKUP
    else:
        fulfillment_type = CrmOrder.FULFILLMENT_DELIVERY
    products = item["products"]
    cake_price = sum(
        (Decimal(product["price"]) * product["count"] for product in products),
        Decimal("0.00"),
    )
    fields = {
        "date": start.date(),
        "time_start": time_start,
        "time_end": time_end,
        "when_ready": when_ready,
        "contact": _contact(item),
        "delivery_address": item["address"],
        "fulfillment_type": fulfillment_type,
        "weight": _weight(products),
        "filling": _filling(products),
        "description": _description(item),
        "internal_description": item["shopAdditionalInfo"] or "",
        "cake_price": cake_price,
        "prepayment": cake_price,
        "is_paid": True,
        "payment_type": CrmOrder.PAYMENT_FLOWWOW,
    }
    delivery_price = _delivery_price(item)
    if delivery_price is not None:
        fields["delivery_price"] = delivery_price
    return fields


def _delivery_price(item: dict) -> Decimal | None:
    cost_details = item.get("costDetails")
    if not isinstance(cost_details, dict):
        return None
    delivery = cost_details.get("delivery")
    if not isinstance(delivery, dict) or "value" not in delivery or delivery["value"] is None:
        return None
    return Decimal(str(delivery["value"]))


def _contact(item: dict) -> str:
    person = item["recipient"] if item.get("recipient") is not None else item.get("user")
    return _person_label(person)


def _person_label(person: dict | None) -> str:
    if person is None:
        return ""
    return f"{person.get('name') or ''} {person.get('phone') or ''}".strip()


def _filling(products: list[dict]) -> str:
    values: list[str] = []
    for product in products:
        if product["type"] == _PRODUCT_TYPE_ADDITIONAL:
            continue
        for prop in product.get("selectedProperties") or []:
            title = prop["propertyTitle"].strip().casefold()
            if prop["propertyId"] == _FILLING_PROPERTY_ID or title in _FILLING_PROPERTY_TITLES:
                _append_unique(values, prop["valueTitle"].strip())
    return ", ".join(values) if values else "—"


def _weight(products: list[dict]) -> str:
    values: list[str] = []
    for product in products:
        if product["type"] == _PRODUCT_TYPE_ADDITIONAL:
            continue
        properties = product.get("selectedProperties") or []
        property_weights = [
            prop["valueTitle"].strip()
            for prop in properties
            if prop["propertyTitle"].strip().casefold() in _WEIGHT_PROPERTY_TITLES
        ]
        if property_weights:
            for value in property_weights:
                _append_unique(values, value)
            continue
        for text in (product["name"], product.get("description") or ""):
            match = _WEIGHT_RE.search(text)
            if match is not None:
                _append_unique(values, match.group().strip())
                break
    return ", ".join(values) if values else "—"


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def _description(item: dict) -> str:
    lines = [f"Flowwow #{item['id']}"]
    for product in item["products"]:
        line = f"{product['name']} × {product['count']} — {product['price']}"
        props = product.get("selectedProperties") or []
        if props:
            opt_parts = [f"{p['propertyTitle']}: {p['valueTitle']}" for p in props]
            line += f"\n  {', '.join(opt_parts)}"
        lines.append(line)
    message = item.get("message") or ""
    if message:
        lines.append(f"Открытка: {message}")
    user = item.get("user")
    if user:
        lines.append(f"Покупатель: {_person_label(user)}")
    comment = item.get("comment") or ""
    if comment:
        lines.append(comment)
    courier = item.get("courierInfo") or ""
    if courier:
        lines.append(f"Курьеру: {courier}")
    return "\n".join(lines)


def _sync_images(crm_order: CrmOrder, item: dict) -> None:
    urls: list[str] = []
    seen: set[str] = set()
    for product in item["products"]:
        for url in product.get("images") or []:
            if url in seen:
                continue
            seen.add(url)
            urls.append(url)
    existing = {
        image.source_url: image
        for image in crm_order.images.exclude(source_url=None)
    }
    wanted = set(urls)
    for url, image in existing.items():
        if url not in wanted:
            image.delete()
    last = crm_order.images.order_by("-position").first()
    next_position = last.position + 1 if last else 0
    remaining = {
        image.source_url: image
        for image in crm_order.images.exclude(source_url=None)
    }
    for url in urls:
        if url in remaining:
            continue
        name = Path(urlparse(url).path).name
        CrmOrderImage.objects.create(
            order=crm_order,
            image=ContentFile(_download_image(url), name=name),
            position=next_position,
            source_url=url,
        )
        next_position += 1


def _download_image(url: str) -> bytes:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.content
