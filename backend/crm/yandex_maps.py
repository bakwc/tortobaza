import logging

from crm.google_maps import unwrap_maps_url
from crm.models import ResolvedYandexAddress, YandexAddressResolveFailure
from tortobaza.ai_budget import openai_client

logger = logging.getLogger(__name__)

YANDEX_MAPS_MODEL = "gpt-6.1-sol"
YANDEX_MAPS_INSTRUCTIONS = (
    "Нам передали адрес для доставки в Батуми. Нужно получить ссылку на место в яндекс-картах. "
    "Учти что адрес дан в текстовом виде и там вообще может быть номер квартиры / название ЖК / что угодно. "
    "А яндекс карты принимают обычно улицу с номером дома, либо чисто ЖК, и если просто туда текст кинуть - не найдут. "
    "Поэтому надо аккуратно резолвить. После всех рассуждений тулов и тд - в конце выдай чисто одну ссылку без другого текста.\n"
    "По возможности предпочитай выдавать ссылку на ЖК или на обьект с именем обьекта. Если нет - тогда просто адрес.\n"
    "Не выдавай ссылку на поиск! Надо выдавать уже на конкретный обьект, чтоб можно было потом навигатор включать и ехать."
)
YANDEX_MAPS_TOOLS = [{"type": "web_search"}]
YANDEX_ADDRESS_RESOLVE_MAX_FAILURES = 3


def cached_yandex_maps_url(address: str) -> str | None:
    cached = ResolvedYandexAddress.objects.filter(address=address).first()
    if cached is None:
        return None
    return cached.yandex_url


def _is_maps_url(value: str) -> bool:
    if " " in value or "\n" in value:
        return False
    return value.startswith("http://") or value.startswith("https://")


def _record_yandex_failure(address: str) -> None:
    failure, created = YandexAddressResolveFailure.objects.get_or_create(
        address=address,
        defaults={"failure_count": 1},
    )
    if not created:
        failure.failure_count += 1
        failure.save(update_fields=["failure_count"])


def resolve_yandex_maps_url(address: str) -> str:
    cached = cached_yandex_maps_url(address)
    if cached:
        return cached
    failure = YandexAddressResolveFailure.objects.filter(address=address).first()
    if failure is not None and failure.failure_count >= YANDEX_ADDRESS_RESOLVE_MAX_FAILURES:
        raise ValueError(f"Yandex resolve blocked for {address!r}")
    client = openai_client("yandex_address", None)
    _record_yandex_failure(address)
    openai_input = unwrap_maps_url(address)
    logger.warning("yandex resolve openai input address=%r input=%r", address, openai_input)
    print(f"yandex resolve openai input address={address!r} input={openai_input!r}", flush=True)
    response = client.responses.create(
        model=YANDEX_MAPS_MODEL,
        instructions=YANDEX_MAPS_INSTRUCTIONS,
        tools=YANDEX_MAPS_TOOLS,
        input=openai_input,
    )
    yandex_url = response.output_text.strip()
    logger.warning("yandex resolve openai output address=%r output=%r", address, yandex_url)
    print(f"yandex resolve openai output address={address!r} output={yandex_url!r}", flush=True)
    if not _is_maps_url(yandex_url):
        YandexAddressResolveFailure.objects.filter(address=address).update(
            failure_count=YANDEX_ADDRESS_RESOLVE_MAX_FAILURES,
        )
        raise ValueError(f"Yandex resolve returned no URL for {address!r}")
    ResolvedYandexAddress.objects.create(address=address, yandex_url=yandex_url)
    YandexAddressResolveFailure.objects.filter(address=address).delete()
    return yandex_url
