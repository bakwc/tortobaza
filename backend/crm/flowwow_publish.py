from decimal import Decimal

import requests
from django.conf import settings
from django.utils import timezone

from catalog.crop import crop_tuple
from catalog.flowwow import flowwow_composition, flowwow_price
from catalog.image_links import public_image_link
from catalog.models import FlowwowSettings, OptionGroup, Product, ProductFlowwowListing
from crm.models import FlowwowFilling, FlowwowProduct, FlowwowSubcategory
from menu.models import Modifier

_PRODUCTS_URL = "https://apis.flowwow.com/apiseller"
_PRODUCT_TYPE_REGULAR = 1
_MEASURE_GRAM = 2
_MEASURE_CM = 3
_MEASURE_MINUTE = 7
_MANUFACTURER_NAME = "Sweet&Chill"
_MANUFACTURER_COUNTRY_GEORGIA = 7
_GRAMS_PER_KG = Decimal("1000")


def publish_product(product: Product) -> None:
    product = _load(product.pk)
    markup = FlowwowSettings.load().markup_percent
    listings = list(product.flowwow_listings.all())
    live_ids = _live_listing_ids(product, listings) if product.flowwow_publish and product.is_active else set()
    to_publish = [row for row in listings if row.pk in live_ids]
    to_hide = [row for row in listings if row.flowwow_product_id is not None and row.pk not in live_ids]
    to_create = [row for row in to_publish if row.flowwow_product_id is None]
    to_update = [row for row in to_publish if row.flowwow_product_id is not None]
    created = _send_offers("/products/create", product, to_create, markup)
    updated = _send_offers("/products/update", product, to_update, markup)
    _unhide([row for row in to_update if row.pk in updated])
    _hide(to_hide)
    if created or updated:
        _save_fillings(product)


def archive_flowwow_listings(product: Product) -> None:
    for listing in product.flowwow_listings.exclude(flowwow_product_id=None):
        payload = _post("/products/archive", {"offerId": listing.offer_id})
        message = payload.get("message")
        if message:
            raise ValueError(message)


def _load(product_id: int) -> Product:
    return Product.objects.select_related("tech_card", "category").prefetch_related(
        "images",
        "flowwow_listings__option__tech_card",
        "flowwow_listings__option__modifiers",
        "product_option_groups__option_group__options__modifiers",
        "product_option_groups__option_group__options__tech_card",
    ).get(pk=product_id)


def _linked_groups(product: Product) -> list[OptionGroup]:
    links = sorted(product.product_option_groups.all(), key=lambda link: (link.position, link.pk))
    return [link.option_group for link in links]


def _active_options(group: OptionGroup):
    return sorted(
        [option for option in group.options.all() if option.is_active],
        key=lambda option: (option.position, option.pk),
    )


def _live_listing_ids(product: Product, listings: list[ProductFlowwowListing]) -> set[int]:
    by_option = {row.option_id: row for row in listings}
    groups = _linked_groups(product)
    weight_groups = [group for group in groups if group.flowwow_role == OptionGroup.FLOWWOW_ROLE_WEIGHT]
    if weight_groups:
        option_ids = [
            option.pk
            for group in weight_groups
            for option in _active_options(group)
        ]
        return {
            by_option[option_id].pk
            for option_id in option_ids
            if option_id in by_option and by_option[option_id].enabled
        }
    base = by_option.get(None)
    if base is None or not base.enabled:
        return set()
    return {base.pk}


def _send_offers(
    path: str,
    product: Product,
    listings: list[ProductFlowwowListing],
    markup: Decimal,
) -> set[int]:
    if not listings:
        return set()
    titles = [title for title, _modifiers in _filling_rows(product)]
    images = _image_urls(product)
    payload = _post(
        path,
        {"products": [_offer(product, row, titles, images, markup) for row in listings]},
    )
    return _apply_offers(product, listings, payload, titles, markup)


def _offer(
    product: Product,
    listing: ProductFlowwowListing,
    fillings: list[str],
    images: list[str],
    markup: Decimal,
) -> dict:
    option = listing.option
    name = product.name_ru
    price = product.base_price
    if option is not None:
        name = f"{name} {option.name_ru}".strip()
        price = price + option.price_delta
    body = {
        "offerId": listing.offer_id,
        "productType": _PRODUCT_TYPE_REGULAR,
        "subCategoryId": product.category.flowwow_sub_category_id,
        "name": name,
        "price": f"{flowwow_price(price, markup):.2f}",
        "description": product.description_ru,
        "minOrderCount": product.flowwow_min_order,
        "width": {"val": product.flowwow_width_cm, "measure": _MEASURE_CM},
        "height": {"val": product.flowwow_height_cm, "measure": _MEASURE_CM},
        "volume": {"val": _grams(product, listing), "measure": _MEASURE_GRAM},
        "composition": flowwow_composition(product),
        "manufacturerName": _MANUFACTURER_NAME,
        "manufacturerCountry": _MANUFACTURER_COUNTRY_GEORGIA,
        "images": images,
    }
    if product.flowwow_stock is None:
        body["productionTime"] = {"val": product.flowwow_production_minutes, "measure": _MEASURE_MINUTE}
    else:
        body["stock"] = product.flowwow_stock
    if fillings:
        body["filling"] = fillings
    return body


def _grams(product: Product, listing: ProductFlowwowListing) -> int:
    option = listing.option
    weight = product.weight_kg
    if option is not None and option.weight_kg is not None:
        weight = option.weight_kg
    return int((weight * _GRAMS_PER_KG).quantize(Decimal("1")))


def _apply_offers(
    product: Product,
    listings: list[ProductFlowwowListing],
    payload: dict,
    fillings: list[str],
    markup: Decimal,
) -> set[int]:
    errors = {row["offerId"]: row["message"] for row in payload.get("errors") or []}
    saved = {row["offerId"]: row for row in payload.get("data") or []}
    now = timezone.now()
    done: set[int] = set()
    for listing in listings:
        if listing.offer_id in errors:
            listing.last_error = errors[listing.offer_id]
            listing.save(update_fields=["last_error"])
            continue
        row = saved[listing.offer_id]
        if listing.flowwow_product_id is None:
            listing.flowwow_product_id = row["productId"]
        listing.last_error = ""
        listing.synced_at = now
        listing.save(update_fields=["flowwow_product_id", "last_error", "synced_at"])
        _upsert_catalog(product, listing, fillings, markup)
        done.add(listing.pk)
    return done


def _upsert_catalog(
    product: Product,
    listing: ProductFlowwowListing,
    fillings: list[str],
    markup: Decimal,
) -> None:
    subcategory = FlowwowSubcategory.objects.get(sub_category_id=product.category.flowwow_sub_category_id)
    option = listing.option
    tech_card = product.tech_card
    if option is not None and option.tech_card_id is not None:
        tech_card = option.tech_card
    FlowwowProduct.objects.update_or_create(
        product_id=listing.flowwow_product_id,
        defaults={
            "offer_id": listing.offer_id,
            "name": _offer(product, listing, fillings, [], markup)["name"],
            "type": _PRODUCT_TYPE_REGULAR,
            "category_id": subcategory.category_id,
            "sub_category_id": subcategory.sub_category_id,
            "volume_grams": _grams(product, listing),
            "fillings": fillings,
            "is_active": True,
            "is_archived": False,
            "synced_at": listing.synced_at,
            "tech_card": tech_card,
        },
    )


def _save_fillings(product: Product) -> None:
    merged: dict[str, list[Modifier]] = {}
    for title, modifiers in _filling_rows(product):
        bucket = merged.setdefault(title, [])
        seen = {row.pk for row in bucket}
        for modifier in modifiers:
            if modifier.pk not in seen:
                bucket.append(modifier)
                seen.add(modifier.pk)
    for title, modifiers in merged.items():
        filling, _created = FlowwowFilling.objects.get_or_create(title=title)
        filling.modifiers.set(modifiers)


def _filling_rows(product: Product) -> list[tuple[str, list[Modifier]]]:
    rows: list[tuple[str, list[Modifier]]] = []
    for group in _linked_groups(product):
        if group.flowwow_role != OptionGroup.FLOWWOW_ROLE_FILLING:
            continue
        for option in _active_options(group):
            title = option.name_ru.strip()
            if title:
                rows.append((title, list(option.modifiers.all())))
    return rows


def _image_urls(product: Product) -> list[str]:
    base = settings.SITE_URL.rstrip("/")
    if product.flowwow_image:
        return [f"{base}/{settings.MEDIA_URL}{product.flowwow_image.name.lstrip('/')}"]
    urls: list[str] = []
    images = sorted(product.images.all(), key=lambda row: (row.position, row.pk))
    for image in images:
        crop = crop_tuple(image.crop_left, image.crop_top, image.crop_size)
        urls.append(public_image_link(image.image.name, base, crop))
    return urls


def _unhide(listings: list[ProductFlowwowListing]) -> None:
    _set_hidden("/products/unhide", listings)


def _hide(listings: list[ProductFlowwowListing]) -> None:
    _set_hidden("/products/hide", listings)


def _set_hidden(path: str, listings: list[ProductFlowwowListing]) -> None:
    if not listings:
        return
    payload = _post(path, {"offers": [{"offerId": row.offer_id} for row in listings]})
    errors = {row["offerId"]: row["message"] for row in payload.get("errors") or []}
    now = timezone.now()
    for listing in listings:
        if listing.offer_id in errors:
            listing.last_error = errors[listing.offer_id]
            listing.save(update_fields=["last_error"])
            continue
        listing.last_error = ""
        listing.synced_at = now
        listing.save(update_fields=["last_error", "synced_at"])


def _post(path: str, body) -> dict:
    token = settings.FLOWWOW_API_TOKEN.strip('"')
    shop_id = int(settings.FLOWWOW_SHOP_ID.strip('"'))
    response = requests.post(
        f"{_PRODUCTS_URL}{path}",
        params={"shopId": shop_id},
        json=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "*/*",
            "Content-Type": "application/json",
        },
        timeout=60,
    )
    if not response.ok:
        raise requests.HTTPError(
            f"Flowwow {path} {response.status_code}: {response.text}",
            response=response,
        )
    return response.json()
