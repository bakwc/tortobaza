from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import chef_identity
from accounts.permissions import SectionPermission
from attendance.models import ScheduleDay
from delivery.models import CourierDevice, CourierLocation, DeliveryTask
from delivery.serializers import (
    DeliveryAssignSerializer,
    DeliveryCourierQuerySerializer,
    DeliveryCourierSerializer,
    DeliveryTaskPatchSerializer,
    DeliveryTaskQuerySerializer,
    DeliveryTaskSerializer,
)
from delivery.tasks import assign_order, unassign_task

_TB = ZoneInfo("Asia/Tbilisi")


class DeliveryTaskListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("delivery")]

    def get(self, request):
        query = DeliveryTaskQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        target_date = query.validated_data.get("date")
        if target_date is None:
            target_date = timezone.now().astimezone(_TB).date()
        tasks = (
            DeliveryTask.objects.filter(order__date=target_date, order__deleted=False)
            .select_related("order", "courier")
            .prefetch_related("order__images", "order__items__tech_card")
        )
        return Response(
            {
                "date": target_date.isoformat(),
                "tasks": DeliveryTaskSerializer(tasks, many=True, context={"request": request}).data,
            }
        )


class DeliveryOrderAssignView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("delivery")]

    def post(self, request, order_id: int):
        serializer = DeliveryAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = assign_order(order_id, serializer.validated_data["courier_id"], request.user)
        task = DeliveryTask.objects.select_related("order", "courier").prefetch_related(
            "order__images",
            "order__items__tech_card",
        ).get(
            pk=task.pk
        )
        return Response(DeliveryTaskSerializer(task, context={"request": request}).data)


class DeliveryTaskDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("delivery")]

    def patch(self, request, pk: int):
        serializer = DeliveryTaskPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = get_object_or_404(DeliveryTask, pk=pk)
        courier_id = serializer.validated_data["courier_id"]
        if courier_id is None:
            unassign_task(task.pk)
            return Response(status=204)
        task = assign_order(task.order_id, courier_id, request.user)
        task = DeliveryTask.objects.select_related("order", "courier").prefetch_related(
            "order__images",
            "order__items__tech_card",
        ).get(
            pk=task.pk
        )
        return Response(DeliveryTaskSerializer(task, context={"request": request}).data)


class DeliveryCourierListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, SectionPermission("delivery")]

    def get(self, request):
        query = DeliveryCourierQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        target_date = query.validated_data.get("date")
        if target_date is None:
            target_date = timezone.now().astimezone(_TB).date()
        users = list(User.objects.filter(is_active=True).select_related("profile"))
        last_seen = {
            row["user_id"]: row["last_seen"]
            for row in CourierDevice.objects.values("user_id").annotate(last_seen=Max("last_seen_at"))
        }
        last_locations = {}
        for location in CourierLocation.objects.order_by("user_id", "-recorded_at", "-id"):
            if location.user_id not in last_locations:
                last_locations[location.user_id] = location
        work_ids = set(
            ScheduleDay.objects.filter(date=target_date, day_type=ScheduleDay.WORK).values_list(
                "user_id",
                flat=True,
            )
        )
        rows = []
        for user in users:
            profile = getattr(user, "profile", None)
            is_active_courier = bool(profile is not None and profile.is_active_courier)
            name, _url, _nick, _gender = chef_identity(user)
            rows.append(
                {
                    "id": user.id,
                    "name": name,
                    "is_active_courier": is_active_courier,
                    "last_seen_at": last_seen.get(user.id),
                    "last_location": last_locations.get(user.id),
                    "work_day": user.id in work_ids,
                }
            )
        rows.sort(key=lambda row: (not row["is_active_courier"], row["name"].casefold(), row["id"]))
        return Response({"couriers": DeliveryCourierSerializer(rows, many=True).data})
