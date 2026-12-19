import firebase_admin
from django.conf import settings
from firebase_admin import credentials, messaging

from delivery.models import CourierDevice

_APP = None


def _firebase_app():
    global _APP
    if _APP is None:
        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_FILE)
        _APP = firebase_admin.initialize_app(cred)
    return _APP


def send_to_user(user_id: int, data: dict[str, str]) -> None:
    devices = list(
        CourierDevice.objects.filter(user_id=user_id).exclude(fcm_token="")
    )
    if not devices:
        return
    payload = {key: str(value) for key, value in data.items()}
    messages = [
        messaging.Message(
            data=payload,
            token=device.fcm_token,
            android=messaging.AndroidConfig(priority="high"),
        )
        for device in devices
    ]
    batch = messaging.send_each(messages, app=_firebase_app())
    for device, response in zip(devices, batch.responses):
        if (
            not response.success
            and isinstance(response.exception, messaging.UnregisteredError)
        ):
            device.fcm_token = ""
            device.save(update_fields=["fcm_token"])
