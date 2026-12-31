import json
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import CharField, Count, DecimalField, F, Max, Min, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import (
    SAFE_METHODS,
    AllowAny,
    BasePermission,
    IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import chef_identity
from accounts.permissions import (
    CanView,
    HasPerm,
    SectionPermission,
    can_edit,
    can_see_all_orders,
    can_see_costs,
    can_see_order_address,
    can_view,
)
from attendance.models import SalaryPayout
from attendance.salary import (
    _payslip_name,
    compute_all_salaries,
    compute_month_salaries,
    compute_salary,
)
from catalog.crop import crop_tuple
from catalog.models import Product
from catalog.responsive_urls import detail_image, gallery_image
from crm.analytics import _cashflow_gel
from crm.analytics import clients as analytics_clients
from crm.clients import client_order_counts, client_orders
from crm.analytics import cashflow as analytics_cashflow
from crm.analytics import cogs as analytics_cogs
from crm.analytics import employees as analytics_employees
from crm.analytics import overview as analytics_overview
from crm.analytics import production as analytics_production
from crm.analytics import pace as analytics_pace
from crm.analytics import pnl as analytics_pnl
from crm.analytics import products as analytics_products
from crm.exchange_rates import current_exchange_rates
from crm.flowwow import log_webhook, process_flowwow_webhook, verify_webhook_signature
from crm.google_maps import coords_for_map_order, resolve_google_maps_url
from crm.history import USER_ID_FIELDS, record_crm_order_event, snapshot_crm_order
from crm.manual_transactions import (
    PAIR_NONE,
    create_manual_transaction,
    delete_manual_transaction,
    update_manual_transaction,
)
from crm.order_link_candidates import link_order_transactions, order_link_candidates
from crm.models import (
    Client,
    CrmOrder,
    CrmOrderEvent,
    CrmOrderReview,
    CrmOrderReadyImage,
    CrmOrderSms,
    ExchangeRateSnapshot,
    FinancialAccount,
    FinancialTransaction,
    FlowwowWebhookEvent,
    ResolvedGoogleAddress,
)
from crm.paypal_link import assign_crm_payment_link
from crm.sms import recipient_sms_destination, send_sms
from crm.rent import daily_rent, monthly_rent
from crm.serializers import (
    AnalyticsMonthQuerySerializer,
    CrmExpensesDaySerializer,
    CrmExpensesMonthSerializer,
    CrmMapOrderSerializer,
    CLIENT_ORDERING,
    CrmClientOrderHistorySerializer,
    CrmClientPageQuerySerializer,
    CrmClientQuerySerializer,
    CrmClientReviewListSerializer,
    CrmClientReviewSmsListSerializer,
    CrmClientSerializer,
    CrmClientWriteSerializer,
    CrmOrderClientSerializer,
    CrmOrderEventSerializer,
    CrmOrderItemCostSerializer,
    CrmOrderMapQuerySerializer,
    CrmDayOrderSerializer,
    CrmOrderQuerySerializer,
    CrmOrderReviewSerializer,
    CrmOrderSerializer,
    CrmOrderUpdateSerializer,
    CrmOrderWriteSerializer,
    CrmSalariesQuerySerializer,
    CrmSalariesSerializer,
    CrmSalaryDetailQuerySerializer,
    CrmSalaryDetailSerializer,
    CrmSalaryPayoutSerializer,
    CrmSalaryPayoutWriteSerializer,
    ExchangeRatesSerializer,
    FinanceAccountListSerializer,
    FinanceOrderSearchSerializer,
    FinanceTransactionSearchQuerySerializer,
    FinanceTransactionSearchSerializer,
    FinanceOrderLinkCandidatesResponseSerializer,
    FinanceOrderLinksQuerySerializer,
    FinanceOrderLinksResponseSerializer,
    FinanceOrderLinkWriteSerializer,
    FinanceTransactionSerializer,
    FinanceTransactionsQuerySerializer,
    FinanceTransactionsResponseSerializer,
    FinanceTransactionWriteSerializer,
    ResolveGoogleAddressSerializer,
    ResolveYandexAddressSerializer,
)
from crm.late_prep_alerts import schedule_crm_order_telegram_sync
from crm.website import sync_website_order_status_from_crm
from delivery.interface import sync_order_delivery
from crm.yandex_maps import resolve_yandex_maps_url
from inventory.services import sync_order_write_off
from menu.recipes import expand_order_item, item_food_cost, needs_cost
from orders.paypal import paypal_enabled
from tortobaza.finance_db import current_finance_db

_TB = ZoneInfo("Asia/Tbilisi")


_ORDER_STATUS_FIELDS = {"status", "take_in_work", "ready_images"}


class CrmOrderWritePermission(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return can_view(request.user, "orders")
        if request.method == "PATCH" and set(request.data.keys()) <= _ORDER_STATUS_FIELDS:
            return can_view(request.user, "orders")
        return can_edit(request.user, "orders")


def live_orders():
    return CrmOrder.objects.filter(deleted=False).select_related(
        "taken_by", "created_by", "delivered_by", "client"
    )


def visible_orders(user):
    orders = live_orders()
    if can_see_all_orders(user):
        return orders
    return orders.filter(delivery_task__courier=user)


def with_order_relations(orders):
    return orders.prefetch_related(
        "images",
        "ready_images",
        "items__tech_card__modifier_lines__nested_tech_card",
        "items__modifiers__modifier",
        "items__lines__ingredient",
        "items__lines__semi_product",
        "items__lines__tech_card",
    )


def order_detail_context(request) -> dict:
    return {"request": request, "show_food_cost": can_see_costs(request.user)}


def _tbilisi_now() -> datetime:
    return timezone.now().astimezone(_TB)


def _slot_overlaps_window(order: CrmOrder, window_start: datetime, window_end: datetime) -> bool:
    start = datetime.combine(order.date, order.time_start, tzinfo=_TB)
    end_time = order.time_end if order.time_end is not None else order.time_start
    end = datetime.combine(order.date, end_time, tzinfo=_TB)
    return start <= window_end and end >= window_start


def _map_orders_queryset(range_key: str | None, now: datetime, target_date: date | None, user):
    today = now.date()
    orders = visible_orders(user).select_related("delivery_task").prefetch_related("images")
    if range_key == "next_3_hours":
        until = now + timedelta(hours=3)
        return orders.filter(date__in={today, until.date()}).filter(
            when_ready=False,
            time_start__isnull=False,
        ).exclude(time_start=time(0, 0))
    day = target_date if target_date is not None else today
    return orders.filter(date=day)


def _map_order_payloads(orders, range_key: str | None, now: datetime, public_base_url: str, user) -> list[dict]:
    until = now + timedelta(hours=3)
    candidates = []
    for order in orders:
        if range_key == "next_3_hours" and not _slot_overlaps_window(order, now, until):
            continue
        if not can_see_order_address(user, order.fulfillment_type):
            continue
        candidates.append(order)
    addresses = [order.delivery_address for order in candidates if order.delivery_address]
    cached = {
        row.address: row.google_url
        for row in ResolvedGoogleAddress.objects.filter(address__in=addresses)
    }
    payloads = []
    for order in candidates:
        address = order.delivery_address
        pair = coords_for_map_order(address, order.fulfillment_type, cached.get(address))
        if pair is None:
            continue
        images = list(order.images.all())
        image = None
        if images:
            image = detail_image(images[0].image.name, public_base_url)
        delivery_task = CrmOrder.delivery_task.related.get_cached_value(order)
        courier_id = None if delivery_task is None else delivery_task.courier_id
        payloads.append(
            {
                "id": order.id,
                "date": order.date,
                "time_start": order.time_start,
                "time_end": order.time_end,
                "when_ready": order.when_ready,
                "filling": order.filling,
                "weight": order.weight,
                "description": order.description,
                "fulfillment_type": order.fulfillment_type,
                "status": order.status,
                "lat": pair[0],
                "lng": pair[1],
                "image": image,
                "delivery_distance_meters": order.delivery_distance_meters,
                "delivery_duration_seconds": order.delivery_duration_seconds,
                "courier_id": courier_id,
            }
        )
    return payloads


def crm_order_write_payload(request):
    payload = {}
    for key in request.data:
        if key in ("images", "delete_image_ids"):
            continue
        payload[key] = request.data.get(key)
    if payload.get("time_start") == "":
        payload["time_start"] = None
    if payload.get("time_end") == "":
        payload["time_end"] = None
    if payload.get("payment_date") == "":
        payload["payment_date"] = None
    payload["images"] = request.FILES.getlist("images")
    payload["delete_image_ids"] = request.data.getlist("delete_image_ids")
    return payload


class CrmOrderItemCostView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CanView("orders")]

    def post(self, request):
        serializer = CrmOrderItemCostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.validated_data
        cost = needs_cost(
            expand_order_item(
                item["tech_card"],
                item["weight_kg"],
                item["quantity"],
                [(row["modifier"], row["quantity"]) for row in item["modifiers"]],
                [
                    (line["ingredient"] or line["semi_product"] or line["tech_card"], line["quantity"])
                    for line in item["lines"]
                ],
            )
        )
        return Response({"cost": str(cost)})


class CrmOrderListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def get(self, request):
        query_serializer = CrmOrderQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        order_status = query_serializer.validated_data.get("status")
        if order_status == CrmOrder.STATUS_UNCONFIRMED:
            orders = with_order_relations(visible_orders(request.user).filter(
                status=CrmOrder.STATUS_UNCONFIRMED,
            ))
            serializer = CrmOrderSerializer(orders, many=True, context={"request": request})
            return Response({"orders": serializer.data})
        month = query_serializer.validated_data.get("month")
        if month:
            year_str, month_str = month.split("-")
            orders = list(with_order_relations(visible_orders(request.user).filter(
                date__year=int(year_str),
                date__month=int(month_str),
            )))
            serializer = CrmDayOrderSerializer(
                orders,
                many=True,
                context={
                    "request": request,
                    "client_order_counts": client_order_counts([order.id for order in orders]),
                },
            )
            return Response(
                {
                    "month": month,
                    "orders": serializer.data,
                }
            )
        target_date = query_serializer.validated_data.get("date") or timezone.now().astimezone(_TB).date()
        orders = list(with_order_relations(visible_orders(request.user).filter(date=target_date)))
        serializer = CrmDayOrderSerializer(
            orders,
            many=True,
            context={
                "request": request,
                "client_order_counts": client_order_counts([order.id for order in orders]),
            },
        )
        return Response(
            {
                "date": target_date.isoformat(),
                "orders": serializer.data,
            }
        )

    def post(self, request):
        serializer = CrmOrderWriteSerializer(
            data=crm_order_write_payload(request),
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            order = serializer.save()
            sync_order_write_off(order)
            schedule_crm_order_telegram_sync(order.pk)
            sync_order_delivery(order.pk)
        order = with_order_relations(live_orders()).get(pk=order.pk)
        return Response(
            CrmOrderSerializer(order, context=order_detail_context(request)).data,
            status=status.HTTP_201_CREATED,
        )


class CrmOrderMapView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("orders")]

    def get(self, request):
        query_serializer = CrmOrderMapQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        range_key = query_serializer.validated_data.get("range")
        target_date = query_serializer.validated_data.get("date")
        now = _tbilisi_now()
        orders = _map_orders_queryset(range_key, now, target_date, request.user)
        public_base_url = request.build_absolute_uri("/").rstrip("/")
        payloads = _map_order_payloads(orders, range_key, now, public_base_url, request.user)
        serializer = CrmMapOrderSerializer(payloads, many=True)
        response_range = range_key if range_key is not None else "today"
        return Response({"range": response_range, "orders": serializer.data})


def fallback_order_images(order: CrmOrder, public_base_url: str) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    seen: set[int] = set()
    tech_card_ids = (
        order.items.exclude(tech_card_id=None)
        .order_by("position", "id")
        .values_list("tech_card_id", flat=True)
    )
    for tech_card_id in tech_card_ids:
        if tech_card_id in seen:
            continue
        seen.add(tech_card_id)
        product = (
            Product.objects.filter(tech_card_id=tech_card_id)
            .order_by("-is_active", "position", "id")
            .first()
        )
        if product is None:
            continue
        image = product.images.order_by("position", "id").first()
        if image is None:
            continue
        crop = crop_tuple(image.crop_left, image.crop_top, image.crop_size)
        images.append(detail_image(image.image.name, public_base_url, crop))
    return images


class CrmOrderFallbackImageView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def get(self, request, pk: int):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        public_base_url = request.build_absolute_uri("/").rstrip("/")
        return Response({"images": fallback_order_images(order, public_base_url)})


class CrmOrderDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def get(self, request, pk: int):
        order = get_object_or_404(with_order_relations(visible_orders(request.user)), pk=pk)
        return Response(CrmOrderSerializer(order, context=order_detail_context(request)).data)

    def put(self, request, pk: int):
        order = get_object_or_404(with_order_relations(visible_orders(request.user)), pk=pk)
        serializer = CrmOrderWriteSerializer(
            order,
            data=crm_order_write_payload(request),
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save()
            sync_order_write_off(order)
            sync_website_order_status_from_crm(order)
            schedule_crm_order_telegram_sync(order.pk)
            sync_order_delivery(order.pk)
        order = with_order_relations(visible_orders(request.user)).get(pk=order.pk)
        return Response(CrmOrderSerializer(order, context=order_detail_context(request)).data)

    def patch(self, request, pk: int):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        serializer = CrmOrderUpdateSerializer(
            order,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save()
            sync_order_write_off(order)
            sync_website_order_status_from_crm(order)
            schedule_crm_order_telegram_sync(order.pk)
            sync_order_delivery(order.pk)
        order = with_order_relations(visible_orders(request.user)).get(pk=order.pk)
        return Response(CrmOrderSerializer(order, context=order_detail_context(request)).data)

    def delete(self, request, pk: int):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        before = snapshot_crm_order(order)
        with transaction.atomic():
            order.deleted = True
            order.save(update_fields=["deleted", "updated_at"])
            sync_order_write_off(order)
            record_crm_order_event(
                order,
                CrmOrderEvent.ACTION_DELETED,
                CrmOrderEvent.SOURCE_CRM,
                request.user,
                before,
            )
            schedule_crm_order_telegram_sync(order.pk)
            sync_order_delivery(order.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CrmOrderNotifyClientView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def post(self, request, pk: int):
        order = get_object_or_404(
            visible_orders(request.user).select_related("delivered_by__profile"),
            pk=pk,
        )
        if order.status != CrmOrder.STATUS_IN_DELIVERY:
            return Response(
                {"detail": _("Order is not in delivery.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if order.delivered_by_id is None:
            return Response(
                {"detail": _("Courier is not assigned.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        car_number = order.delivered_by.profile.car_number
        if car_number == "":
            return Response(
                {"detail": _("Courier car number is not set.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        destination = recipient_sms_destination(order)
        if destination is None:
            return Response(
                {"detail": _("Recipient phone is missing.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lat = round(float(request.data["lat"]), 5)
        lng = round(float(request.data["lng"]), 5)
        content = f"Курьер прибыл maps.google.com/?q={lat},{lng} машина {car_number}"
        with transaction.atomic():
            last = CrmOrderSms.objects.filter(order=order).order_by("-created_at", "-id").first()
            if last is not None:
                elapsed = (timezone.now() - last.created_at).total_seconds()
                if elapsed < 30:
                    retry_after = int(30 - elapsed)
                    if retry_after < 1:
                        retry_after = 1
                    return Response(
                        {
                            "detail": _("SMS already sent recently."),
                            "retry_after": retry_after,
                        },
                        status=status.HTTP_429_TOO_MANY_REQUESTS,
                    )
            sms = CrmOrderSms.objects.create(
                order=order,
                sent_by=request.user,
                destination=destination,
                content=content,
                response="",
            )
        gateway_response = send_sms(destination, content)
        sms.response = gateway_response
        sms.save(update_fields=["response"])
        return Response({"sent_at": sms.created_at})


class CrmOrderPaymentLinkView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, HasPerm("edit_order_payment_link")]

    def post(self, request, pk: int):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        if not paypal_enabled():
            return Response(
                {"detail": _("PayPal is not available.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if order.total_price - order.prepayment <= 0:
            return Response(
                {"detail": _("Nothing left to pay.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        link_id = order.paypal_link_id
        amount_usd = order.paypal_amount_usd
        assign_crm_payment_link(order)
        if order.paypal_link_id != link_id or order.paypal_amount_usd != amount_usd:
            order.save(
                update_fields=[
                    "paypal_link_id",
                    "paypal_payment_url",
                    "paypal_amount_usd",
                    "updated_at",
                ]
            )
        order = with_order_relations(visible_orders(request.user)).get(pk=order.pk)
        return Response(CrmOrderSerializer(order, context=order_detail_context(request)).data)


class CrmOrderClientOrdersView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def get(self, request, pk: int):
        get_object_or_404(visible_orders(request.user), pk=pk)
        visible_ids = set(visible_orders(request.user).values_list("id", flat=True))
        linked = [order for order in client_orders(pk) if order.id in visible_ids]
        orders = {
            order.id: order
            for order in CrmOrder.objects.filter(id__in=[order.id for order in linked]).prefetch_related(
                "images"
            )
        }
        serializer = CrmClientOrderHistorySerializer(
            [orders[order.id] for order in linked],
            many=True,
            context={"request": request},
        )
        return Response({"orders": serializer.data})


class CrmOrderEventsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CrmOrderWritePermission]

    def get(self, request, pk: int):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        events = list(order.events.select_related("actor"))
        user_ids: set[int] = set()
        for event in events:
            for field in USER_ID_FIELDS:
                change = event.changes.get(field)
                if change is None:
                    continue
                if change["old"] is not None:
                    user_ids.add(change["old"])
                if change["new"] is not None:
                    user_ids.add(change["new"])
        users_by_id = {user.id: user for user in User.objects.filter(id__in=user_ids)}
        serializer = CrmOrderEventSerializer(
            events,
            many=True,
            context={
                "request": request,
                "users_by_id": users_by_id,
                "identities": {},
                "fulfillment_type": order.fulfillment_type,
            },
        )
        return Response(serializer.data)


def _client_no_store_headers(response: Response) -> Response:
    response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    response["X-Robots-Tag"] = "noindex, nofollow, noarchive, nosnippet, noimageindex"
    return response


class CrmOrderClientView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        order = get_object_or_404(
            live_orders().prefetch_related("images"),
            client_token=token,
        )
        return _client_no_store_headers(
            Response(CrmOrderClientSerializer(order, context={"request": request}).data)
        )


class CrmOrderReviewView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        order = get_object_or_404(live_orders(), review_token=token)
        review = CrmOrderReview.objects.filter(order=order).first()
        if review is None:
            payload = {"rating": None, "text": ""}
        else:
            payload = {"rating": review.rating, "text": review.text}
        return _client_no_store_headers(Response(payload))

    def put(self, request, token: str):
        order = get_object_or_404(live_orders(), review_token=token)
        serializer = CrmOrderReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review, _created = CrmOrderReview.objects.update_or_create(
            order=order,
            defaults={
                "rating": serializer.validated_data["rating"],
                "text": serializer.validated_data["text"],
            },
        )
        return _client_no_store_headers(
            Response({"rating": review.rating, "text": review.text})
        )


class CrmOrderClientMapView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        order = get_object_or_404(live_orders(), client_token=token)
        address = order.delivery_address
        if not address:
            return _client_no_store_headers(Response(status=status.HTTP_404_NOT_FOUND))
        yandex_url = resolve_yandex_maps_url(address)
        url = resolve_google_maps_url(address, yandex_url)
        return _client_no_store_headers(Response({"url": url}))


class ResolveYandexAddressView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CanView("orders")]

    def post(self, request):
        serializer = ResolveYandexAddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        url = resolve_yandex_maps_url(serializer.validated_data["address"])
        return Response({"url": url})


class ResolveGoogleAddressView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, CanView("orders")]

    def post(self, request):
        serializer = ResolveGoogleAddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        address = serializer.validated_data["address"]
        yandex_url = resolve_yandex_maps_url(address)
        url = resolve_google_maps_url(address, yandex_url)
        return Response({"url": url})


def food_cost_by_date(start_date: date, end_date: date) -> dict[date, Decimal]:
    orders = live_orders().filter(date__gte=start_date, date__lte=end_date).prefetch_related(
        "items__tech_card",
        "items__modifiers__modifier",
        "items__lines__ingredient",
        "items__lines__semi_product",
        "items__lines__tech_card",
    )
    totals: dict[date, Decimal] = {}
    for order in orders:
        total = Decimal("0.00")
        has_cost = False
        for item in order.items.all():
            cost = item_food_cost(item)
            if cost is None:
                continue
            total += cost
            has_cost = True
        if has_cost:
            totals[order.date] = totals.get(order.date, Decimal("0.00")) + total
    return totals


def commissions_by_date(start_date: date, end_date: date) -> dict[date, Decimal]:
    orders = list(
        CrmOrder.objects.filter(deleted=False, date__gte=start_date, date__lte=end_date).only(
            "id",
            "date",
        )
    )
    if not orders:
        return {}
    order_dates = {order.id: order.date for order in orders}
    through = FinancialTransaction.crm_orders.through
    pairs = through.objects.filter(crmorder_id__in=order_dates).values_list(
        "crmorder_id",
        "financialtransaction_id",
    )
    order_id_for_tx: dict[int, int] = {}
    for order_id, tx_id in pairs:
        current = order_id_for_tx.get(tx_id)
        if current is None or order_id < current:
            order_id_for_tx[tx_id] = order_id
    if not order_id_for_tx:
        return {}
    snapshot = ExchangeRateSnapshot.objects.order_by("-fetched_at", "-pk").first()
    rates = None if snapshot is None else snapshot.rates
    totals: dict[date, Decimal] = {}
    for tx in FinancialTransaction.objects.select_related("account").filter(
        pk__in=order_id_for_tx,
        amount__lt=0,
    ):
        gel = _cashflow_gel(-tx.amount, tx.account.currency, rates)
        day = order_dates[order_id_for_tx[tx.pk]]
        totals[day] = totals.get(day, Decimal("0.00")) + gel
    return totals


class CrmExpensesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        query_serializer = CrmOrderQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        month = query_serializer.validated_data.get("month")
        if month:
            year_str, month_str = month.split("-")
            year = int(year_str)
            month_num = int(month_str)
            start_date = date(year, month_num, 1)
            end_date = date(year, month_num, monthrange(year, month_num)[1])
            result = compute_all_salaries(start_date, end_date)
            rent_day = daily_rent(start_date)
            costs = food_cost_by_date(start_date, end_date)
            commissions = commissions_by_date(start_date, end_date)
            days = set(result["by_date"]) | set(costs) | set(commissions)
            serializer = CrmExpensesMonthSerializer(
                {
                    "month": month,
                    "salary": result["total_money"],
                    "rent": monthly_rent(),
                    "food_cost": sum(costs.values(), Decimal("0.00")),
                    "commissions": sum(commissions.values(), Decimal("0.00")),
                    "employees": result["employees"],
                    "by_date": {
                        day.isoformat(): {
                            "salary": result["by_date"].get(day, Decimal("0.00")),
                            "rent": rent_day,
                            "food_cost": costs.get(day, Decimal("0.00")),
                            "commissions": commissions.get(day, Decimal("0.00")),
                            "employees": result["employees_by_date"].get(day, []),
                        }
                        for day in days
                    },
                }
            )
            return Response(serializer.data)
        target_date = query_serializer.validated_data.get("date") or timezone.now().astimezone(
            _TB
        ).date()
        result = compute_all_salaries(target_date, target_date)
        costs = food_cost_by_date(target_date, target_date)
        commissions = commissions_by_date(target_date, target_date)
        serializer = CrmExpensesDaySerializer(
            {
                "date": target_date,
                "salary": result["total_money"],
                "rent": daily_rent(target_date),
                "food_cost": costs.get(target_date, Decimal("0.00")),
                "commissions": commissions.get(target_date, Decimal("0.00")),
                "employees": result["employees"],
            }
        )
        return Response(serializer.data)


def _attach_salary_payouts(result: dict) -> None:
    periods = result["periods"]
    start = periods[0]["start"]
    end = periods[-1]["end"]
    rows = SalaryPayout.objects.filter(
        period_start__gte=start,
        period_end__lte=end,
    ).select_related("financial_transaction")
    by_key = {
        (row.user_id, row.period_start, row.period_end): row.financial_transaction
        for row in rows
    }
    for period in periods:
        for employee in period["employees"]:
            tx = by_key.get((employee["id"], period["start"], period["end"]))
            if tx is None:
                employee["payout"] = None
                continue
            employee["payout"] = {
                "id": tx.id,
                "date": tx.date,
                "amount": tx.amount,
                "counterparty_name": tx.counterparty_name,
            }


class SalaryPayoutPermission(BasePermission):
    def has_permission(self, request, view):
        return can_view(request.user, "employees") and can_edit(request.user, "finance")


class CrmSalariesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("employees")]

    def get(self, request):
        query_serializer = CrmSalariesQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        month = query_serializer.validated_data.get("month")
        if month:
            year_str, month_str = month.split("-")
            year = int(year_str)
            month_num = int(month_str)
        else:
            today = timezone.now().astimezone(_TB).date()
            year = today.year
            month_num = today.month
        result = compute_month_salaries(year, month_num)
        _attach_salary_payouts(result)
        return Response(CrmSalariesSerializer(result).data)


class CrmSalaryPayoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SalaryPayoutPermission]

    def post(self, request, user_id: int):
        serializer = CrmSalaryPayoutWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        start = serializer.validated_data["start"]
        end = serializer.validated_data["end"]
        user = get_object_or_404(User, pk=user_id)
        if SalaryPayout.objects.filter(user=user, period_start=start, period_end=end).exists():
            return Response({"detail": "Already paid."}, status=status.HTTP_409_CONFLICT)
        result = compute_salary(user, start, end, None)
        if result["total_money"] == 0:
            return Response({"detail": "Nothing to pay."}, status=status.HTTP_400_BAD_REQUEST)
        full_name = _payslip_name(user, chef_identity(user)[0])
        with transaction.atomic(using=current_finance_db()):
            tx = create_manual_transaction(
                {
                    "account_id": serializer.validated_data["account_id"],
                    "date": serializer.validated_data["date"],
                    "amount": -result["total_money"],
                    "kind": FinancialTransaction.KIND_EXPENSE,
                    "income_type": "",
                    "expense_type": FinancialTransaction.EXPENSE_SALARY,
                    "counterparty_name": full_name,
                    "counterparty_iban": "",
                    "description": f"{start.isoformat()}–{end.isoformat()}",
                    "crm_order_ids": [],
                    "transfer_pair": PAIR_NONE,
                    "matched_transaction_id": None,
                    "counterpart": None,
                }
            )
            SalaryPayout.objects.create(
                user=user,
                period_start=start,
                period_end=end,
                financial_transaction=tx,
            )
        return Response(
            CrmSalaryPayoutSerializer(
                {
                    "id": tx.id,
                    "date": tx.date,
                    "amount": tx.amount,
                    "counterparty_name": tx.counterparty_name,
                }
            ).data,
            status=status.HTTP_201_CREATED,
        )


class CrmSalaryDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("employees")]

    def get(self, request, user_id: int):
        query_serializer = CrmSalaryDetailQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        start = query_serializer.validated_data["start"]
        end = query_serializer.validated_data["end"]
        user = get_object_or_404(User, pk=user_id)
        result = compute_salary(user, start, end, None)
        return Response(
            CrmSalaryDetailSerializer(
                {
                    "id": user.id,
                    "name": chef_identity(user)[0],
                    "position": result["position"],
                    "hourly_rate": result["hourly_rate"],
                    "monthly_rate": result["monthly_rate"],
                    "monthly": result["monthly"],
                    "rows": result["rows"],
                    "total_hours": result["total_hours"],
                    "total_money": result["total_money"],
                }
            ).data
        )


class FinanceOrderLinkRow:
    def __init__(self, order: CrmOrder, transactions: list[dict]):
        self.id = order.id
        self.date = order.date
        self.time_start = order.time_start
        self.time_end = order.time_end
        self.when_ready = order.when_ready
        self.contact = order.contact
        self.cake_price = order.cake_price
        self.delivery_price = order.delivery_price
        self.prepayment = order.prepayment
        self.is_paid = order.is_paid
        self.payment_type = order.payment_type
        self.payment_date = order.payment_date
        self.fulfillment_type = order.fulfillment_type
        self.transactions = transactions


class FinanceOrderLinksView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        query_serializer = FinanceOrderLinksQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        month = query_serializer.validated_data["month"]
        year_str, month_str = month.split("-")
        year = int(year_str)
        month_num = int(month_str)
        start_date = date(year, month_num, 1)
        end_date = date(year, month_num, monthrange(year, month_num)[1])
        orders = list(
            CrmOrder.objects.filter(deleted=False, date__gte=start_date, date__lte=end_date)
        )
        order_ids = [order.pk for order in orders]
        through = FinancialTransaction.crm_orders.through
        pairs = through.objects.filter(crmorder_id__in=order_ids).values_list(
            "crmorder_id",
            "financialtransaction_id",
        )
        tx_ids = {tx_id for _order_id, tx_id in pairs}
        transactions = {
            tx.pk: tx
            for tx in FinancialTransaction.objects.select_related("account").filter(pk__in=tx_ids)
        }
        by_order: dict[int, list[FinancialTransaction]] = {order.pk: [] for order in orders}
        for order_id, tx_id in pairs:
            by_order[order_id].append(transactions[tx_id])
        rows = []
        for order in orders:
            linked = sorted(by_order[order.pk], key=lambda tx: (tx.date, tx.pk))
            rows.append(
                FinanceOrderLinkRow(
                    order,
                    [
                        {
                            "id": tx.pk,
                            "date": tx.date,
                            "amount": tx.amount,
                            "account_name": tx.account.name,
                            "account_currency": tx.account.currency,
                            "income_type": tx.income_type,
                        }
                        for tx in linked
                    ],
                )
            )
        return Response(
            FinanceOrderLinksResponseSerializer(
                {"month": month, "orders": rows},
                context={"request": request},
            ).data
        )


class FinanceOrderLinkCandidatesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request, order_id: int):
        order = get_object_or_404(CrmOrder, pk=order_id, deleted=False)
        return Response(
            FinanceOrderLinkCandidatesResponseSerializer(
                {"order_id": order.pk, "candidates": order_link_candidates(order)},
            ).data
        )


class FinanceOrderLinkView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def post(self, request, order_id: int):
        order = get_object_or_404(CrmOrder, pk=order_id, deleted=False)
        serializer = FinanceOrderLinkWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic(using=current_finance_db()):
            link_order_transactions(order, serializer.validated_data["transaction_ids"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class FinanceTransactionsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        query_serializer = FinanceTransactionsQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        month = query_serializer.validated_data.get("month")
        start = query_serializer.validated_data.get("start")
        end = query_serializer.validated_data.get("end")
        transactions = FinancialTransaction.objects.select_related(
            "account",
            "matched_transaction__account",
        ).prefetch_related("crm_orders", "waybills", "invoices")
        if start is not None and end is not None:
            transactions = transactions.filter(date__gte=start, date__lte=end)
            payload = {"date": None, "month": None, "transactions": transactions}
        elif month:
            year_str, month_str = month.split("-")
            year = int(year_str)
            month_num = int(month_str)
            start_date = date(year, month_num, 1)
            end_date = date(year, month_num, monthrange(year, month_num)[1])
            transactions = transactions.filter(date__gte=start_date, date__lte=end_date)
            payload = {"date": None, "month": month, "transactions": transactions}
        else:
            target_date = query_serializer.validated_data.get("date") or _tbilisi_now().date()
            transactions = transactions.filter(date=target_date)
            payload = {"date": target_date, "month": None, "transactions": transactions}
        return Response(
            FinanceTransactionsResponseSerializer(payload, context={"request": request}).data
        )

    def post(self, request):
        serializer = FinanceTransactionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic(using=current_finance_db()):
            tx = create_manual_transaction(serializer.validated_data)
        return Response(
            FinanceTransactionSerializer(
                _finance_transaction_for_response(tx.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )


class FinanceTransactionDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def put(self, request, pk: int):
        tx = get_object_or_404(FinancialTransaction, pk=pk)
        serializer = FinanceTransactionWriteSerializer(
            data=request.data,
            context={"transaction_id": tx.pk},
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic(using=current_finance_db()):
            tx = update_manual_transaction(tx, serializer.validated_data)
        return Response(
            FinanceTransactionSerializer(
                _finance_transaction_for_response(tx.pk),
                context={"request": request},
            ).data
        )

    def delete(self, request, pk: int):
        tx = get_object_or_404(FinancialTransaction, pk=pk)
        with transaction.atomic(using=current_finance_db()):
            delete_manual_transaction(tx)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FinanceTransactionSearchView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        query_serializer = FinanceTransactionSearchQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        q = query_serializer.validated_data["q"].strip()
        if q == "":
            return Response([])
        transactions = FinancialTransaction.objects.select_related("account")
        if q.isdigit():
            transactions = transactions.filter(
                Q(pk=int(q)) | Q(counterparty_name__icontains=q) | Q(description__icontains=q)
            )
        else:
            transactions = transactions.filter(
                Q(counterparty_name__icontains=q) | Q(description__icontains=q)
            )
        transactions = transactions.order_by("-date", "-id")[:20]
        return Response(FinanceTransactionSearchSerializer(transactions, many=True).data)


class FinanceOrderSearchView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        query_serializer = FinanceTransactionSearchQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        q = query_serializer.validated_data["q"].strip()
        if q == "" or not q.isdigit():
            return Response([])
        orders = (
            CrmOrder.objects.filter(deleted=False)
            .annotate(id_text=Cast("id", output_field=CharField()))
            .filter(id_text__startswith=q)
            .order_by("-id")[:15]
        )
        return Response(
            FinanceOrderSearchSerializer(orders, many=True, context={"request": request}).data
        )


class AnalyticsOverviewView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        return Response(analytics_overview(_tbilisi_now().date()))


class AnalyticsPaceView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_pace(month, today))


class AnalyticsLoadView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_production(month, today))


class AnalyticsClientsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        return Response(analytics_clients(_tbilisi_now().date()))


class AnalyticsProductsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_products(month, today))


class AnalyticsCogsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_cogs(month, today))


class AnalyticsCashflowView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_cashflow(month))


class AnalyticsPnlView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_pnl(month))


class AnalyticsEmployeesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("analytics")]

    def get(self, request):
        query_serializer = AnalyticsMonthQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        today = _tbilisi_now().date()
        month = query_serializer.validated_data.get("month")
        if month is None:
            month = f"{today.year:04d}-{today.month:02d}"
        return Response(analytics_employees(month, today))


class FinanceAccountsView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        money = DecimalField(max_digits=14, decimal_places=2)
        accounts = FinancialAccount.objects.order_by("name", "id").annotate(
            expected_balance=F("opening_balance")
            + Coalesce(Sum("transactions__amount"), Value(Decimal("0.00")), output_field=money)
        )
        return Response(FinanceAccountListSerializer(accounts, many=True).data)


def _finance_transaction_for_response(pk: int) -> FinancialTransaction:
    return get_object_or_404(
        FinancialTransaction.objects.select_related(
            "account",
            "matched_transaction__account",
        ).prefetch_related("crm_orders", "waybills", "invoices"),
        pk=pk,
    )


class ExchangeRatesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("finance")]

    def get(self, request):
        snapshot = current_exchange_rates()
        return Response(
            ExchangeRatesSerializer({"date": snapshot.rates_date, "rates": snapshot.rates}).data
        )


GALLERY_PAGE_SIZE = 24


def gallery_images():
    latest = (
        CrmOrderReadyImage.objects.filter(order=OuterRef("order"))
        .order_by("-position", "-id")
        .values("id")[:1]
    )
    return (
        CrmOrderReadyImage.objects.filter(order__deleted=False, id=Subquery(latest))
        .select_related("order")
        .order_by("-id")
    )


CLIENTS_PAGE_SIZE = 50


def clients_annotated():
    live = Q(orders__deleted=False)
    return Client.objects.annotate(
        orders_count=Count("orders", filter=live),
        first_date=Min("orders__date", filter=live),
        last_date=Max("orders__date", filter=live),
        revenue=Coalesce(
            Sum(F("orders__cake_price") + F("orders__delivery_price"), filter=live),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        ),
    )


def clients_queryset():
    return clients_annotated().filter(orders_count__gt=0)


class CrmClientListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("clients")]

    def get(self, request):
        query_serializer = CrmClientQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        query = query_serializer.validated_data
        clients = clients_queryset()
        name = query.get("name", "")
        if name:
            clients = clients.filter(Q(name__icontains=name) | Q(names__icontains=name))
        nickname = query.get("nickname", "")
        if nickname:
            clients = clients.filter(Q(nickname__icontains=nickname) | Q(nicknames__icontains=nickname))
        phone = query.get("phone", "")
        if phone:
            clients = clients.filter(phones__icontains=phone)
        orders_min = query.get("orders_min")
        if orders_min is not None:
            clients = clients.filter(orders_count__gte=orders_min)
        orders_max = query.get("orders_max")
        if orders_max is not None:
            clients = clients.filter(orders_count__lte=orders_max)
        last_from = query.get("last_from")
        if last_from is not None:
            clients = clients.filter(last_date__gte=last_from)
        last_to = query.get("last_to")
        if last_to is not None:
            clients = clients.filter(last_date__lte=last_to)
        ordering = query.get("ordering", "-last")
        clients = clients.order_by(CLIENT_ORDERING[ordering], "id")
        page_number = query.get("page", 1)
        page = Paginator(clients, CLIENTS_PAGE_SIZE).page(page_number)
        return Response(
            {
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": CrmClientSerializer(page.object_list, many=True).data,
            }
        )


class CrmClientDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("clients")]

    def get(self, request, pk: int):
        client = get_object_or_404(clients_annotated(), pk=pk)
        orders = list(
            CrmOrder.objects.filter(client_id=client.id, deleted=False)
            .prefetch_related("images")
            .order_by("-date", "-id")
        )
        data = CrmClientSerializer(client).data
        data["orders"] = CrmClientOrderHistorySerializer(
            orders,
            many=True,
            context={"request": request},
        ).data
        return Response(data)

    def patch(self, request, pk: int):
        client = get_object_or_404(Client.objects.all(), pk=pk)
        serializer = CrmClientWriteSerializer(client, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        client = clients_annotated().get(pk=client.pk)
        orders = list(
            CrmOrder.objects.filter(client_id=client.id, deleted=False)
            .prefetch_related("images")
            .order_by("-date", "-id")
        )
        data = CrmClientSerializer(client).data
        data["orders"] = CrmClientOrderHistorySerializer(
            orders,
            many=True,
            context={"request": request},
        ).data
        return Response(data)


class CrmClientReviewListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("clients")]

    def get(self, request):
        query_serializer = CrmClientPageQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        page_number = query_serializer.validated_data.get("page", 1)
        reviews = (
            CrmOrderReview.objects.filter(order__deleted=False)
            .select_related("order", "order__client")
            .prefetch_related("order__events", "order__sms_messages")
            .order_by("-created_at", "-id")
        )
        page = Paginator(reviews, CLIENTS_PAGE_SIZE).page(page_number)
        return Response(
            {
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": CrmClientReviewListSerializer(page.object_list, many=True).data,
            }
        )


class CrmClientReviewSmsListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("clients")]

    def get(self, request):
        query_serializer = CrmClientPageQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        page_number = query_serializer.validated_data.get("page", 1)
        messages = (
            CrmOrderSms.objects.filter(review_requested=True, order__deleted=False)
            .select_related("order", "order__client")
            .prefetch_related("order__events")
            .order_by("-created_at", "-id")
        )
        page = Paginator(messages, CLIENTS_PAGE_SIZE).page(page_number)
        reviews = {
            review.order_id: review
            for review in CrmOrderReview.objects.filter(
                order_id__in=[sms.order_id for sms in page.object_list]
            )
        }
        return Response(
            {
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": CrmClientReviewSmsListSerializer(
                    page.object_list,
                    many=True,
                    context={"reviews": reviews},
                ).data,
            }
        )


class CrmGalleryView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("gallery")]

    def get(self, request):
        page_param = request.query_params.get("page")
        page_number = 1 if page_param is None else int(page_param)
        page = Paginator(gallery_images(), GALLERY_PAGE_SIZE).page(page_number)
        public_base_url = request.build_absolute_uri("/").rstrip("/")
        results = [
            {
                "id": image.pk,
                "order_id": image.order_id,
                "order_date": image.order.date.isoformat(),
                "image": gallery_image(image.image.name, public_base_url),
            }
            for image in page.object_list
        ]
        return Response(
            {
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": results,
            }
        )


@method_decorator(csrf_exempt, name="dispatch")
class FlowwowWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        body = request.body
        signature = request.headers.get("X-Webhook-Signature")
        if not verify_webhook_signature(body, signature):
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        uuid_value = payload.get("uuid")
        if not uuid_value:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        if FlowwowWebhookEvent.objects.filter(uuid=uuid_value).exists():
            return Response(status=status.HTTP_200_OK)
        log_webhook(payload, body)
        process_flowwow_webhook(payload)
        FlowwowWebhookEvent.objects.get_or_create(uuid=uuid_value)
        return Response(status=status.HTTP_200_OK)
