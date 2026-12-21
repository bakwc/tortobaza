import requests
from django.conf import settings

from crm.models import CrmOrder

_SEND_URL = "https://sender.ge/api/send.php"
_TIMEOUT = 10


def send_sms(destination: str, content: str) -> str:
    response = requests.post(
        _SEND_URL,
        data={
            "apikey": settings.SENDER_GE_API_KEY,
            "smsno": 2,
            "destination": destination,
            "content": content,
            "priority": 1,
        },
        timeout=_TIMEOUT,
    )
    response.raise_for_status()
    return response.text


def recipient_sms_destination(order: CrmOrder) -> str | None:
    recipient_phones = [
        phone["value"]
        for phone in order.phones
        if phone["party"] == "recipient" and phone["value"].isdigit()
    ]
    if not recipient_phones:
        return None
    georgian = next((phone for phone in recipient_phones if phone.startswith("995")), None)
    chosen = georgian if georgian is not None else recipient_phones[0]
    if chosen.startswith("995"):
        return chosen[3:]
    return chosen
