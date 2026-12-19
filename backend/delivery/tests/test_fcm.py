from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings

from delivery.fcm import send_to_user
from delivery.models import CourierDevice
from delivery.tests.helpers import make_courier


@override_settings(FIREBASE_CREDENTIALS_FILE="/tmp/firebase.json")
class FcmSendTests(TestCase):
    def test_unregistered_token_is_cleared(self):
        courier = make_courier("courier")
        device = CourierDevice.objects.create(user=courier, fcm_token="dead-token")
        response = MagicMock()
        response.success = False
        from firebase_admin import messaging

        response.exception = messaging.UnregisteredError("gone")
        batch = MagicMock()
        batch.responses = [response]
        with patch("delivery.fcm._firebase_app", return_value=object()):
            with patch("delivery.fcm.messaging.send_each", return_value=batch) as send_each:
                send_to_user(courier.id, {"type": "sync"})
        send_each.assert_called_once()
        device.refresh_from_db()
        self.assertEqual(device.fcm_token, "")
