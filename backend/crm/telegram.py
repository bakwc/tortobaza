import hashlib
import html
import json
import logging
import math
import time as time_module
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.db import OperationalError, transaction
from django.utils import timezone

from accounts.models import UserProfile, chef_identity
from crm.models import CrmOrder, CrmOrderImage, CrmOrderReadyImage, CrmOrderReview
from crm.phone import contact_links
from crm.yandex_maps import cached_yandex_maps_url

logger = logging.getLogger(__name__)

_CONNECT_TIMEOUT = 3
_JSON_READ_TIMEOUT = 5
_MEDIA_READ_TIMEOUT = 15
_LAST_READ_TIMEOUT = 30
_MAX_ATTEMPTS = 3

_TB = ZoneInfo("Asia/Tbilisi")

_PAYMENT_LABELS = {
    CrmOrder.PAYMENT_UNKNOWN: "Неизвестно",
    CrmOrder.PAYMENT_CASH: "Наличные",
    CrmOrder.PAYMENT_TERMINAL: "Терминал",
    CrmOrder.PAYMENT_TBC: "TBC",
    CrmOrder.PAYMENT_BOG: "BOG",
    CrmOrder.PAYMENT_TBANK: "T-Bank",
    CrmOrder.PAYMENT_FLOWWOW: "Flowwow",
    CrmOrder.PAYMENT_WOLT: "Wolt",
    CrmOrder.PAYMENT_CRYPTO: "Криптовалюта",
    CrmOrder.PAYMENT_PAYPAL: "PayPal",
    CrmOrder.PAYMENT_ONLINE: "Онлайн на сайте",
}

_FULFILLMENT_LABELS = {
    CrmOrder.FULFILLMENT_DELIVERY: "Доставка",
    CrmOrder.FULFILLMENT_PICKUP: "Самовывоз",
}

_STATUS_LABELS = {
    CrmOrder.STATUS_UNCONFIRMED: "Не подтвержденный",
    CrmOrder.STATUS_NEW: "Новый",
    CrmOrder.STATUS_IN_WORK: "В работе",
    CrmOrder.STATUS_READY: "Готов",
    CrmOrder.STATUS_CLIENT_APPROVED: "Одобрен клиентом",
    CrmOrder.STATUS_IN_DELIVERY: "В доставке",
    CrmOrder.STATUS_DELIVERED: "Доставлен",
    CrmOrder.STATUS_EATEN_BY_OPOSSUMS: "Поедается Опоссумами",
}

_COOKING_PAST_STATUSES = {
    CrmOrder.STATUS_READY,
    CrmOrder.STATUS_CLIENT_APPROVED,
    CrmOrder.STATUS_IN_DELIVERY,
    CrmOrder.STATUS_DELIVERED,
    CrmOrder.STATUS_EATEN_BY_OPOSSUMS,
}

_STATUS_MARKS = {
    CrmOrder.STATUS_UNCONFIRMED: "⚫",
    CrmOrder.STATUS_NEW: "⚪",
    CrmOrder.STATUS_IN_WORK: "🟠",
    CrmOrder.STATUS_READY: "🟡",
    CrmOrder.STATUS_CLIENT_APPROVED: "🟢",
    CrmOrder.STATUS_IN_DELIVERY: "🟣",
    CrmOrder.STATUS_DELIVERED: "🔵",
    CrmOrder.STATUS_EATEN_BY_OPOSSUMS: "🟣",
}

_READY_PHOTO_APPROVED = {
    CrmOrder.STATUS_CLIENT_APPROVED,
    CrmOrder.STATUS_IN_DELIVERY,
    CrmOrder.STATUS_DELIVERED,
}


def _esc(value: str) -> str:
    return html.escape(value, quote=False)


def _staff_name_html(name: str, url: str | None) -> str:
    if url:
        href = html.escape(url, quote=True)
        return f'<a href="{href}">{_esc(name)}</a>'
    return _esc(name)


def _staff_telegram_suffix(telegram_nick: str | None) -> str:
    if telegram_nick:
        return f" (@{_esc(telegram_nick)})"
    return ""


def _placed_verb(gender: str) -> str:
    if gender == UserProfile.GENDER_MALE:
        return "оформил"
    return "оформила"


def _cooking_phrase(status: str, gender: str) -> str:
    if status in _COOKING_PAST_STATUSES:
        if gender == UserProfile.GENDER_MALE:
            return "приготовил лапками"
        return "приготовила лапками"
    return "готовит лапками"


def _delivery_phrase(status: str, gender: str) -> str:
    if status in (CrmOrder.STATUS_DELIVERED, CrmOrder.STATUS_EATEN_BY_OPOSSUMS):
        if gender == UserProfile.GENDER_MALE:
            return "доставил"
        return "доставила"
    if status == CrmOrder.STATUS_IN_DELIVERY:
        return "доставляет"
    return "назначен"


def crm_order_slot_datetime(order: CrmOrder) -> datetime:
    if order.time_start is None:
        return datetime.combine(order.date, time(0, 0), tzinfo=_TB)
    slot = datetime.combine(order.date, order.time_start, tzinfo=_TB)
    if order.time_start == time(0, 0):
        return slot + timedelta(days=1)
    return slot


def crm_order_in_telegram_window(order: CrmOrder, now: datetime) -> bool:
    slot = crm_order_slot_datetime(order)
    now_tb = now.astimezone(_TB)
    last_allowed_date = now_tb.date()
    if now_tb.time() >= time(16, 0):
        last_allowed_date = now_tb.date() + timedelta(days=1)
    return now_tb - timedelta(days=7) <= slot and order.date <= last_allowed_date


def _weight_kg_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def crm_order_telegram_items(order: CrmOrder) -> list[dict]:
    rows = []
    for item in order.items.all():
        name = item.tech_card.name if item.tech_card_id is not None else ""
        rows.append(
            {
                "name": name,
                "quantity": item.quantity,
                "weight_kg": _weight_kg_text(item.weight_kg),
                "modifiers": [[row.modifier.name, row.quantity] for row in item.modifiers.all()],
                "lines": [line.component.name for line in item.lines.all()],
                "comment": item.comment,
            }
        )
    return rows


def _format_items_html(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["<b>Позиции:</b>"]
    for item in items:
        title = _esc(item["name"])
        if item["quantity"] > 1:
            title = f"{item['quantity']} × {title}"
        if item["weight_kg"] is not None:
            title = f"{title} · {_esc(item['weight_kg'])} кг"
        lines.append(f"• {title}")
        for name, quantity in item["modifiers"]:
            modifier = _esc(name)
            if quantity > 1:
                modifier = f"{modifier} × {quantity}"
            lines.append(f"   {modifier}")
        for name in item["lines"]:
            lines.append(f"   {_esc(name)}")
        if item["comment"]:
            lines.append(f"   {_esc(item['comment'])}")
    return "\n".join(lines)


def build_crm_order_telegram_payload(order: CrmOrder) -> dict:
    images = [[img.id, img.position] for img in order.images.all()]
    payload = {
        "cake_price": str(order.cake_price),
        "delivery_price": str(order.delivery_price),
        "contact": order.contact,
        "contact_e164": None,
        "date": order.date.isoformat(),
        "deleted": order.deleted,
        "delivery_address": order.delivery_address,
        "description": order.description,
        "fulfillment_type": order.fulfillment_type,
        "images": images,
        "items": crm_order_telegram_items(order),
        "is_paid": order.is_paid,
        "status": order.status,
        "nickname": order.nickname,
        "payment_type": order.payment_type,
        "prepayment": str(order.prepayment),
        "taken_by_name": None,
        "taken_by_telegram_url": None,
        "delivered_by_name": None,
        "delivered_by_telegram_url": None,
        "time_end": order.time_end.isoformat() if order.time_end is not None else None,
        "time_start": order.time_start.isoformat() if order.time_start is not None else None,
        "time_lines": "delivery_prep_two_lines",
        "when_ready": order.when_ready,
    }
    links = contact_links(order.contact)
    if links is not None:
        payload["contact_e164"] = links["e164"]
    if order.taken_by_id:
        name, url, _nick, _gender = chef_identity(order.taken_by)
        payload["taken_by_name"] = name
        payload["taken_by_telegram_url"] = url
    if order.created_by_id:
        name, url, _nick, _gender = chef_identity(order.created_by)
        payload["created_by_name"] = name
        payload["created_by_telegram_url"] = url
    if order.delivered_by_id:
        name, url, _nick, _gender = chef_identity(order.delivered_by)
        payload["delivered_by_name"] = name
        payload["delivered_by_telegram_url"] = url
    if (
        order.status != CrmOrder.STATUS_DELIVERED
        and order.status != CrmOrder.STATUS_EATEN_BY_OPOSSUMS
        and order.status != CrmOrder.STATUS_UNCONFIRMED
    ):
        payload["take_in_work_url"] = _crm_order_take_url(order)
    if order.fulfillment_type == CrmOrder.FULFILLMENT_DELIVERY and order.delivery_address:
        yandex_url = cached_yandex_maps_url(order.delivery_address)
        if yandex_url:
            payload["yandex_url"] = yandex_url
    return payload


def crm_order_telegram_hash(order: CrmOrder) -> str:
    payload = build_crm_order_telegram_payload(order)
    payload["html"] = build_crm_order_telegram_html(order)
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _format_money(amount: Decimal) -> str:
    return f"{amount:.2f} ₾"


def format_delivery_route(distance_meters: int, duration_seconds: int) -> str:
    if distance_meters >= 1000:
        km = distance_meters / 1000
        if km == int(km):
            distance = f"{int(km)} км"
        else:
            distance = f"{km:.1f} км"
    else:
        distance = f"{distance_meters} м"
    if duration_seconds < 30:
        minutes = 1
    else:
        minutes = int(duration_seconds / 60 + 0.5)
    return f"{distance}, {minutes} мин"


def _format_slot(order: CrmOrder) -> str:
    date_part = order.date.strftime("%d.%m.%Y")
    if order.when_ready:
        return f"{date_part}, по готовности"
    if order.time_start is None:
        return f"{date_part}, время не указано"
    start = order.time_start.strftime("%H:%M")
    if order.time_end is not None:
        return f"{date_part}, {start} – {order.time_end.strftime('%H:%M')}"
    return f"{date_part}, {start}"


def _prep_lead_minutes(duration_seconds: int | None) -> int:
    if duration_seconds is None:
        return 30
    route_minutes = duration_seconds / 60
    lead = max(30, 1.5 * route_minutes + 7)
    return math.ceil(lead / 5) * 5


def crm_order_prep_datetime(order: CrmOrder) -> datetime | None:
    if order.when_ready or order.time_start is None:
        return None
    lead = _prep_lead_minutes(order.delivery_duration_seconds)
    return crm_order_slot_datetime(order) - timedelta(minutes=lead)


def crm_order_departure_datetime(order: CrmOrder) -> datetime | None:
    if order.fulfillment_type != CrmOrder.FULFILLMENT_DELIVERY:
        return None
    return crm_order_prep_datetime(order)


def notify_prep_time_earlier(order: CrmOrder, minutes: int) -> None:
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CRM_CHAT_ID
    if not token or not chat_id:
        return
    clock = (
        crm_order_slot_datetime(order)
        - timedelta(minutes=_prep_lead_minutes(order.delivery_duration_seconds))
    ).strftime("%H:%M")
    text = (
        f"Время готовности заказа #{order.pk} изменилось, "
        f"стало на {minutes} минут раньше ({clock})"
    )
    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if order.telegram_message_id is not None:
        link = _channel_message_link(chat_id, order.telegram_message_id)
        payload["text"] = f'{text}\n<a href="{link}">исходное сообщение</a>'
        payload["parse_mode"] = "HTML"
        payload["reply_to_message_id"] = order.telegram_message_id
    _telegram_json("sendMessage", payload)


def _format_prep_slot(order: CrmOrder) -> str | None:
    if order.when_ready or order.time_start is None:
        return None
    lead = _prep_lead_minutes(order.delivery_duration_seconds)
    dt = datetime.combine(order.date, order.time_start) - timedelta(minutes=lead)
    return dt.strftime("%d.%m.%Y, %H:%M")


def _format_slot_short(order: CrmOrder) -> str:
    date_part = order.date.strftime("%d.%m")
    if order.when_ready:
        return f"{date_part}, по готовности"
    if order.time_start is None:
        return f"{date_part}, время не указано"
    start = order.time_start.strftime("%H:%M")
    if order.time_end is not None:
        return f"{date_part} {start}–{order.time_end.strftime('%H:%M')}"
    return f"{date_part} {start}"


def _crm_order_view_url(order: CrmOrder) -> str:
    return f"{settings.SITE_URL}/ru/crm?date={order.date.isoformat()}&order={order.pk}"


def _crm_order_edit_url(order: CrmOrder) -> str:
    return f"{settings.SITE_URL}/ru/crm/{order.pk}/edit"


def _crm_order_take_url(order: CrmOrder) -> str:
    return f"{settings.SITE_URL}/ru/crm/{order.pk}/take"


def build_crm_order_telegram_html(order: CrmOrder) -> str:
    lines = []
    if order.deleted:
        lines.append("<b>ОТМЕНЁН</b>")
        lines.append("")
    mark = _STATUS_MARKS[order.status]
    lines.append(f"{mark} <b>CRM заказ #{order.pk}</b>")
    view_href = html.escape(_crm_order_view_url(order), quote=True)
    edit_href = html.escape(_crm_order_edit_url(order), quote=True)
    if (
        order.status == CrmOrder.STATUS_DELIVERED
        or order.status == CrmOrder.STATUS_EATEN_BY_OPOSSUMS
        or order.status == CrmOrder.STATUS_UNCONFIRMED
    ):
        lines.append(f'<a href="{view_href}">смотреть</a> · <a href="{edit_href}">редактировать</a>')
    else:
        take_href = html.escape(_crm_order_take_url(order), quote=True)
        lines.append(
            f'<a href="{view_href}">смотреть</a> · <a href="{edit_href}">редактировать</a> · '
            f'<a href="{take_href}">взять в работу</a>'
        )
    lines.append("")
    lines.append(f"<b>Время доставки:</b> {_esc(_format_slot(order))}")
    prep_slot = _format_prep_slot(order)
    if prep_slot is not None:
        lines.append(f"<b>Приготовить к:</b> {_esc(prep_slot)}")
    lines.append(f"<b>Тип:</b> {_FULFILLMENT_LABELS[order.fulfillment_type]}")
    if order.fulfillment_type == CrmOrder.FULFILLMENT_DELIVERY and order.delivery_address:
        yandex_url = cached_yandex_maps_url(order.delivery_address)
        if yandex_url:
            href = html.escape(yandex_url, quote=True)
            lines.append(f'<b>Адрес:</b> <a href="{href}">{_esc(order.delivery_address)}</a>')
        else:
            lines.append(f"<b>Адрес:</b> {_esc(order.delivery_address)}")
        if (
            order.delivery_distance_meters is not None
            and order.delivery_duration_seconds is not None
        ):
            lines.append(
                "<b>В пути:</b> "
                + _esc(
                    format_delivery_route(
                        order.delivery_distance_meters,
                        order.delivery_duration_seconds,
                    )
                )
            )
    lines.append(f"<b>Получатель:</b> {_esc(order.contact)}")
    links = contact_links(order.contact)
    if links is not None:
        lines.append(_esc(links["e164"]))
        wa_href = html.escape(links["whatsapp"], quote=True)
        lines.append(f'<a href="{wa_href}">WhatsApp</a>')
    if order.nickname:
        lines.append(f"<b>Отправитель:</b> {_esc(order.nickname)}")
    items_html = _format_items_html(crm_order_telegram_items(order))
    if items_html:
        lines.append(items_html)
    if order.description:
        lines.append(f"<b>Описание:</b> {_esc(order.description)}")
    lines.append(f"<b>Цена:</b> {_format_money(order.total_price)}")
    lines.append(f"<b>Предоплата:</b> {_format_money(order.prepayment)}")
    lines.append(f"<b>Оплата:</b> {_PAYMENT_LABELS[order.payment_type]}")
    lines.append(f"<b>Оплачен:</b> {'да' if order.is_paid else 'нет'}")
    lines.append(f"<b>Статус:</b> {mark} {_esc(_STATUS_LABELS[order.status])}")
    if order.created_by_id:
        name, url, nick, gender = chef_identity(order.created_by)
        lines.append(
            f"{_placed_verb(gender)} {_staff_name_html(name, url)}{_staff_telegram_suffix(nick)}"
        )
    if order.taken_by_id:
        name, url, nick, gender = chef_identity(order.taken_by)
        lines.append(
            f"{_staff_name_html(name, url)} {_cooking_phrase(order.status, gender)}"
            f"{_staff_telegram_suffix(nick)}"
        )
    if order.delivered_by_id:
        name, url, nick, gender = chef_identity(order.delivered_by)
        lines.append(
            f"{_staff_name_html(name, url)} {_delivery_phrase(order.status, gender)}"
            f"{_staff_telegram_suffix(nick)}"
        )
    return "\n".join(lines)


def _channel_message_link(chat_id: str, message_id: int) -> str:
    raw = str(chat_id)
    if raw.startswith("-100"):
        internal = raw[4:]
    else:
        internal = raw.lstrip("-")
    return f"https://t.me/c/{internal}/{message_id}"


def _telegram_post(
    method: str,
    read_timeout: int,
    json_body: dict | None,
    data: dict | None,
    files: list[tuple[str, tuple[str, bytes]]] | None,
) -> requests.Response:
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}"
    read_timed_out = False
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        current_read = _LAST_READ_TIMEOUT if read_timed_out or attempt == _MAX_ATTEMPTS else read_timeout
        started = time_module.perf_counter()
        try:
            response = requests.post(
                url,
                json=json_body,
                data=data,
                files=files,
                timeout=(_CONNECT_TIMEOUT, current_read),
            )
        except requests.ConnectTimeout as exc:
            logger.warning(
                "telegram %s attempt=%s elapsed=%.2fs error=%s",
                method,
                attempt,
                time_module.perf_counter() - started,
                exc,
            )
            if attempt == _MAX_ATTEMPTS:
                raise
            continue
        except requests.ReadTimeout as exc:
            logger.warning(
                "telegram %s attempt=%s elapsed=%.2fs error=%s",
                method,
                attempt,
                time_module.perf_counter() - started,
                exc,
            )
            if read_timed_out or attempt == _MAX_ATTEMPTS:
                raise
            read_timed_out = True
            continue
        except requests.ConnectionError as exc:
            logger.warning(
                "telegram %s attempt=%s elapsed=%.2fs error=%s",
                method,
                attempt,
                time_module.perf_counter() - started,
                exc,
            )
            if attempt == _MAX_ATTEMPTS:
                raise
            continue
        logger.info(
            "telegram %s attempt=%s elapsed=%.2fs status=%s",
            method,
            attempt,
            time_module.perf_counter() - started,
            response.status_code,
        )
        return response
    raise RuntimeError(method)


def _telegram_data(method: str, response: requests.Response) -> dict:
    if method in {"editMessageText", "editMessageCaption"} and response.status_code == 400:
        data = response.json()
        if "message is not modified" in data["description"]:
            return data
    response.raise_for_status()
    data = response.json()
    if not data["ok"]:
        raise RuntimeError(data)
    return data


def _telegram_json(method: str, payload: dict) -> dict:
    return _telegram_data(method, _telegram_post(method, _JSON_READ_TIMEOUT, payload, None, None))


def _telegram_multipart(method: str, fields: dict[str, str], files: list[tuple[str, str, bytes]]) -> dict:
    prepared = [(field_name, (filename, content)) for field_name, filename, content in files]
    return _telegram_data(method, _telegram_post(method, _MEDIA_READ_TIMEOUT, None, fields, prepared))


def _read_image(img: CrmOrderImage | CrmOrderReadyImage) -> tuple[str, bytes]:
    img.image.open("rb")
    content = img.image.read()
    img.image.close()
    return Path(img.image.name).name, content


def _media_message_ids(raw: list) -> list[int]:
    ids = []
    for item in raw:
        if isinstance(item, dict):
            ids.append(int(item["message_id"]))
        else:
            ids.append(int(item))
    return ids


def _media_image_ids(raw: list) -> list[int]:
    ids = []
    for item in raw:
        if isinstance(item, dict) and "image_id" in item:
            ids.append(int(item["image_id"]))
    return ids


def _post_photos(order: CrmOrder, chat_id: str) -> list[dict]:
    images = list(order.images.all())
    posted: list[dict] = []
    for i in range(0, len(images), 10):
        chunk = images[i : i + 10]
        if len(chunk) == 1:
            img = chunk[0]
            name, content = _read_image(img)
            method = "sendPhoto"
            fields = {"chat_id": chat_id}
            files = [("photo", name, content)]
        else:
            files = []
            media = []
            for idx, img in enumerate(chunk):
                name, content = _read_image(img)
                attach = f"file{idx}"
                files.append((attach, name, content))
                media.append({"type": "photo", "media": f"attach://{attach}"})
            method = "sendMediaGroup"
            fields = {"chat_id": chat_id, "media": json.dumps(media)}
        try:
            result = _telegram_multipart(method, fields, files)
        except requests.HTTPError as exc:
            if exc.response.status_code != 400:
                raise
            logger.warning(
                "telegram photo skipped order_id=%s files=%s: %s",
                order.pk,
                [img.image.name for img in chunk],
                exc.response.text,
            )
            continue
        if len(chunk) == 1:
            posted.append({"message_id": result["result"]["message_id"], "image_id": chunk[0].id})
            continue
        for img, item in zip(chunk, result["result"], strict=True):
            posted.append({"message_id": item["message_id"], "image_id": img.id})
    return posted


def _ready_photo_approved(order: CrmOrder) -> bool:
    return order.status in _READY_PHOTO_APPROVED


def _ready_photo_caption_key(order: CrmOrder) -> str:
    if order.status == CrmOrder.STATUS_EATEN_BY_OPOSSUMS:
        return "opossums"
    if _ready_photo_approved(order):
        return "approved"
    return "waiting"


def _ready_photo_caption_status_line(order: CrmOrder) -> str:
    key = _ready_photo_caption_key(order)
    if key == "opossums":
        return "🟣 поедается опоссумом"
    if key == "approved":
        return "✅ одобрен"
    return "🟡 ожидает одобрения"


def _stored_ready_photo_caption_key(order: CrmOrder) -> str:
    if order.ready_photos_caption_key:
        return order.ready_photos_caption_key
    if order.ready_photos_approved:
        return "approved"
    return "waiting"


def _ready_photo_caption(order: CrmOrder) -> str:
    href = html.escape(_crm_order_view_url(order), quote=True)
    label = f"#{order.pk} · {order.date.strftime('%d.%m.%Y')}"
    lines = [f'<a href="{href}">{label}</a>', _ready_photo_caption_status_line(order)]
    items = list(order.items.all())
    if items:
        for item in items:
            name = item.tech_card.name if item.tech_card_id is not None else ""
            title = _esc(name)
            if item.quantity > 1:
                title = f"{item.quantity} × {title}"
            weight = _weight_kg_text(item.weight_kg)
            if weight is not None:
                title = f"{title} · {_esc(weight)} кг"
            lines.append(title)
    else:
        parts = [_esc(part) for part in [order.filling.strip(), order.weight.strip()] if part]
        if parts:
            lines.append(" · ".join(parts))
    return "\n".join(lines)


def _post_ready_photos(
    images: list[CrmOrderReadyImage],
    chat_id: str,
    caption: str,
) -> int:
    caption_message_id = 0
    for i in range(0, len(images), 10):
        chunk = images[i : i + 10]
        chunk_caption = caption if i == 0 else ""
        if len(chunk) == 1:
            img = chunk[0]
            name, content = _read_image(img)
            fields = {"chat_id": chat_id}
            if chunk_caption:
                fields["caption"] = chunk_caption
                fields["parse_mode"] = "HTML"
            result = _telegram_multipart("sendPhoto", fields, [("photo", name, content)])
            if i == 0:
                caption_message_id = result["result"]["message_id"]
            continue
        files = []
        media = []
        for idx, img in enumerate(chunk):
            name, content = _read_image(img)
            attach = f"file{idx}"
            files.append((attach, name, content))
            item = {"type": "photo", "media": f"attach://{attach}"}
            if idx == 0 and chunk_caption:
                item["caption"] = chunk_caption
                item["parse_mode"] = "HTML"
            media.append(item)
        result = _telegram_multipart(
            "sendMediaGroup",
            {"chat_id": chat_id, "media": json.dumps(media)},
            files,
        )
        if i == 0:
            caption_message_id = result["result"][0]["message_id"]
    return caption_message_id


def _edit_ready_photo_caption(chat_id: str, message_id: int, caption: str) -> None:
    _telegram_json(
        "editMessageCaption",
        {
            "chat_id": chat_id,
            "message_id": message_id,
            "caption": caption,
            "parse_mode": "HTML",
        },
    )


def sync_ready_photos_to_telegram(order_id: int) -> None:
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_READY_CAKES_CHAT_ID
    if not token or not chat_id:
        return
    with transaction.atomic():
        order = (
            CrmOrder.objects.select_for_update()
            .prefetch_related("ready_images", "items__tech_card")
            .get(pk=order_id)
        )
        approved = _ready_photo_approved(order)
        caption_key = _ready_photo_caption_key(order)
        if order.ready_photos_posted:
            if (
                order.ready_photos_message_id is None
                or _stored_ready_photo_caption_key(order) == caption_key
            ):
                return
            list(order.items.all())
            caption = _ready_photo_caption(order)
            message_id = order.ready_photos_message_id
            images = None
        else:
            images = list(order.ready_images.all())
            if not images:
                return
            list(order.items.all())
            caption = _ready_photo_caption(order)
            message_id = None
    if message_id is not None:
        _edit_ready_photo_caption(chat_id, message_id, caption)
        order.ready_photos_approved = approved
        order.ready_photos_caption_key = caption_key
        order.save(update_fields=["ready_photos_approved", "ready_photos_caption_key", "updated_at"])
        return
    posted_id = _post_ready_photos(images, chat_id, caption)
    order.ready_photos_posted = True
    order.ready_photos_message_id = posted_id
    order.ready_photos_approved = approved
    order.ready_photos_caption_key = caption_key
    order.save(
        update_fields=[
            "ready_photos_posted",
            "ready_photos_message_id",
            "ready_photos_approved",
            "ready_photos_caption_key",
            "updated_at",
        ]
    )


def _delete_media(chat_id: str, media: list) -> None:
    for message_id in _media_message_ids(media):
        _telegram_json("deleteMessage", {"chat_id": chat_id, "message_id": message_id})


def _slot_tuple(order: CrmOrder) -> tuple:
    return (order.date, order.time_start, order.time_end, order.when_ready)


def _posted_slot_tuple(order: CrmOrder) -> tuple:
    return (
        order.telegram_posted_date,
        order.telegram_posted_time_start,
        order.telegram_posted_time_end,
        order.telegram_posted_when_ready,
    )


def _persist_telegram_state(order: CrmOrder, message_id: int, media: list, payload_hash: str) -> None:
    order.telegram_message_id = message_id
    order.telegram_media_ids = media
    order.telegram_payload_hash = payload_hash
    order.telegram_posted_date = order.date
    order.telegram_posted_time_start = order.time_start
    order.telegram_posted_time_end = order.time_end
    order.telegram_posted_when_ready = order.when_ready
    order.telegram_posted_delivery_address = order.delivery_address
    order.telegram_posted_items = crm_order_telegram_items(order)
    order.save(
        update_fields=[
            "telegram_message_id",
            "telegram_media_ids",
            "telegram_payload_hash",
            "telegram_posted_date",
            "telegram_posted_time_start",
            "telegram_posted_time_end",
            "telegram_posted_when_ready",
            "telegram_posted_delivery_address",
            "telegram_posted_items",
            "updated_at",
        ]
    )


def _persist_telegram_state_with_retry(
    order: CrmOrder, message_id: int, media: list, payload_hash: str
) -> None:
    for attempt in range(10):
        try:
            with transaction.atomic():
                _persist_telegram_state(order, message_id, media, payload_hash)
            return
        except OperationalError as exc:
            if "database is locked" not in str(exc) or attempt == 9:
                raise
            time_module.sleep(0.3)


def sync_crm_order_to_telegram(order_id: int) -> None:
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CRM_CHAT_ID
    if not token or not chat_id:
        return
    with transaction.atomic():
        order = (
            CrmOrder.objects.select_for_update()
            .select_related("taken_by", "created_by", "delivered_by")
            .prefetch_related(
                "images",
                "items__tech_card",
                "items__modifiers__modifier",
                "items__lines__ingredient",
                "items__lines__semi_product",
                "items__lines__tech_card",
            )
            .get(pk=order_id)
        )
        list(order.images.all())
        list(order.items.all())
        new_hash = crm_order_telegram_hash(order)
        posted_before = order.telegram_message_id is not None
        if posted_before and order.telegram_payload_hash == new_hash:
            return
        if not posted_before:
            if order.deleted:
                return
            if (
                order.wolt_order_id is not None
                and order.status == CrmOrder.STATUS_DELIVERED
            ):
                return
            now = timezone.now()
            if not crm_order_in_telegram_window(order, now):
                return
    if not posted_before:
        media = _post_photos(order, chat_id)
        text_result = _telegram_json(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": build_crm_order_telegram_html(order),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )
        _persist_telegram_state_with_retry(
            order,
            text_result["result"]["message_id"],
            media,
            new_hash,
        )
        return
    current_image_ids = [img.id for img in order.images.all()]
    stored_image_ids = _media_image_ids(order.telegram_media_ids)
    if current_image_ids != stored_image_ids:
        _delete_media(chat_id, order.telegram_media_ids)
        media = _post_photos(order, chat_id)
    else:
        media = order.telegram_media_ids
    _telegram_json(
        "editMessageText",
        {
            "chat_id": chat_id,
            "message_id": order.telegram_message_id,
            "text": build_crm_order_telegram_html(order),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
    )
    slot_changed = _slot_tuple(order) != _posted_slot_tuple(order)
    if slot_changed:
        link = _channel_message_link(chat_id, order.telegram_message_id)
        _telegram_json(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": (
                    f"время доставки / выдачи поменялось на {_esc(_format_slot_short(order))}\n"
                    f'<a href="{link}">исходное сообщение</a>'
                ),
                "parse_mode": "HTML",
                "reply_to_message_id": order.telegram_message_id,
                "disable_web_page_preview": True,
            },
        )
    address_changed = order.delivery_address != order.telegram_posted_delivery_address
    if address_changed:
        link = _channel_message_link(chat_id, order.telegram_message_id)
        _telegram_json(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": (
                    f"адрес поменялся на {_esc(order.delivery_address)}\n"
                    f'<a href="{link}">исходное сообщение</a>'
                ),
                "parse_mode": "HTML",
                "reply_to_message_id": order.telegram_message_id,
                "disable_web_page_preview": True,
            },
        )
    items = crm_order_telegram_items(order)
    if items != order.telegram_posted_items:
        link = _channel_message_link(chat_id, order.telegram_message_id)
        _telegram_json(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": (
                    f"позиции поменялись:\n{_format_items_html(items)}\n"
                    f'<a href="{link}">исходное сообщение</a>'
                ),
                "parse_mode": "HTML",
                "reply_to_message_id": order.telegram_message_id,
                "disable_web_page_preview": True,
            },
        )
    _persist_telegram_state_with_retry(order, order.telegram_message_id, media, new_hash)


def _review_client_name(order: CrmOrder) -> str:
    if order.client_id is None:
        return ""
    if order.client.name:
        return order.client.name
    if order.client.nickname:
        return order.client.nickname
    return ""


def _review_telegram_text(review: CrmOrderReview) -> str:
    order = review.order
    lines = [f"Отзыв: {review.rating}/5"]
    if review.text:
        lines.append(review.text)
    parts = []
    client_name = _review_client_name(order)
    if client_name:
        parts.append(client_name)
    if order.contact:
        parts.append(order.contact)
    if order.nickname:
        parts.append(order.nickname)
    if parts:
        lines.append("")
        lines.append("Кто оставил: " + " · ".join(parts))
    return "\n".join(lines)


def sync_recent_reviews_to_telegram(now: datetime) -> None:
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_READY_CAKES_CHAT_ID
    if not token or not chat_id:
        return
    local = now.astimezone(_TB)
    start = datetime.combine(local.date() - timedelta(days=2), time.min, tzinfo=_TB)
    reviews = (
        CrmOrderReview.objects.filter(created_at__gte=start)
        .select_related("order", "order__client")
        .order_by("created_at", "id")
    )
    for review in reviews:
        order = review.order
        if order.ready_photos_message_id is None:
            continue
        text = _review_telegram_text(review)
        if review.telegram_message_id is None:
            result = _telegram_json(
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": text,
                    "reply_to_message_id": order.ready_photos_message_id,
                    "disable_web_page_preview": True,
                },
            )
            review.telegram_message_id = result["result"]["message_id"]
            review.save(update_fields=["telegram_message_id"])
            continue
        _telegram_json(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": review.telegram_message_id,
                "text": text,
                "disable_web_page_preview": True,
            },
        )
