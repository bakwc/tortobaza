from __future__ import annotations

import re

from django.db.models import Count

from crm import models as crm_models
from crm.phone import extract_phones

_GENERIC_NAMES = {"флао", "флоу", "сайт", "вотсап", "смм", "инст"}
_LABEL_WORDS = {
    "номер",
    "телефон",
    "телефона",
    "получатель",
    "получателя",
    "мессенджер",
    "мессенджеры",
    "ватсап",
    "вотсап",
    "whatsapp",
}
_DISTINCTIVE_LENGTH = 10
_NICKNAME_LENGTH = 4


def _append_match_phone(value: str, found: list[str], seen: set[str]) -> None:
    digits = re.sub(r"\D", "", value)
    if len(digits) < 9:
        return
    phone = digits[-9:]
    if phone in seen:
        return
    seen.add(phone)
    found.append(phone)


def order_phones(order: crm_models.CrmOrder) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for entry in order.phones:
        value = entry["value"]
        if value.startswith("tg:"):
            continue
        _append_match_phone(value, found, seen)
    for text in (order.contact, order.nickname):
        for digits in extract_phones(text):
            _append_match_phone(digits, found, seen)
    return found


def name_key(value: str) -> str:
    lowered = value.lower().replace("ё", "е")
    words = re.findall(r"[a-zа-я0-9]+", lowered)
    kept = [word for word in words if not word.isdigit() and word not in _LABEL_WORDS]
    normalized = re.sub(r"\d+", "", "".join(kept))
    if normalized in _GENERIC_NAMES or len(normalized) < _DISTINCTIVE_LENGTH:
        return ""
    return normalized


def nickname_key(value: str) -> str:
    normalized = re.sub(r"[^a-zа-я0-9]+", "", value.lower().replace("ё", "е"))
    if normalized in _GENERIC_NAMES or len(normalized) < _NICKNAME_LENGTH:
        return ""
    return normalized


def _label(value: str) -> str:
    text = re.sub(r"\d{7,}", " ", value)
    return re.sub(r"\s+", " ", text).strip(" ,.-+")



def phone_match_key(value: str) -> str | None:
    if value.startswith("tg:"):
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) < 9:
        return None
    return digits[-9:]


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _append_phone(items: list[str], value: str) -> None:
    if not value:
        return
    key = phone_match_key(value)
    if key is None:
        stored = value.lower() if value.startswith("tg:") else value
        for existing in items:
            existing_stored = existing.lower() if existing.startswith("tg:") else existing
            if existing_stored == stored:
                return
        items.append(value)
        return
    for existing in items:
        if phone_match_key(existing) == key:
            return
    items.append(value)


def order_phone_values(order: crm_models.CrmOrder) -> list[str]:
    values: list[str] = []
    for entry in order.phones:
        _append_phone(values, entry["value"])
    for text in (order.contact, order.nickname):
        for digits in extract_phones(text):
            _append_phone(values, digits)
    return values


def order_name_values(order: crm_models.CrmOrder) -> list[str]:
    values: list[str] = []
    for source in (order.contact, order.nickname):
        _append_unique(values, _label(source))
    return values


def order_nickname_values(order: crm_models.CrmOrder) -> list[str]:
    values: list[str] = []
    _append_unique(values, order.nickname.strip())
    return values


def _client_phone_keys(client: crm_models.Client) -> set[str]:
    keys: set[str] = set()
    for value in client.phones:
        key = phone_match_key(value)
        if key is not None:
            keys.add(key)
    return keys


def _client_name_keys(client: crm_models.Client) -> set[str]:
    keys: set[str] = set()
    for source in (client.name, client.nickname, *client.names, *client.nicknames):
        key = name_key(source)
        if key:
            keys.add(key)
    return keys


def _client_nickname_keys(client: crm_models.Client) -> set[str]:
    keys: set[str] = set()
    for source in (client.nickname, *client.nicknames):
        key = nickname_key(source)
        if key:
            keys.add(key)
    return keys


def matching_clients(order: crm_models.CrmOrder) -> list[crm_models.Client]:
    order_keys = set(order_phones(order))
    order_names = set()
    for source in (order.contact, order.nickname):
        key = name_key(source)
        if key:
            order_names.add(key)
    order_nick = nickname_key(order.nickname)
    matched: list[crm_models.Client] = []
    for client in crm_models.Client.objects.order_by("id"):
        if order_keys and order_keys & _client_phone_keys(client):
            matched.append(client)
            continue
        if order_names and order_names & _client_name_keys(client):
            matched.append(client)
            continue
        if order_nick and order_nick in _client_nickname_keys(client):
            matched.append(client)
    return matched


def expand_client(client: crm_models.Client, order: crm_models.CrmOrder) -> None:
    names = list(client.names)
    nicknames = list(client.nicknames)
    phones = list(client.phones)
    for value in order_name_values(order):
        _append_unique(names, value)
    for value in order_nickname_values(order):
        _append_unique(nicknames, value)
    for value in order_phone_values(order):
        _append_phone(phones, value)
    if client.name == "":
        if names:
            client.name = names[0]
        elif nicknames:
            client.name = nicknames[0]
    if client.nickname == "" and nicknames:
        client.nickname = nicknames[0]
    client.names = names
    client.nicknames = nicknames
    client.phones = phones
    client.save(update_fields=["name", "nickname", "names", "nicknames", "phones", "updated_at"])


def merge_clients(clients: list[crm_models.Client]) -> crm_models.Client:
    survivor = clients[0]
    names = list(survivor.names)
    nicknames = list(survivor.nicknames)
    phones = list(survivor.phones)
    notes = survivor.notes
    name = survivor.name
    nickname = survivor.nickname
    for other in clients[1:]:
        if name == "" and other.name:
            name = other.name
        if nickname == "" and other.nickname:
            nickname = other.nickname
        for value in other.names:
            _append_unique(names, value)
        for value in other.nicknames:
            _append_unique(nicknames, value)
        for value in other.phones:
            _append_phone(phones, value)
        if other.notes:
            if notes == "":
                notes = other.notes
            elif other.notes not in notes:
                notes = f"{notes}\n{other.notes}"
        crm_models.CrmOrder.objects.filter(client_id=other.id).update(client_id=survivor.id)
        other.delete()
    survivor.name = name
    survivor.nickname = nickname
    survivor.names = names
    survivor.nicknames = nicknames
    survivor.phones = phones
    survivor.notes = notes
    survivor.save(
        update_fields=["name", "nickname", "names", "nicknames", "phones", "notes", "updated_at"]
    )
    return survivor


def attach_order_to_client(order: crm_models.CrmOrder) -> crm_models.Client:
    matches = matching_clients(order)
    if not matches:
        client = crm_models.Client.objects.create()
    elif len(matches) == 1:
        client = matches[0]
    else:
        client = merge_clients(matches)
    expand_client(client, order)
    if order.client_id != client.id:
        crm_models.CrmOrder.objects.filter(pk=order.pk).update(client_id=client.id)
        order.client_id = client.id
    order.client = client
    return client


def backfill_clients() -> None:
    for order in crm_models.CrmOrder.objects.order_by("date", "id").defer(
        "review_token",
        "ready_photos_caption_key",
        "is_problem",
        "wolt_order_id",
    ):
        attach_order_to_client(order)


def client_order_counts(order_ids: list[int]) -> dict[int, int | None]:
    counts: dict[int, int | None] = {order_id: None for order_id in order_ids}
    if not order_ids:
        return counts
    rows = list(crm_models.CrmOrder.objects.filter(id__in=order_ids).values("id", "client_id"))
    client_ids = {row["client_id"] for row in rows if row["client_id"] is not None}
    live_counts = {
        row["client_id"]: row["total"]
        for row in crm_models.CrmOrder.objects.filter(deleted=False, client_id__in=client_ids)
        .values("client_id")
        .annotate(total=Count("id"))
    }
    for row in rows:
        client_id = row["client_id"]
        if client_id is None:
            counts[row["id"]] = None
        else:
            counts[row["id"]] = live_counts.get(client_id, 0)
    return counts


def client_orders(order_id: int) -> list[crm_models.CrmOrder]:
    order = crm_models.CrmOrder.objects.get(pk=order_id)
    if order.client_id is None:
        return []
    return list(
        crm_models.CrmOrder.objects.filter(client_id=order.client_id, deleted=False).order_by(
            "-date", "-id"
        )
    )
