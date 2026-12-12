import logging

from django.conf import settings
from openai import OpenAI

from crm.google_maps import unwrap_maps_url
from crm.models import ResolvedYandexAddress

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


def cached_yandex_maps_url(address: str) -> str | None:
    cached = ResolvedYandexAddress.objects.filter(address=address).first()
    if cached is None:
        return None
    if cached.yandex_url.startswith("http://") or cached.yandex_url.startswith("https://"):
        return cached.yandex_url
    cached.delete()
    return None


def resolve_yandex_maps_url(address: str) -> str:
    cached = cached_yandex_maps_url(address)
    if cached:
        return cached
    client = OpenAI(api_key=settings.OPENAI_API_KEY)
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
    ResolvedYandexAddress.objects.create(address=address, yandex_url=yandex_url)
    return yandex_url
