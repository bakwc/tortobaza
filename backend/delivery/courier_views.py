from zoneinfo import ZoneInfo

from django.contrib.auth import authenticate
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserProfile
from crm.models import CrmOrder, CrmOrderEvent
from crm.order_status import mark_order_paid, set_order_status
from crm.yandex_maps import resolve_yandex_maps_url
from delivery.authentication import CourierTokenAuthentication
from delivery.locations import record_courier_locations
from delivery.models import CourierDevice, DeliveryTask
from delivery.serializers import (
    CourierDeviceSerializer,
    CourierLocationsSerializer,
    CourierLoginSerializer,
    CourierPaymentSerializer,
    CourierResolveYandexAddressSerializer,
    DeliveryTaskQuerySerializer,
    DeliveryTaskSerializer,
)
from delivery.tasks import sync_order

_TB = ZoneInfo("Asia/Tbilisi")


def _courier_tasks(user):
    return DeliveryTask.objects.filter(courier=user).select_related("order", "courier").prefetch_related(
        "order__images",
        "order__items__tech_card",
    )


@method_decorator(csrf_exempt, name="dispatch")
class CourierLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = CourierLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request=request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            raise PermissionDenied()
        if not UserProfile.objects.filter(user_id=user.pk, is_active_courier=True).exists():
            raise PermissionDenied()
        device = CourierDevice.objects.create(user=user)
        return Response({"token": device.token})


@method_decorator(csrf_exempt, name="dispatch")
class CourierDeviceView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def put(self, request):
        serializer = CourierDeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = request.courier_device
        device.fcm_token = serializer.validated_data["fcm_token"]
        device.app_version = serializer.validated_data["app_version"]
        device.save(update_fields=["fcm_token", "app_version"])
        return Response(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class CourierTaskListView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = DeliveryTaskQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        target_date = query.validated_data.get("date")
        if target_date is None:
            target_date = timezone.now().astimezone(_TB).date()
        tasks = _courier_tasks(request.user).filter(order__date=target_date, order__deleted=False)
        return Response(
            {
                "date": target_date.isoformat(),
                "tasks": DeliveryTaskSerializer(tasks, many=True, context={"request": request}).data,
            }
        )


def _locked_task(user, pk: int) -> DeliveryTask:
    return get_object_or_404(
        DeliveryTask.objects.select_for_update().select_related("order"),
        pk=pk,
        courier=user,
    )


@method_decorator(csrf_exempt, name="dispatch")
class CourierTaskInDeliveryView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        with transaction.atomic():
            task = _locked_task(request.user, pk)
            if task.status != DeliveryTask.STATUS_TO_DELIVER:
                raise ValidationError({"status": "Task is not ready for delivery."})
            set_order_status(
                task.order_id,
                CrmOrder.STATUS_IN_DELIVERY,
                request.user,
                CrmOrderEvent.SOURCE_COURIER,
            )
            sync_order(task.order_id)
            task = _courier_tasks(request.user).get(pk=pk)
        return Response(DeliveryTaskSerializer(task, context={"request": request}).data)


@method_decorator(csrf_exempt, name="dispatch")
class CourierTaskDeliveredView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        with transaction.atomic():
            task = _locked_task(request.user, pk)
            if task.status != DeliveryTask.STATUS_IN_DELIVERY:
                raise ValidationError({"status": "Task is not in delivery."})
            set_order_status(
                task.order_id,
                CrmOrder.STATUS_DELIVERED,
                request.user,
                CrmOrderEvent.SOURCE_COURIER,
            )
            sync_order(task.order_id)
            task = _courier_tasks(request.user).get(pk=pk)
        return Response(DeliveryTaskSerializer(task, context={"request": request}).data)


@method_decorator(csrf_exempt, name="dispatch")
class CourierTaskPaymentView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        serializer = CourierPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            task = _locked_task(request.user, pk)
            mark_order_paid(
                task.order_id,
                serializer.validated_data["payment_type"],
                request.user,
                CrmOrderEvent.SOURCE_COURIER,
            )
            sync_order(task.order_id)
            task = _courier_tasks(request.user).get(pk=pk)
        return Response(DeliveryTaskSerializer(task, context={"request": request}).data)


@method_decorator(csrf_exempt, name="dispatch")
class CourierResolveYandexAddressView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CourierResolveYandexAddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        url = resolve_yandex_maps_url(serializer.validated_data["address"])
        return Response({"url": url})


@method_decorator(csrf_exempt, name="dispatch")
class CourierLocationsView(APIView):
    authentication_classes = [CourierTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CourierLocationsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record_courier_locations(request.user, serializer.validated_data["points"])
        return Response(status=status.HTTP_204_NO_CONTENT)
