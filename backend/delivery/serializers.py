from rest_framework import serializers

from accounts.models import chef_identity
from catalog.responsive_urls import detail_image
from crm.google_maps import cached_google_maps_url
from crm.models import CrmOrder
from crm.phone import links_for_stored
from crm.yandex_maps import cached_yandex_maps_url
from delivery.models import CourierLocation, DeliveryTask
from delivery.tasks import courier_item_rows


class CourierLoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField()


class CourierDeviceSerializer(serializers.Serializer):
    fcm_token = serializers.CharField(allow_blank=True)
    app_version = serializers.CharField(allow_blank=True)


class CourierLocationPointSerializer(serializers.Serializer):
    lat = serializers.DecimalField(max_digits=9, decimal_places=6)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6)
    accuracy_meters = serializers.FloatField(allow_null=True)
    recorded_at = serializers.DateTimeField()


class CourierLocationsSerializer(serializers.Serializer):
    points = CourierLocationPointSerializer(many=True)


class CourierPaymentSerializer(serializers.Serializer):
    payment_type = serializers.ChoiceField(
        choices=[
            choice
            for choice in CrmOrder.PAYMENT_TYPE_CHOICES
            if choice[0] != CrmOrder.PAYMENT_UNKNOWN
        ]
    )


class CourierResolveYandexAddressSerializer(serializers.Serializer):
    address = serializers.CharField()


class DeliveryTaskQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)


class DeliveryAssignSerializer(serializers.Serializer):
    courier_id = serializers.IntegerField()


class DeliveryTaskPatchSerializer(serializers.Serializer):
    courier_id = serializers.IntegerField(allow_null=True)


class DeliveryCourierQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)


class DeliveryTaskSerializer(serializers.ModelSerializer):
    order_id = serializers.IntegerField(source="order.id")
    courier_status = serializers.CharField(source="status")
    pickup_at = serializers.DateTimeField(allow_null=True)
    deliver_by = serializers.SerializerMethodField()
    delivery_duration_seconds = serializers.IntegerField(
        source="order.delivery_duration_seconds",
        allow_null=True,
    )
    address = serializers.CharField(source="order.delivery_address")
    map_url = serializers.SerializerMethodField()
    yandex_map_url = serializers.SerializerMethodField()
    contact = serializers.CharField(source="order.contact")
    nickname = serializers.CharField(source="order.nickname")
    is_gift = serializers.BooleanField(source="order.is_gift")
    phones = serializers.SerializerMethodField()
    description = serializers.CharField(source="order.description")
    items = serializers.SerializerMethodField()
    total_price = serializers.SerializerMethodField()
    amount_due = serializers.SerializerMethodField()
    is_paid = serializers.BooleanField(source="order.is_paid")
    payment_type = serializers.CharField(source="order.payment_type")
    images = serializers.SerializerMethodField()
    courier_id = serializers.IntegerField()
    courier_name = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryTask
        fields = [
            "id",
            "order_id",
            "courier_status",
            "pickup_at",
            "deliver_by",
            "delivery_duration_seconds",
            "address",
            "map_url",
            "yandex_map_url",
            "contact",
            "nickname",
            "is_gift",
            "phones",
            "description",
            "items",
            "total_price",
            "amount_due",
            "is_paid",
            "payment_type",
            "images",
            "courier_id",
            "courier_name",
        ]

    def get_deliver_by(self, task: DeliveryTask):
        order = task.order
        if order.time_end is not None:
            return order.time_end
        return order.time_start

    def get_map_url(self, task: DeliveryTask) -> str | None:
        if not task.order.delivery_address:
            return None
        return cached_google_maps_url(task.order.delivery_address)

    def get_yandex_map_url(self, task: DeliveryTask) -> str | None:
        if not task.order.delivery_address:
            return None
        return cached_yandex_maps_url(task.order.delivery_address)

    def get_phones(self, task: DeliveryTask) -> list[dict[str, str | None]]:
        phones: list[dict[str, str | None]] = []
        for phone in task.order.phones:
            links = links_for_stored(phone["value"])
            links["party"] = phone["party"]
            phones.append(links)
        return phones

    def get_items(self, task: DeliveryTask) -> list[dict[str, str | None]]:
        return courier_item_rows(task.order)

    def get_total_price(self, task: DeliveryTask) -> str:
        return str(task.order.total_price)

    def get_amount_due(self, task: DeliveryTask) -> str:
        return str(task.order.total_price - task.order.prepayment)

    def get_images(self, task: DeliveryTask) -> list[dict[str, str]]:
        public_base_url = self.context["request"].build_absolute_uri("/").rstrip("/")
        return [
            detail_image(image.image.name, public_base_url)
            for image in task.order.images.order_by("position", "id")
        ]

    def get_courier_name(self, task: DeliveryTask) -> str:
        name, _url, _nick, _gender = chef_identity(task.courier)
        return name


class DeliveryCourierSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    is_active_courier = serializers.BooleanField()
    last_seen_at = serializers.DateTimeField(allow_null=True)
    last_location = serializers.SerializerMethodField()
    work_day = serializers.BooleanField()

    def get_last_location(self, row: dict) -> dict | None:
        location = row["last_location"]
        if location is None:
            return None
        return {
            "lat": str(location.lat),
            "lng": str(location.lng),
            "accuracy_meters": location.accuracy_meters,
            "recorded_at": location.recorded_at,
        }
