import threading

from django.contrib.auth.models import User
from django.db import transaction

from delivery.models import DeliveryTask


def _start_order_sync(order_id: int) -> None:
    from delivery.tasks import sync_order

    threading.Thread(
        target=sync_order,
        args=(order_id,),
        daemon=True,
    ).start()


def schedule_order_sync(order_id: int) -> None:
    transaction.on_commit(lambda: _start_order_sync(order_id))


def assign_order(order_id: int, courier_id: int, assigned_by: User) -> DeliveryTask:
    from delivery.tasks import assign_order as assign

    return assign(order_id, courier_id, assigned_by)
