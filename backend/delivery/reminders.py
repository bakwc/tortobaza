from datetime import datetime, timedelta

from delivery.fcm import send_to_user
from delivery.models import DeliveryTask
from delivery.tasks import pickup_minutes_remaining

_REMINDER_LEAD = timedelta(minutes=30)
_REMINDER_STEP = timedelta(minutes=10)


def send_courier_reminders(now: datetime) -> None:
    tasks = DeliveryTask.objects.exclude(status=DeliveryTask.STATUS_DELIVERED).filter(
        pickup_at__isnull=False,
    )
    for task in tasks:
        start = task.pickup_at - _REMINDER_LEAD
        if now < start:
            continue
        slot = int((now - start) / _REMINDER_STEP)
        if task.last_reminder_slot is not None and slot <= task.last_reminder_slot:
            continue
        send_to_user(
            task.courier_id,
            {
                "type": "reminder",
                "task_id": str(task.pk),
                "order_id": str(task.order_id),
                "minutes_to_pickup": str(pickup_minutes_remaining(task.pickup_at, now)),
            },
        )
        task.last_reminder_slot = slot
        task.save(update_fields=["last_reminder_slot", "updated_at"])
