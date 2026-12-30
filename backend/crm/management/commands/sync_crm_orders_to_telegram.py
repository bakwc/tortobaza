import logging
from datetime import time, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from catalog.auto_translate import translate_catalog
from crm.bog_order_links import sync_bog_order_links
from crm.card_sms import import_card_sms
from crm.courier_alerts import notify_courier_departures
from crm.late_prep_alerts import notify_late_preps
from crm.morning_arrival_alerts import notify_morning_arrival
from crm.cash_transactions import sync_cash_paid_order_transactions
from crm.paypal_order_links import sync_paypal_order_links
from crm.paypal_transactions import sync_paypal_transactions
from crm.review_sms import send_due_review_sms
from crm.flowwow import sync_flowwow_orders
from crm.flowwow_catalog import sync_flowwow_catalog_if_stale
from crm.flowwow_bog_transfers import sync_flowwow_bog_transfers
from crm.flowwow_order_links import sync_flowwow_order_links
from crm.internal_transfers import sync_internal_transfers
from crm.rsge_links import sync_rsge_document_links
from crm.liberty_online_links import sync_liberty_online_order_links
from crm.liberty_terminal_links import sync_liberty_terminal_order_links
from crm.tbc_order_links import sync_tbc_order_links
from crm.tbank_order_links import sync_tbank_order_links
from crm.wolt_bog_transfers import sync_wolt_bog_transfers
from crm.wolt_order_links import sync_wolt_order_links
from crm.wolt_reports import import_wolt_reports
from crm.google_maps import (
    SWEET_CHILL_COORDS,
    coords_from_google_url,
    is_bakery_pickup_address,
    resolve_google_maps_url,
)
from crm.google_routes import compute_delivery_route
from crm.models import (
    CrmOrder,
    DeliveryRouteResolveFailure,
    GoogleAddressResolveFailure,
    ResolvedGoogleAddress,
    ResolvedTelegramPhone,
    ResolvedYandexAddress,
    YandexAddressResolveFailure,
)
from crm.telegram import (
    _prep_lead_minutes,
    crm_order_slot_datetime,
    notify_prep_time_earlier,
    sync_crm_order_to_telegram,
    sync_recent_reviews_to_telegram,
)
from crm.telegram_channels import sync_telegram_channels
from crm.telegram_leads import classify_leads, notify_recent_leads
from crm.telegram_user import pending_telegram_phones, resolve_phone
from crm.yandex_maps import YANDEX_ADDRESS_RESOLVE_MAX_FAILURES, resolve_yandex_maps_url
from rsge.sync import sync_invoices, sync_waybills
from rsge.translate import translate_invoices, translate_waybills
from tortobaza.ai_budget import ai_budget_left
from tortobaza.db_backup import backup_database

logger = logging.getLogger(__name__)

_TB = ZoneInfo("Asia/Tbilisi")

GOOGLE_ADDRESS_RESOLVE_MAX_FAILURES = 3
ROUTE_RESOLVE_MAX_FAILURES = 3
PREP_LEAD_SHIFT_MINUTES = 10
TELEGRAM_PHONE_CHECKS_PER_SYNC = 5


class Command(BaseCommand):
    def handle(self, *args, **options):
        try:
            sync_flowwow_catalog_if_stale()
        except Exception:
            logger.exception("flowwow catalog sync failed")
        sync_flowwow_orders()
        now = timezone.now().astimezone(_TB)
        start = (now - timedelta(days=7)).date()
        end = now.date()
        if now.time() >= time(16, 0):
            end = now.date() + timedelta(days=1)
        blocked_addresses = YandexAddressResolveFailure.objects.filter(
            failure_count__gte=YANDEX_ADDRESS_RESOLVE_MAX_FAILURES,
        ).values("address")
        cached_addresses = ResolvedYandexAddress.objects.filter(
            yandex_url__startswith="http",
        ).values("address")
        addresses = list(
            CrmOrder.objects.filter(
                deleted=False,
                fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
                date__gte=start,
                date__lte=end,
            )
            .exclude(delivery_address="")
            .exclude(delivery_address__in=cached_addresses)
            .exclude(delivery_address__in=blocked_addresses)
            .values_list("delivery_address", flat=True)
            .distinct()
        )
        for address in addresses:
            if not ai_budget_left("yandex_address"):
                break
            try:
                resolve_yandex_maps_url(address)
                GoogleAddressResolveFailure.objects.filter(address=address).delete()
            except Exception:
                pass
        blocked_google_addresses = GoogleAddressResolveFailure.objects.filter(
            failure_count__gte=GOOGLE_ADDRESS_RESOLVE_MAX_FAILURES,
        ).values("address")
        cached_google_addresses = ResolvedGoogleAddress.objects.values("address")
        window_addresses = CrmOrder.objects.filter(
            deleted=False,
            fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
            date__gte=start,
            date__lte=end,
        ).exclude(delivery_address="")
        google_rows = (
            ResolvedYandexAddress.objects.filter(
                address__in=window_addresses.values("delivery_address"),
            )
            .exclude(address__in=cached_google_addresses)
            .exclude(address__in=blocked_google_addresses)
        )
        for row in google_rows:
            try:
                resolve_google_maps_url(row.address, row.yandex_url)
                GoogleAddressResolveFailure.objects.filter(address=row.address).delete()
            except Exception:
                failure, created = GoogleAddressResolveFailure.objects.get_or_create(
                    address=row.address,
                    defaults={"failure_count": 1},
                )
                if not created:
                    failure.failure_count += 1
                    failure.save(update_fields=["failure_count"])
        google_urls = {
            row.address: row.google_url
            for row in ResolvedGoogleAddress.objects.filter(
                address__in=window_addresses.values("delivery_address"),
            )
        }
        blocked_route_order_ids = DeliveryRouteResolveFailure.objects.filter(
            failure_count__gte=ROUTE_RESOLVE_MAX_FAILURES,
        ).values("order_id")
        route_orders = (
            CrmOrder.objects.filter(
                deleted=False,
                fulfillment_type=CrmOrder.FULFILLMENT_DELIVERY,
                date__gte=start,
                date__lte=end,
            )
            .exclude(delivery_address="")
            .exclude(pk__in=blocked_route_order_ids)
        )
        for order in route_orders:
            if is_bakery_pickup_address(order.delivery_address):
                continue
            google_url = google_urls.get(order.delivery_address)
            if google_url is None:
                continue
            destination = coords_from_google_url(google_url)
            if destination is None:
                continue
            untimed = order.when_ready or order.time_start is None
            first_compute = order.delivery_distance_meters is None
            if untimed:
                if order.date < now.date() or not first_compute:
                    continue
                departure = now + timedelta(minutes=1)
            else:
                departure = crm_order_slot_datetime(order)
                if departure <= now:
                    continue
                refresh_at = departure - timedelta(hours=1)
                refresh = (
                    order.delivery_route_computed_at is not None
                    and now >= refresh_at
                    and order.delivery_route_computed_at < refresh_at
                )
                if not first_compute and not refresh:
                    continue
            try:
                distance_meters, duration_seconds = compute_delivery_route(
                    SWEET_CHILL_COORDS,
                    destination,
                    departure,
                )
            except Exception:
                failure, created = DeliveryRouteResolveFailure.objects.get_or_create(
                    order=order,
                    defaults={"failure_count": 1},
                )
                if not created:
                    failure.failure_count += 1
                    failure.save(update_fields=["failure_count"])
                continue
            old_lead = _prep_lead_minutes(order.delivery_duration_seconds)
            new_lead = _prep_lead_minutes(duration_seconds)
            apply_duration = first_compute or new_lead - old_lead >= PREP_LEAD_SHIFT_MINUTES
            order.delivery_route_computed_at = timezone.now()
            update_fields = ["delivery_route_computed_at", "updated_at"]
            if apply_duration:
                order.delivery_distance_meters = distance_meters
                order.delivery_duration_seconds = duration_seconds
                update_fields = [
                    "delivery_distance_meters",
                    "delivery_duration_seconds",
                    *update_fields,
                ]
            order.save(update_fields=update_fields)
            DeliveryRouteResolveFailure.objects.filter(order=order).delete()
            if apply_duration and not first_compute:
                notify_prep_time_earlier(order, new_lead - old_lead)
        order_ids = list(
            CrmOrder.objects.filter(
                Q(deleted=False, date__gte=start, date__lte=end)
                | Q(telegram_message_id__isnull=False, date__gte=start)
            ).values_list("pk", flat=True)
        )
        for order_id in order_ids:
            sync_crm_order_to_telegram(order_id)
        for number in pending_telegram_phones(TELEGRAM_PHONE_CHECKS_PER_SYNC):
            result = resolve_phone(number)
            username = result["username"]
            ResolvedTelegramPhone.objects.create(
                number=result["number"],
                resolved=result["resolved"],
                user_id=result["user_id"],
                username="" if username is None else username,
            )
        sync_cash_paid_order_transactions()
        sync_paypal_transactions()
        sync_paypal_order_links()
        sync_liberty_terminal_order_links()
        sync_liberty_online_order_links()
        sync_flowwow_bog_transfers()
        sync_internal_transfers()
        sync_tbc_order_links()
        sync_tbank_order_links()
        sync_bog_order_links()
        sync_flowwow_order_links()
        sync_waybills()
        translate_waybills()
        sync_invoices()
        translate_invoices()
        translate_catalog()
        import_card_sms()
        sync_rsge_document_links()
        notify_courier_departures(timezone.now())
        notify_late_preps(timezone.now())
        notify_morning_arrival(timezone.now())
        send_due_review_sms(timezone.now())
        sync_recent_reviews_to_telegram(timezone.now())
        backup_database(now)
        sync_telegram_channels()
        classify_leads("telegram", False)
        notify_recent_leads("telegram")
        import_wolt_reports()
        sync_wolt_order_links()
        sync_wolt_bog_transfers()
