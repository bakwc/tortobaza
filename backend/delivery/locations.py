from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User

from delivery.models import CourierLocation

_MERGE_WINDOW = timedelta(seconds=20)


def record_courier_locations(user: User, points: list[dict]) -> None:
    ordered = sorted(points, key=lambda point: point["recorded_at"])
    for point in ordered:
        last = (
            CourierLocation.objects.filter(user=user)
            .order_by("-recorded_at", "-id")
            .first()
        )
        recorded_at = point["recorded_at"]
        lat = Decimal(str(point["lat"])).quantize(Decimal("0.000001"))
        lng = Decimal(str(point["lng"])).quantize(Decimal("0.000001"))
        accuracy = point["accuracy_meters"]
        if last is not None and recorded_at - last.recorded_at < _MERGE_WINDOW:
            last.lat = lat
            last.lng = lng
            last.accuracy_meters = accuracy
            last.recorded_at = recorded_at
            last.save(update_fields=["lat", "lng", "accuracy_meters", "recorded_at"])
            continue
        CourierLocation.objects.create(
            user=user,
            lat=lat,
            lng=lng,
            accuracy_meters=accuracy,
            recorded_at=recorded_at,
        )
