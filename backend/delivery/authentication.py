from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from accounts.models import UserProfile
from delivery.models import CourierDevice


class CourierTokenAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get("Authorization")
        if header is None:
            return None
        prefix = "Courier "
        if not header.startswith(prefix):
            return None
        token = header[len(prefix):]
        device = CourierDevice.objects.select_related("user").filter(token=token).first()
        if device is None:
            raise AuthenticationFailed("Invalid courier token.")
        if not device.user.is_active:
            raise AuthenticationFailed("Invalid courier token.")
        if not UserProfile.objects.filter(user_id=device.user_id, is_active_courier=True).exists():
            raise AuthenticationFailed("Invalid courier token.")
        device.last_seen_at = timezone.now()
        device.save(update_fields=["last_seen_at"])
        request.courier_device = device
        return (device.user, device)
