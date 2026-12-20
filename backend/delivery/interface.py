from django.contrib.auth.models import User

from delivery.models import DeliveryTask


def sync_order_delivery(order_id: int) -> None:
    from delivery.tasks import sync_order

    sync_order(order_id)


def assign_order(order_id: int, courier_id: int, assigned_by: User) -> DeliveryTask:
    from delivery.tasks import assign_order as assign

    return assign(order_id, courier_id, assigned_by)
