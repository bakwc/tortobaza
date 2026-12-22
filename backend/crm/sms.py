import requests
from django.conf import settings
from django.db import transaction

from accounts.models import UserProfile
from crm.models import CrmOrder, CrmOrderSms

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


def schedule_in_delivery_sms(order: CrmOrder) -> None:
    destination = recipient_sms_destination(order)
    phone = (
        UserProfile.objects.filter(user_id=order.delivered_by_id)
        .values_list("phone", flat=True)
        .first()
    )
    if destination is None or phone is None or phone == "":
        return
    content = f"Ваш заказ доставляется, телефон курьера {phone}"

    def send() -> None:
        sms = CrmOrderSms.objects.create(
            order=order,
            sent_by=None,
            destination=destination,
            content=content,
            response="",
        )
        gateway_response = send_sms(destination, content)
        sms.response = gateway_response
        sms.save(update_fields=["response"])

    transaction.on_commit(send)
