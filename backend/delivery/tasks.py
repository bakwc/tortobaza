import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import UserProfile
from attendance.models import ScheduleDay
from crm.models import CrmOrder, CrmOrderEvent, CrmOrderItem
from crm.order_status import set_delivered_by
from crm.telegram import crm_order_departure_datetime
from delivery.fcm import send_to_user
from delivery.models import DeliveryTask

_TB = ZoneInfo("Asia/Tbilisi")


def task_status_from_order(order: CrmOrder) -> str:
    if order.status in (CrmOrder.STATUS_NEW, CrmOrder.STATUS_IN_WORK, CrmOrder.STATUS_READY):
        return DeliveryTask.STATUS_WAITING
    if order.status == CrmOrder.STATUS_CLIENT_APPROVED:
        return DeliveryTask.STATUS_TO_DELIVER
    if order.status == CrmOrder.STATUS_IN_DELIVERY:
        return DeliveryTask.STATUS_IN_DELIVERY
    if order.status == CrmOrder.STATUS_DELIVERED:
        return DeliveryTask.STATUS_DELIVERED
    raise ValidationError({"status": "Order is not eligible for delivery."})


def order_is_delivery_eligible(order: CrmOrder) -> bool:
    return (
        not order.deleted
        and order.fulfillment_type == CrmOrder.FULFILLMENT_DELIVERY
        and order.status != CrmOrder.STATUS_UNCONFIRMED
    )


def deliver_by_time(order: CrmOrder):
    if order.time_end is not None:
        return order.time_end
    return order.time_start


def courier_item_name(item: CrmOrderItem) -> str:
    name = "" if item.tech_card_id is None else item.tech_card.name
    if item.quantity > 1:
        return f"{item.quantity} × {name}"
    return name


def courier_item_rows(order: CrmOrder) -> list[dict[str, str | None]]:
    rows = []
    for item in order.items.select_related("tech_card").order_by("position", "id"):
        rows.append(
            {
                "name": courier_item_name(item),
                "price": None if item.price is None else str(item.price),
            }
        )
    return rows


def courier_payload_hash(task: DeliveryTask, order: CrmOrder) -> str:
    pickup = (
        task.pickup_at.astimezone(_TB).isoformat() if task.pickup_at is not None else None
    )
    deliver_by = deliver_by_time(order)
    payload = {
        "status": task.status,
        "date": order.date.isoformat(),
        "pickup_at": pickup,
        "deliver_by": deliver_by.isoformat() if deliver_by is not None else None,
        "address": order.delivery_address,
        "contact": order.contact,
        "phones": order.phones,
        "description": order.description,
        "items": courier_item_rows(order),
        "total_price": str(order.total_price),
        "cake_price": str(order.cake_price),
        "delivery_price": str(order.delivery_price),
        "prepayment": str(order.prepayment),
        "is_paid": order.is_paid,
        "payment_type": order.payment_type,
        "courier_id": task.courier_id,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _notify(user_id: int) -> None:
    transaction.on_commit(lambda: send_to_user(user_id, {"type": "sync"}))


def _order_was_assigned(order_id: int) -> bool:
    for event in CrmOrderEvent.objects.filter(order_id=order_id):
        if "delivered_by_id" in event.changes:
            return True
    return False


def _create_task(order: CrmOrder, courier: User, assigned_by: User | None) -> DeliveryTask:
    now = timezone.now()
    task = DeliveryTask.objects.create(
        order=order,
        status=task_status_from_order(order),
        pickup_at=crm_order_departure_datetime(order),
        courier=courier,
        assigned_by=assigned_by,
        assigned_at=now,
    )
    set_delivered_by(order.pk, courier.pk)
    order.refresh_from_db()
    task.synced_hash = courier_payload_hash(task, order)
    task.save(update_fields=["synced_hash", "updated_at"])
    _notify(courier.pk)
    return task


def auto_assign(order: CrmOrder) -> DeliveryTask | None:
    courier_ids = list(
        UserProfile.objects.filter(is_active_courier=True).values_list("user_id", flat=True)
    )
    working_ids = list(
        ScheduleDay.objects.filter(
            user_id__in=courier_ids,
            date=order.date,
            day_type=ScheduleDay.WORK,
        ).values_list("user_id", flat=True)
    )
    if len(working_ids) != 1:
        return None
    courier = User.objects.get(pk=working_ids[0])
    return _create_task(order, courier, None)


def assign_order(order_id: int, courier_id: int, assigned_by: User) -> DeliveryTask:
    with transaction.atomic():
        order = CrmOrder.objects.select_for_update().get(pk=order_id)
        if not order_is_delivery_eligible(order):
            raise ValidationError({"order": "Order is not eligible for delivery."})
        courier = User.objects.get(pk=courier_id, is_active=True)
        task = DeliveryTask.objects.select_for_update().filter(order_id=order_id).first()
        previous_courier_id = None if task is None else task.courier_id
        if task is None:
            return _create_task(order, courier, assigned_by)
        if task.courier_id == courier.pk:
            return task
        task.courier = courier
        task.assigned_by = assigned_by
        task.assigned_at = timezone.now()
        task.save(update_fields=["courier", "assigned_by", "assigned_at", "updated_at"])
        set_delivered_by(order.pk, courier.pk)
        sync_order(order.pk)
        if previous_courier_id is not None:
            _notify(previous_courier_id)
        return DeliveryTask.objects.get(pk=task.pk)


def unassign_task(task_id: int) -> None:
    with transaction.atomic():
        task = DeliveryTask.objects.select_for_update().select_related("order").get(pk=task_id)
        courier_id = task.courier_id
        order_id = task.order_id
        task.delete()
        set_delivered_by(order_id, None)
        _notify(courier_id)


def _drop_task(task: DeliveryTask, clear_delivered_by: bool) -> None:
    courier_id = task.courier_id
    order_id = task.order_id
    task.delete()
    if clear_delivered_by:
        set_delivered_by(order_id, None)
    _notify(courier_id)


def sync_order(order_id: int) -> None:
    with transaction.atomic():
        order = CrmOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            return
        task = DeliveryTask.objects.select_for_update().filter(order_id=order_id).first()
        if not order_is_delivery_eligible(order):
            if task is not None:
                _drop_task(task, True)
            elif order.delivered_by_id is not None:
                set_delivered_by(order.pk, None)
            return
        if task is None:
            if order.delivered_by_id is not None:
                courier = User.objects.get(pk=order.delivered_by_id)
                _create_task(order, courier, None)
                return
            if _order_was_assigned(order.pk):
                return
            auto_assign(order)
            return
        if order.delivered_by_id is None:
            _drop_task(task, False)
            return
        if task.courier_id != order.delivered_by_id:
            set_delivered_by(order.pk, task.courier_id)
            order.refresh_from_db()
        mapped = task_status_from_order(order)
        pickup = crm_order_departure_datetime(order)
        update_fields: list[str] = []
        if task.status != mapped:
            task.status = mapped
            update_fields.append("status")
        pickup_changed = (task.pickup_at is None) != (pickup is None)
        if task.pickup_at is not None and pickup is not None:
            pickup_changed = task.pickup_at.timestamp() != pickup.timestamp()
        if pickup_changed:
            task.pickup_at = pickup
            task.last_reminder_slot = None
            update_fields.extend(["pickup_at", "last_reminder_slot"])
        payload_hash = courier_payload_hash(task, order)
        if payload_hash != task.synced_hash:
            task.synced_hash = payload_hash
            update_fields.append("synced_hash")
            _notify(task.courier_id)
        if update_fields:
            update_fields.append("updated_at")
            task.save(update_fields=update_fields)


def pickup_minutes_remaining(pickup_at: datetime, now: datetime) -> int:
    remaining = pickup_at - now
    return int(remaining.total_seconds() // 60)
