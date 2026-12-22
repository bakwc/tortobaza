from django.contrib.auth.models import User
from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.models import UserProfile
from crm.flowwow import sync_flowwow_order_status_from_crm
from crm.history import record_crm_order_event, snapshot_crm_order
from crm.late_prep_alerts import schedule_crm_order_telegram_sync
from crm.models import CrmOrder, CrmOrderEvent
from crm.sms import schedule_in_delivery_sms
from crm.website import sync_website_order_status_from_crm
from inventory.services import sync_order_write_off


def user_is_active_courier(user: User) -> bool:
    return UserProfile.objects.filter(user_id=user.pk, is_active_courier=True).exists()


def apply_order_status(order: CrmOrder, status: str, user: User) -> None:
    previous_status = order.status
    order.status = status
    if (
        previous_status == CrmOrder.STATUS_UNCONFIRMED
        and status == CrmOrder.STATUS_NEW
        and order.created_by_id is None
    ):
        order.created_by = user
    if status == CrmOrder.STATUS_NEW:
        order.taken_by = None
    elif status == CrmOrder.STATUS_IN_WORK and order.taken_by_id is None:
        order.taken_by = user
    if order.fulfillment_type == CrmOrder.FULFILLMENT_DELIVERY:
        if status == CrmOrder.STATUS_IN_DELIVERY:
            if order.delivered_by_id is None:
                if user_is_active_courier(user):
                    order.delivered_by = user
                else:
                    raise ValidationError({"status": "Courier is required."})
            if previous_status != CrmOrder.STATUS_IN_DELIVERY:
                schedule_in_delivery_sms(order)
        elif status in (CrmOrder.STATUS_DELIVERED, CrmOrder.STATUS_EATEN_BY_OPOSSUMS):
            if order.delivered_by_id is None:
                order.delivered_by = user
    else:
        if status == CrmOrder.STATUS_IN_DELIVERY:
            if order.delivered_by_id is None:
                order.delivered_by = user
        elif status in (CrmOrder.STATUS_DELIVERED, CrmOrder.STATUS_EATEN_BY_OPOSSUMS):
            order.delivered_by = user
        else:
            order.delivered_by = None
    sync_flowwow_order_status_from_crm(order, previous_status)


def set_delivered_by(order_id: int, user_id: int | None) -> None:
    with transaction.atomic():
        order = CrmOrder.objects.select_for_update().get(pk=order_id)
        if order.delivered_by_id == user_id:
            return
        before = snapshot_crm_order(order)
        order.delivered_by_id = user_id
        order.save(update_fields=["delivered_by", "updated_at"])
        record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            None,
            before,
        )
        schedule_crm_order_telegram_sync(order.pk)


def set_order_status(order_id: int, status: str, user: User, source: str) -> CrmOrder:
    from delivery.interface import sync_order_delivery

    with transaction.atomic():
        order = CrmOrder.objects.select_for_update().get(pk=order_id)
        before = snapshot_crm_order(order)
        apply_order_status(order, status, user)
        order.save()
        record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            source,
            user,
            before,
        )
        sync_website_order_status_from_crm(order)
        schedule_crm_order_telegram_sync(order.pk)
        sync_order_delivery(order.pk)
        sync_order_write_off(order)
        return order


def mark_order_paid(order_id: int, payment_type: str, user: User, source: str) -> CrmOrder:
    from delivery.interface import sync_order_delivery

    with transaction.atomic():
        order = CrmOrder.objects.select_for_update().get(pk=order_id)
        before = snapshot_crm_order(order)
        order.is_paid = True
        order.payment_type = payment_type
        order.save(update_fields=["is_paid", "payment_type", "updated_at"])
        record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_UPDATED,
            source,
            user,
            before,
        )
        sync_website_order_status_from_crm(order)
        schedule_crm_order_telegram_sync(order.pk)
        sync_order_delivery(order.pk)
        sync_order_write_off(order)
        return order
