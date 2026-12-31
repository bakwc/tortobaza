from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth.models import User
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from accounts.models import chef_identity
from accounts.permissions import (
    can_edit,
    can_see_order_address,
    can_see_order_contacts,
    can_see_order_price,
    can_set_order_status,
    can_view,
    redact_order_field_changes,
    requires_ready_photo,
)
from catalog.responsive_urls import detail_image
from crm.flowwow import sync_flowwow_order_status_from_crm
from crm.flowwow_statement import ACCOUNT_NAME as FLOWWOW_ACCOUNT_NAME
from crm.order_status import apply_order_status
from crm.google_maps import cached_google_maps_url
from crm.history import USER_ID_FIELDS, record_crm_order_event, snapshot_crm_order
from crm.manual_transactions import PAIR_CREATE, PAIR_LINK, PAIR_NONE
from crm.models import (
    Client,
    CrmOrder,
    CrmOrderEvent,
    CrmOrderImage,
    CrmOrderItem,
    CrmOrderReadyImage,
    CrmOrderItemLine,
    CrmOrderItemModifier,
    CrmOrderReview,
    CrmOrderSms,
    FinancialAccount,
    FinancialTransaction,
    ResolvedTelegramPhone,
    LeadVertical,
    SocialKeyword,
    SocialLead,
    SocialMessage,
    SocialNetwork,
    SocialSearchQuery,
    SocialSource,
)
from crm.paypal_link import assign_crm_payment_link
from crm.phone import links_for_stored
from crm.review_sms import order_delivered_at
from menu.models import Ingredient, Modifier, SemiProduct, TechCard
from menu.recipes import modifier_lines_sale_price, modifiers_sale_price, order_cost, order_item_errors
from orders.email import schedule_order_confirmed_email


def _telegram_resolved(context: dict) -> dict[str, bool]:
    flags = context.get("telegram_resolved")
    if flags is None:
        flags = dict(ResolvedTelegramPhone.objects.values_list("number", "resolved"))
        context["telegram_resolved"] = flags
    return flags


def _request_user(context: dict):
    request = context.get("request")
    if request is None:
        return None
    return request.user


def _sees_order_contacts(context: dict, fulfillment_type: str) -> bool:
    user = _request_user(context)
    if user is None:
        return False
    return can_see_order_contacts(user, fulfillment_type)


def _sees_client(context: dict) -> bool:
    user = _request_user(context)
    if user is None:
        return False
    return can_view(user, "clients")


def _sees_order_address(context: dict, fulfillment_type: str) -> bool:
    user = _request_user(context)
    if user is None:
        return False
    return can_see_order_address(user, fulfillment_type)


def _sees_order_price(context: dict, fulfillment_type: str) -> bool:
    user = _request_user(context)
    if user is None:
        return False
    return can_see_order_price(user, fulfillment_type)


def _blank_order_prices(data: dict) -> None:
    data["cake_price"] = None
    data["delivery_price"] = None
    data["prepayment"] = None
    data["payment_type"] = None
    for item in data["items"]:
        item["price"] = None
        item["base_price"] = None
        for modifier in item["modifiers"]:
            modifier["price"] = None
        for line in item["lines"]:
            line["price"] = None


def order_phones(instance: CrmOrder, context: dict) -> list[dict[str, str | None]]:
    flags = _telegram_resolved(context)
    phones: list[dict[str, str | None]] = []
    for phone in instance.phones:
        links = links_for_stored(phone["value"])
        value = phone["value"]
        if value.isdigit() and value in flags and not flags[value]:
            links["telegram"] = None
        links["party"] = phone["party"]
        phones.append(links)
    return phones


class CrmOrderImageSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderImage
        fields = ["id", "image", "position"]

    def get_image(self, obj: CrmOrderImage) -> dict[str, str]:
        public_base_url = self.context["request"].build_absolute_uri("/").rstrip("/")
        return detail_image(obj.image.name, public_base_url)


class CrmOrderReadyImageSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderReadyImage
        fields = ["id", "image", "position"]

    def get_image(self, obj: CrmOrderReadyImage) -> dict[str, str]:
        public_base_url = self.context["request"].build_absolute_uri("/").rstrip("/")
        return detail_image(obj.image.name, public_base_url)


def ensure_ready_photos(instance: CrmOrder | None, attrs: dict, user) -> None:
    status = attrs.get("status")
    if status != CrmOrder.STATUS_READY:
        return
    if instance is not None and instance.status == CrmOrder.STATUS_READY:
        return
    if not requires_ready_photo(user):
        return
    uploaded = attrs.get("ready_images", [])
    existing = 0 if instance is None else instance.ready_images.count()
    if existing + len(uploaded) == 0:
        raise serializers.ValidationError({"status": "Ready status requires a photo."})


def save_ready_images(order: CrmOrder, images: list) -> None:
    position = order.ready_images.count()
    for image in images:
        CrmOrderReadyImage.objects.create(order=order, image=image, position=position)
        position += 1


def _surcharge(amount: Decimal) -> str | None:
    quantized = amount.quantize(_CENT)
    if quantized == 0:
        return None
    return str(quantized)


class CrmOrderItemModifierSerializer(serializers.ModelSerializer):
    modifier_name = serializers.CharField(source="modifier.name", read_only=True)
    group = serializers.IntegerField(source="modifier.group_id", read_only=True)
    price = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderItemModifier
        fields = ["id", "modifier", "modifier_name", "group", "quantity", "price"]

    def get_price(self, obj: CrmOrderItemModifier) -> str | None:
        card = obj.item.tech_card
        if card is None:
            return None
        if card.kind == TechCard.KIND_WEIGHTED and (obj.item.weight_kg is None or card.basis_weight_kg is None):
            return None
        amount = modifier_lines_sale_price(
            card.modifier_lines.all(),
            card,
            obj.item.weight_kg,
            obj.item.quantity,
            [(obj.modifier, obj.quantity)],
        )
        return _surcharge(amount)


class CrmOrderItemLineSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    unit = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderItemLine
        fields = ["id", "ingredient", "semi_product", "tech_card", "name", "unit", "quantity", "price"]

    def get_name(self, obj: CrmOrderItemLine) -> str:
        return obj.component.name

    def get_unit(self, obj: CrmOrderItemLine) -> str:
        return obj.component.unit

    def get_price(self, obj: CrmOrderItemLine) -> str | None:
        return _surcharge(extra_line_sale_price(obj.tech_card, obj.quantity))


class CrmOrderItemSerializer(serializers.ModelSerializer):
    tech_card_name = serializers.CharField(source="tech_card.name", read_only=True, allow_null=True)
    tech_card_kind = serializers.CharField(source="tech_card.kind", read_only=True, allow_null=True)
    base_price = serializers.SerializerMethodField()
    modifiers = CrmOrderItemModifierSerializer(many=True, read_only=True)
    lines = CrmOrderItemLineSerializer(many=True, read_only=True)

    class Meta:
        model = CrmOrderItem
        fields = [
            "id",
            "tech_card",
            "tech_card_name",
            "tech_card_kind",
            "quantity",
            "weight_kg",
            "price",
            "base_price",
            "comment",
            "needs_review",
            "position",
            "modifiers",
            "lines",
        ]

    def to_representation(self, instance):
        for row in instance.modifiers.all():
            row.item = instance
        return super().to_representation(instance)

    def get_base_price(self, obj: CrmOrderItem) -> str | None:
        card = obj.tech_card
        if card is None or card.sale_price is None:
            return None
        if card.kind == TechCard.KIND_WEIGHTED:
            if obj.weight_kg is None or card.basis_weight_kg is None:
                return None
            amount = card.sale_price * obj.weight_kg / card.basis_weight_kg * obj.quantity
        else:
            amount = card.sale_price * obj.quantity
        return str(amount.quantize(_CENT))


class CrmOrderItemModifierInputSerializer(serializers.Serializer):
    modifier = serializers.PrimaryKeyRelatedField(queryset=Modifier.objects.select_related("group"))
    quantity = serializers.IntegerField(min_value=1)


class CrmOrderItemLineInputSerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all(), allow_null=True)
    semi_product = serializers.PrimaryKeyRelatedField(queryset=SemiProduct.objects.all(), allow_null=True)
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all(), allow_null=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))

    def validate(self, attrs):
        chosen = [attrs["ingredient"], attrs["semi_product"], attrs["tech_card"]]
        if sum(value is not None for value in chosen) != 1:
            raise serializers.ValidationError("Pass exactly one of ingredient, semi_product or tech_card.")
        return attrs


_CENT = Decimal("0.01")


def extra_line_sale_price(card: TechCard | None, quantity: Decimal) -> Decimal:
    if card is None or card.sale_price is None:
        return Decimal("0")
    if card.kind == TechCard.KIND_WEIGHTED:
        return card.sale_price * (quantity / Decimal("1000")) / card.basis_weight_kg
    return card.sale_price * quantity


def extra_lines_sale_price(lines: list[dict]) -> Decimal:
    total = Decimal("0")
    for row in lines:
        total += extra_line_sale_price(row["tech_card"], row["quantity"])
    return total


def crm_item_sale_price(
    tech_card: TechCard,
    quantity: int,
    weight_kg: Decimal | None,
    modifiers: list[tuple[Modifier, int]],
    lines: list[dict],
) -> Decimal:
    sale_price = tech_card.sale_price
    if sale_price is None:
        raise serializers.ValidationError("Tech card has no sale price.")
    if tech_card.kind == TechCard.KIND_WEIGHTED:
        amount = sale_price * weight_kg / tech_card.basis_weight_kg * quantity
    else:
        amount = sale_price * quantity
    amount += modifiers_sale_price(tech_card, weight_kg, quantity, modifiers)
    amount += extra_lines_sale_price(lines)
    return amount.quantize(_CENT)


class CrmOrderItemInputSerializer(serializers.Serializer):
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all(), allow_null=True)
    quantity = serializers.IntegerField(min_value=1)
    weight_kg = serializers.DecimalField(max_digits=6, decimal_places=3, allow_null=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    comment = serializers.CharField(allow_blank=True)
    needs_review = serializers.BooleanField()
    modifiers = CrmOrderItemModifierInputSerializer(many=True)
    lines = CrmOrderItemLineInputSerializer(many=True)

    def validate(self, attrs):
        errors = order_item_errors(
            attrs["tech_card"],
            attrs["weight_kg"],
            [(row["modifier"], row["quantity"]) for row in attrs["modifiers"]],
        )
        if errors:
            raise serializers.ValidationError(errors)
        tech_card = attrs["tech_card"]
        if tech_card is not None:
            attrs["price"] = crm_item_sale_price(
                tech_card,
                attrs["quantity"],
                attrs["weight_kg"],
                [(row["modifier"], row["quantity"]) for row in attrs["modifiers"]],
                attrs["lines"],
            )
        return attrs


class CrmOrderItemCostSerializer(serializers.Serializer):
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all())
    quantity = serializers.IntegerField(min_value=1)
    weight_kg = serializers.DecimalField(max_digits=6, decimal_places=3, allow_null=True)
    modifiers = CrmOrderItemModifierInputSerializer(many=True)
    lines = CrmOrderItemLineInputSerializer(many=True)

    def validate(self, attrs):
        tech_card = attrs["tech_card"]
        weight_kg = attrs["weight_kg"]
        if tech_card.kind == TechCard.KIND_WEIGHTED and (weight_kg is None or weight_kg <= 0):
            raise serializers.ValidationError(
                {"weight_kg": "Weight is required for a per kilogram tech card."}
            )
        return attrs


_ITEMS_REQUIRED = "Set order items without review before confirming."


def confirmation_blocked_by_saved_items(order: CrmOrder) -> bool:
    rows = list(order.items.all())
    if not rows:
        return True
    return any(row.needs_review for row in rows)


def _confirmation_blocked_by_item_payload(items: list[dict]) -> bool:
    if not items:
        return True
    return any(item["needs_review"] for item in items)


def replace_crm_order_items(order: CrmOrder, items: list[dict]) -> None:
    order.items.all().delete()
    for position, item in enumerate(items):
        crm_item = CrmOrderItem.objects.create(
            order=order,
            tech_card=item["tech_card"],
            quantity=item["quantity"],
            weight_kg=item["weight_kg"],
            price=item["price"],
            comment=item["comment"],
            needs_review=item["needs_review"],
            position=position,
        )
        for row in item["modifiers"]:
            CrmOrderItemModifier.objects.create(item=crm_item, modifier=row["modifier"], quantity=row["quantity"])
        for row in item["lines"]:
            CrmOrderItemLine.objects.create(
                item=crm_item,
                ingredient=row["ingredient"],
                semi_product=row["semi_product"],
                tech_card=row["tech_card"],
                quantity=row["quantity"],
            )


class CrmOrderReviewSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    text = serializers.CharField(allow_blank=True, max_length=500)


class CrmOrderSerializer(serializers.ModelSerializer):
    images = CrmOrderImageSerializer(many=True, read_only=True)
    ready_images = CrmOrderReadyImageSerializer(many=True, read_only=True)
    items = CrmOrderItemSerializer(many=True, read_only=True)
    cake_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    delivery_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    prepayment = serializers.DecimalField(max_digits=10, decimal_places=2)
    phones = serializers.SerializerMethodField()
    taken_by_name = serializers.CharField(read_only=True, allow_null=True)
    taken_by_telegram_url = serializers.CharField(read_only=True, allow_null=True)
    taken_by_gender = serializers.CharField(read_only=True, allow_null=True)
    created_by_name = serializers.CharField(read_only=True, allow_null=True)
    created_by_telegram_url = serializers.CharField(read_only=True, allow_null=True)
    created_by_gender = serializers.CharField(read_only=True, allow_null=True)
    delivered_by_name = serializers.CharField(read_only=True, allow_null=True)
    delivered_by_telegram_url = serializers.CharField(read_only=True, allow_null=True)
    delivered_by_gender = serializers.CharField(read_only=True, allow_null=True)
    payment_url = serializers.SerializerMethodField()
    client_id = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrder
        fields = [
            "id",
            "client_token",
            "review_token",
            "client_id",
            "client_name",
            "date",
            "time_start",
            "time_end",
            "when_ready",
            "contact",
            "is_gift",
            "is_problem",
            "phones",
            "nickname",
            "delivery_address",
            "delivery_distance_meters",
            "delivery_duration_seconds",
            "fulfillment_type",
            "status",
            "taken_by_name",
            "taken_by_telegram_url",
            "taken_by_gender",
            "created_by_name",
            "created_by_telegram_url",
            "created_by_gender",
            "delivered_by_name",
            "delivered_by_telegram_url",
            "delivered_by_gender",
            "weight",
            "filling",
            "description",
            "internal_description",
            "cake_price",
            "delivery_price",
            "prepayment",
            "is_paid",
            "payment_type",
            "payment_date",
            "payment_url",
            "created_at",
            "updated_at",
            "images",
            "ready_images",
            "items",
        ]

    def get_payment_url(self, instance: CrmOrder) -> str | None:
        user = _request_user(self.context)
        if user is None or not can_view(user, "order_payment_link"):
            return None
        if instance.paypal_payment_url == "":
            return None
        return instance.paypal_payment_url

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not _sees_order_contacts(self.context, instance.fulfillment_type):
            data["contact"] = ""
            data["nickname"] = ""
            data["client_id"] = None
            data["client_name"] = None
        elif not _sees_client(self.context):
            data["client_id"] = None
            data["client_name"] = None
        if not _sees_order_address(self.context, instance.fulfillment_type):
            data["delivery_address"] = ""
        if not _sees_order_price(self.context, instance.fulfillment_type):
            _blank_order_prices(data)
        if self.context.get("show_food_cost"):
            data["food_cost"] = str(order_cost(instance))
        if instance.taken_by_id:
            name, url, _nick, gender = chef_identity(instance.taken_by)
            data["taken_by_name"] = name
            data["taken_by_telegram_url"] = url
            data["taken_by_gender"] = gender
        else:
            data["taken_by_name"] = None
            data["taken_by_telegram_url"] = None
            data["taken_by_gender"] = None
        if instance.created_by_id:
            name, url, _nick, gender = chef_identity(instance.created_by)
            data["created_by_name"] = name
            data["created_by_telegram_url"] = url
            data["created_by_gender"] = gender
        else:
            data["created_by_name"] = None
            data["created_by_telegram_url"] = None
            data["created_by_gender"] = None
        if instance.delivered_by_id:
            name, url, _nick, gender = chef_identity(instance.delivered_by)
            data["delivered_by_name"] = name
            data["delivered_by_telegram_url"] = url
            data["delivered_by_gender"] = gender
        else:
            data["delivered_by_name"] = None
            data["delivered_by_telegram_url"] = None
            data["delivered_by_gender"] = None
        return data

    def get_phones(self, instance: CrmOrder) -> list[dict[str, str | None]]:
        if not _sees_order_contacts(self.context, instance.fulfillment_type):
            return []
        return order_phones(instance, self.context)

    def get_client_id(self, instance: CrmOrder) -> int | None:
        return instance.client_id

    def get_client_name(self, instance: CrmOrder) -> str | None:
        if instance.client_id is None:
            return None
        if instance.client.name:
            return instance.client.name
        if instance.client.nickname:
            return instance.client.nickname
        return ""


class CrmDayOrderSerializer(CrmOrderSerializer):
    client_order_count = serializers.SerializerMethodField()

    class Meta(CrmOrderSerializer.Meta):
        fields = [*CrmOrderSerializer.Meta.fields, "client_order_count"]

    def get_client_order_count(self, instance: CrmOrder) -> int | None:
        return self.context["client_order_counts"][instance.id]


class CrmClientOrderHistorySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    weight = serializers.CharField()
    filling = serializers.CharField()
    status = serializers.CharField()
    total = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()

    def get_total(self, instance: CrmOrder) -> str | None:
        if not _sees_order_price(self.context, instance.fulfillment_type):
            return None
        return str(instance.cake_price + instance.delivery_price)

    def get_image(self, instance: CrmOrder) -> dict[str, str] | None:
        images = list(instance.images.all())
        if not images:
            return None
        public_base_url = self.context["request"].build_absolute_uri("/").rstrip("/")
        return detail_image(images[0].image.name, public_base_url)


def _chef_identity_cached(user, cache: dict) -> tuple[str, str | None, str | None, str]:
    found = cache.get(user.id)
    if found is not None:
        return found
    identity = chef_identity(user)
    cache[user.id] = identity
    return identity


def _user_change_value(user_id: int | None, users_by_id: dict, cache: dict) -> dict | None:
    if user_id is None:
        return None
    user = users_by_id.get(user_id)
    if user is None:
        return {"id": user_id, "name": None, "telegram_url": None, "gender": None}
    name, url, _nick, gender = _chef_identity_cached(user, cache)
    return {"id": user.id, "name": name, "telegram_url": url, "gender": gender}


class CrmOrderEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(read_only=True, allow_null=True)
    actor_telegram_url = serializers.CharField(read_only=True, allow_null=True)
    actor_gender = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = CrmOrderEvent
        fields = [
            "id",
            "created_at",
            "action",
            "source",
            "actor_name",
            "actor_telegram_url",
            "actor_gender",
            "changes",
        ]

    def to_representation(self, instance: CrmOrderEvent):
        data = super().to_representation(instance)
        request = self.context["request"]
        users_by_id = self.context["users_by_id"]
        cache = self.context["identities"]
        changes = {key: value for key, value in instance.changes.items()}
        if not can_edit(request.user, "orders"):
            changes.pop("internal_description", None)
        changes = redact_order_field_changes(
            request.user,
            self.context["fulfillment_type"],
            changes,
        )
        for field in USER_ID_FIELDS:
            change = changes.get(field)
            if change is None:
                continue
            changes[field] = {
                "old": _user_change_value(change["old"], users_by_id, cache),
                "new": _user_change_value(change["new"], users_by_id, cache),
            }
        data["changes"] = changes
        if instance.actor_id is None:
            data["actor_name"] = None
            data["actor_telegram_url"] = None
            data["actor_gender"] = None
        else:
            name, url, _nick, gender = _chef_identity_cached(instance.actor, cache)
            data["actor_name"] = name
            data["actor_telegram_url"] = url
            data["actor_gender"] = gender
        return data


class CrmOrderClientSerializer(serializers.ModelSerializer):
    images = CrmOrderImageSerializer(many=True, read_only=True)
    cake_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    delivery_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    prepayment = serializers.DecimalField(max_digits=10, decimal_places=2)
    phones = serializers.SerializerMethodField()
    google_maps_url = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrder
        fields = [
            "id",
            "date",
            "time_start",
            "time_end",
            "when_ready",
            "contact",
            "is_gift",
            "phones",
            "nickname",
            "delivery_address",
            "delivery_duration_seconds",
            "fulfillment_type",
            "status",
            "weight",
            "filling",
            "description",
            "cake_price",
            "delivery_price",
            "prepayment",
            "is_paid",
            "payment_type",
            "images",
            "google_maps_url",
        ]

    def get_google_maps_url(self, instance: CrmOrder) -> str | None:
        address = instance.delivery_address
        if not address:
            return None
        return cached_google_maps_url(address)

    def get_phones(self, instance: CrmOrder) -> list[dict[str, str | None]]:
        return order_phones(instance, self.context)

    def to_representation(self, instance: CrmOrder) -> dict:
        data = super().to_representation(instance)
        if instance.status == CrmOrder.STATUS_EATEN_BY_OPOSSUMS:
            data["status"] = CrmOrder.STATUS_DELIVERED
        return data


class CrmOrderUpdateSerializer(serializers.ModelSerializer):
    take_in_work = serializers.BooleanField(write_only=True, required=False)
    courier_id = serializers.IntegerField(write_only=True, required=False)
    ready_images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = CrmOrder
        fields = ["status", "is_paid", "is_problem", "take_in_work", "payment_type", "ready_images", "courier_id"]

    def validate(self, attrs):
        if self.instance is not None and self.instance.status == CrmOrder.STATUS_UNCONFIRMED:
            if attrs.get("take_in_work"):
                raise serializers.ValidationError(
                    "Unconfirmed orders can only be moved to new."
                )
            status = attrs.get("status")
            if status is not None and status not in {
                CrmOrder.STATUS_UNCONFIRMED,
                CrmOrder.STATUS_NEW,
            }:
                raise serializers.ValidationError(
                    "Unconfirmed orders can only be moved to new."
                )
            if (
                attrs.get("status") == CrmOrder.STATUS_NEW
                and confirmation_blocked_by_saved_items(self.instance)
            ):
                raise serializers.ValidationError(_ITEMS_REQUIRED)
        if self.instance is not None:
            status = attrs.get("status")
            if status is not None and status != self.instance.status:
                target = status
            elif attrs.get("take_in_work") and self.instance.status == CrmOrder.STATUS_NEW:
                target = CrmOrder.STATUS_IN_WORK
            else:
                target = None
            if target is not None and not can_set_order_status(
                self.context["request"].user,
                self.instance.fulfillment_type,
                target,
            ):
                raise PermissionDenied()
        ensure_ready_photos(self.instance, attrs, self.context["request"].user)
        courier_id = attrs.get("courier_id")
        if courier_id is not None and not User.objects.filter(pk=courier_id, is_active=True).exists():
            raise serializers.ValidationError({"courier_id": "Unknown courier."})
        return attrs

    def update(self, instance, validated_data):
        from delivery.interface import assign_order

        before = snapshot_crm_order(instance)
        previous_status = instance.status
        take_in_work = validated_data.pop("take_in_work", None)
        ready_images = validated_data.pop("ready_images", [])
        status = validated_data.pop("status", None)
        courier_id = validated_data.pop("courier_id", None)
        if courier_id is not None:
            assign_order(instance.pk, courier_id, self.context["request"].user)
            instance.refresh_from_db()
        if take_in_work:
            instance.taken_by = self.context["request"].user
            if instance.status == CrmOrder.STATUS_NEW:
                instance.status = CrmOrder.STATUS_IN_WORK
        if status is not None:
            apply_order_status(instance, status, self.context["request"].user)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        save_ready_images(instance, ready_images)
        record_crm_order_event(
            instance,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.context["request"].user,
            before,
        )
        schedule_order_confirmed_email(instance, previous_status)
        return instance


class CrmOrderWriteSerializer(serializers.ModelSerializer):
    time_start = serializers.TimeField(allow_null=True, required=False)
    time_end = serializers.TimeField(allow_null=True, required=False)
    payment_date = serializers.DateField(allow_null=True, required=False)
    images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=False,
    )
    ready_images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=False,
    )
    delete_image_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    items = serializers.JSONField(binary=True, write_only=True, required=False)

    class Meta:
        model = CrmOrder
        fields = [
            "date",
            "time_start",
            "time_end",
            "when_ready",
            "contact",
            "is_gift",
            "nickname",
            "delivery_address",
            "fulfillment_type",
            "status",
            "weight",
            "filling",
            "description",
            "internal_description",
            "cake_price",
            "delivery_price",
            "prepayment",
            "is_paid",
            "payment_type",
            "payment_date",
            "images",
            "ready_images",
            "delete_image_ids",
            "items",
        ]

    def validate_items(self, value) -> list[dict]:
        serializer = CrmOrderItemInputSerializer(data=value, many=True)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def validate_delete_image_ids(self, value: list[int]) -> list[int]:
        if not self.instance:
            return value
        existing = set(self.instance.images.filter(id__in=value).values_list("id", flat=True))
        missing = set(value) - existing
        if missing:
            raise serializers.ValidationError("Unknown image ids.")
        return value

    def validate(self, attrs):
        if self.instance is not None and self.instance.status == CrmOrder.STATUS_UNCONFIRMED:
            status = attrs.get("status")
            if status is not None and status not in {
                CrmOrder.STATUS_UNCONFIRMED,
                CrmOrder.STATUS_NEW,
            }:
                raise serializers.ValidationError(
                    "Unconfirmed orders can only be moved to new."
                )
            if attrs.get("status", self.instance.status) == CrmOrder.STATUS_NEW:
                if "items" in attrs:
                    blocked = _confirmation_blocked_by_item_payload(attrs["items"])
                else:
                    blocked = confirmation_blocked_by_saved_items(self.instance)
                if blocked:
                    raise serializers.ValidationError(_ITEMS_REQUIRED)
        status = attrs.get("status")
        if status == CrmOrder.STATUS_EATEN_BY_OPOSSUMS:
            current = None if self.instance is None else self.instance.status
            if self.instance is None:
                fulfillment_type = attrs["fulfillment_type"]
            elif "fulfillment_type" in attrs:
                fulfillment_type = attrs["fulfillment_type"]
            else:
                fulfillment_type = self.instance.fulfillment_type
            if status != current and not can_set_order_status(
                self.context["request"].user,
                fulfillment_type,
                status,
            ):
                raise PermissionDenied()
        ensure_ready_photos(self.instance, attrs, self.context["request"].user)
        return attrs

    def create(self, validated_data):
        images = validated_data.pop("images", [])
        ready_images = validated_data.pop("ready_images", [])
        validated_data.pop("delete_image_ids", None)
        items = validated_data.pop("items", None)
        validated_data["created_by"] = self.context["request"].user
        order = CrmOrder.objects.create(**validated_data)
        self._apply_images(order, images, [])
        save_ready_images(order, ready_images)
        if items is not None:
            replace_crm_order_items(order, items)
        record_crm_order_event(
            order,
            CrmOrderEvent.ACTION_CREATED,
            CrmOrderEvent.SOURCE_CRM,
            self.context["request"].user,
            None,
        )
        return order

    def update(self, instance, validated_data):
        before = snapshot_crm_order(instance)
        previous_status = instance.status
        previous_cake_price = instance.cake_price
        previous_delivery_price = instance.delivery_price
        previous_prepayment = instance.prepayment
        images = validated_data.pop("images", [])
        ready_images = validated_data.pop("ready_images", [])
        delete_image_ids = validated_data.pop("delete_image_ids", [])
        items = validated_data.pop("items", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        prices_changed = (
            instance.cake_price != previous_cake_price
            or instance.delivery_price != previous_delivery_price
            or instance.prepayment != previous_prepayment
        )
        if instance.paypal_link_id and prices_changed and instance.total_price - instance.prepayment > 0:
            assign_crm_payment_link(instance)
        if (
            previous_status == CrmOrder.STATUS_UNCONFIRMED
            and instance.status == CrmOrder.STATUS_NEW
            and instance.created_by_id is None
        ):
            instance.created_by = self.context["request"].user
        sync_flowwow_order_status_from_crm(instance, previous_status)
        instance.save()
        self._apply_images(instance, images, delete_image_ids)
        save_ready_images(instance, ready_images)
        if items is not None:
            replace_crm_order_items(instance, items)
        record_crm_order_event(
            instance,
            CrmOrderEvent.ACTION_UPDATED,
            CrmOrderEvent.SOURCE_CRM,
            self.context["request"].user,
            before,
        )
        schedule_order_confirmed_email(instance, previous_status)
        return instance

    def _apply_images(self, order: CrmOrder, images: list, delete_image_ids: list[int]) -> None:
        if delete_image_ids:
            CrmOrderImage.objects.filter(order=order, id__in=delete_image_ids).delete()
        kept = list(order.images.order_by("position", "id"))
        position = 0
        for img in kept:
            img.position = position
            img.save(update_fields=["position"])
            position += 1
        for image in images:
            CrmOrderImage.objects.create(order=order, image=image, position=position)
            position += 1


class ResolveYandexAddressSerializer(serializers.Serializer):
    address = serializers.CharField()


class ResolveGoogleAddressSerializer(serializers.Serializer):
    address = serializers.CharField()


class CrmOrderQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    month = serializers.RegexField(regex=r"^\d{4}-(0[1-9]|1[0-2])$", required=False)
    status = serializers.ChoiceField(choices=[CrmOrder.STATUS_UNCONFIRMED], required=False)

    def validate(self, attrs):
        if attrs.get("date") is not None and attrs.get("month") is not None:
            raise serializers.ValidationError("Pass either date or month, not both.")
        if attrs.get("status") and (attrs.get("date") is not None or attrs.get("month") is not None):
            raise serializers.ValidationError("Pass status alone.")
        return attrs


class CrmOrderMapQuerySerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=["next_3_hours", "today"], required=False)
    date = serializers.DateField(required=False)

    def validate(self, attrs):
        has_range = attrs.get("range") is not None
        has_date = attrs.get("date") is not None
        if has_range and has_date:
            raise serializers.ValidationError("Pass either range or date, not both.")
        if not has_range and not has_date:
            raise serializers.ValidationError("Pass either range or date.")
        return attrs


class CrmMapOrderSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    time_start = serializers.TimeField(allow_null=True)
    time_end = serializers.TimeField(allow_null=True)
    when_ready = serializers.BooleanField()
    filling = serializers.CharField()
    weight = serializers.CharField()
    description = serializers.CharField()
    fulfillment_type = serializers.CharField()
    status = serializers.CharField()
    lat = serializers.FloatField()
    lng = serializers.FloatField()
    image = serializers.JSONField(allow_null=True)
    delivery_distance_meters = serializers.IntegerField(allow_null=True)
    delivery_duration_seconds = serializers.IntegerField(allow_null=True)
    courier_id = serializers.IntegerField(allow_null=True)


class CrmSalaryEmployeeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    money = serializers.DecimalField(max_digits=10, decimal_places=2)


class CrmSalaryPayoutSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    counterparty_name = serializers.CharField()


class CrmSalaryPeriodEmployeeSerializer(CrmSalaryEmployeeSerializer):
    position = serializers.CharField()
    full_name = serializers.CharField()
    payout = CrmSalaryPayoutSerializer(allow_null=True)


class CrmExpensesBreakdownSerializer(serializers.Serializer):
    salary = serializers.DecimalField(max_digits=10, decimal_places=2)
    rent = serializers.DecimalField(max_digits=10, decimal_places=2)
    food_cost = serializers.DecimalField(max_digits=10, decimal_places=2)
    commissions = serializers.DecimalField(max_digits=10, decimal_places=2)
    employees = CrmSalaryEmployeeSerializer(many=True)


class CrmExpensesDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    salary = serializers.DecimalField(max_digits=10, decimal_places=2)
    rent = serializers.DecimalField(max_digits=10, decimal_places=2)
    food_cost = serializers.DecimalField(max_digits=10, decimal_places=2)
    commissions = serializers.DecimalField(max_digits=10, decimal_places=2)
    employees = CrmSalaryEmployeeSerializer(many=True)


class CrmExpensesMonthSerializer(serializers.Serializer):
    month = serializers.CharField()
    salary = serializers.DecimalField(max_digits=10, decimal_places=2)
    rent = serializers.DecimalField(max_digits=10, decimal_places=2)
    food_cost = serializers.DecimalField(max_digits=10, decimal_places=2)
    commissions = serializers.DecimalField(max_digits=10, decimal_places=2)
    employees = CrmSalaryEmployeeSerializer(many=True)
    by_date = serializers.DictField(child=CrmExpensesBreakdownSerializer())


class CrmSalariesQuerySerializer(serializers.Serializer):
    month = serializers.RegexField(regex=r"^\d{4}-(0[1-9]|1[0-2])$", required=False)


class CrmSalaryDetailQuerySerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()

    def validate(self, attrs):
        if attrs["start"] > attrs["end"]:
            raise serializers.ValidationError("start must be on or before end.")
        return attrs


class CrmSalaryPayoutWriteSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    account_id = serializers.IntegerField()
    date = serializers.DateField()

    def validate_account_id(self, value: int) -> int:
        if not FinancialAccount.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Unknown account.")
        return value

    def validate(self, attrs):
        start = attrs["start"]
        end = attrs["end"]
        if start.year != end.year or start.month != end.month:
            raise serializers.ValidationError("Period must be one salary half.")
        last = monthrange(start.year, start.month)[1]
        first_half = start == date(start.year, start.month, 1) and end == date(
            start.year, start.month, 14
        )
        second_half = start == date(start.year, start.month, 15) and end == date(
            start.year, start.month, last
        )
        if not first_half and not second_half:
            raise serializers.ValidationError("Period must be one salary half.")
        return attrs


class CrmSalaryDetailRowSerializer(serializers.Serializer):
    date = serializers.DateField()
    arrival = serializers.DateTimeField(allow_null=True)
    departure = serializers.DateTimeField(allow_null=True)
    hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    money = serializers.DecimalField(max_digits=10, decimal_places=2)


class CrmSalaryDetailSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    position = serializers.CharField()
    hourly_rate = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly_rate = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly = serializers.BooleanField()
    rows = CrmSalaryDetailRowSerializer(many=True)
    total_hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_money = serializers.DecimalField(max_digits=10, decimal_places=2)


class AnalyticsMonthQuerySerializer(serializers.Serializer):
    month = serializers.RegexField(regex=r"^\d{4}-(0[1-9]|1[0-2])$", required=False)


class CrmSalaryPeriodSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    employees = CrmSalaryPeriodEmployeeSerializer(many=True)
    hourly_hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    hourly_money = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly_hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly_money = serializers.DecimalField(max_digits=10, decimal_places=2)


class CrmSalariesSerializer(serializers.Serializer):
    month = serializers.CharField()
    periods = CrmSalaryPeriodSerializer(many=True)
    hourly_hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    hourly_money = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly_hours = serializers.DecimalField(max_digits=10, decimal_places=2)
    monthly_money = serializers.DecimalField(max_digits=10, decimal_places=2)


class FinanceTransactionsQuerySerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    month = serializers.RegexField(regex=r"^\d{4}-(0[1-9]|1[0-2])$", required=False)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        has_date = attrs.get("date") is not None
        has_month = attrs.get("month") is not None
        has_start = attrs.get("start") is not None
        has_end = attrs.get("end") is not None
        if has_start != has_end:
            raise serializers.ValidationError("Pass both start and end.")
        modes = sum([has_date, has_month, has_start])
        if modes > 1:
            raise serializers.ValidationError("Pass either date, month, or start and end.")
        if has_start and attrs["start"] > attrs["end"]:
            raise serializers.ValidationError("start must be on or before end.")
        return attrs


class FinanceTransactionAccountSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    currency = serializers.CharField()


class FinanceTransactionAccountDetailSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    bank_name = serializers.CharField()
    iban = serializers.CharField()
    currency = serializers.CharField()


class FinanceAccountListSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    bank_name = serializers.CharField()
    iban = serializers.CharField()
    currency = serializers.CharField()
    expected_balance = serializers.DecimalField(max_digits=14, decimal_places=2)


class FinanceTransactionMatchedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    account = FinanceTransactionAccountSerializer()
    counterparty_name = serializers.CharField()
    description = serializers.CharField()


class FinanceTransactionCrmOrderSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    contact = serializers.CharField()
    weight = serializers.CharField()
    filling = serializers.CharField()
    cake_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    delivery_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    prepayment = serializers.DecimalField(max_digits=10, decimal_places=2)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = _request_user(self.context)
        if user is None or not can_see_order_contacts(user, instance.fulfillment_type):
            data["contact"] = ""
        return data


class FinanceOrderSearchSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    contact = serializers.CharField()
    cake_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    delivery_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    prepayment = serializers.DecimalField(max_digits=10, decimal_places=2)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = _request_user(self.context)
        if user is None or not can_see_order_contacts(user, instance.fulfillment_type):
            data["contact"] = ""
        return data


class FinanceTransactionWaybillSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    waybill_number = serializers.CharField()
    seller_name = serializers.CharField()
    seller_name_ru = serializers.CharField()
    full_amount = serializers.DecimalField(max_digits=14, decimal_places=4)
    create_date = serializers.DateTimeField()


class FinanceTransactionInvoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    series = serializers.CharField()
    number = serializers.CharField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=4)
    reg_dt = serializers.DateTimeField()


class FinanceTransactionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    kind = serializers.CharField()
    income_type = serializers.CharField()
    expense_type = serializers.CharField()
    account = FinanceTransactionAccountDetailSerializer()
    counterparty_name = serializers.CharField()
    counterparty_iban = serializers.CharField()
    description = serializers.CharField()
    external_id = serializers.CharField()
    transfer_id = serializers.UUIDField(allow_null=True)
    flowwow_order_number = serializers.SerializerMethodField()
    crm_orders = FinanceTransactionCrmOrderSerializer(many=True)
    waybills = FinanceTransactionWaybillSerializer(many=True)
    invoices = FinanceTransactionInvoiceSerializer(many=True)
    matched_account = FinanceTransactionAccountSerializer(
        source="matched_transaction.account",
        allow_null=True,
    )
    matched_transaction = FinanceTransactionMatchedSerializer(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()

    def get_flowwow_order_number(self, obj: FinancialTransaction) -> int | None:
        if obj.account.name != FLOWWOW_ACCOUNT_NAME:
            return None
        segment, separator, _rest = obj.external_id.partition("|")
        if separator == "" or not segment.isdigit():
            return None
        return int(segment)


class FinanceTransactionsResponseSerializer(serializers.Serializer):
    date = serializers.DateField(allow_null=True)
    month = serializers.CharField(allow_null=True)
    transactions = FinanceTransactionSerializer(many=True)


class FinanceOrderLinksQuerySerializer(serializers.Serializer):
    month = serializers.RegexField(regex=r"^\d{4}-(0[1-9]|1[0-2])$")


class FinanceOrderLinkTransactionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    account_name = serializers.CharField()
    account_currency = serializers.CharField()
    income_type = serializers.CharField()


class FinanceOrderLinkSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    time_start = serializers.TimeField(allow_null=True)
    time_end = serializers.TimeField(allow_null=True)
    when_ready = serializers.BooleanField()
    contact = serializers.CharField()
    cake_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    delivery_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    prepayment = serializers.DecimalField(max_digits=10, decimal_places=2)
    is_paid = serializers.BooleanField()
    payment_type = serializers.CharField()
    payment_date = serializers.DateField(allow_null=True)
    transactions = FinanceOrderLinkTransactionSerializer(many=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = _request_user(self.context)
        if user is None or not can_see_order_contacts(user, instance.fulfillment_type):
            data["contact"] = ""
        return data


class FinanceOrderLinksResponseSerializer(serializers.Serializer):
    month = serializers.CharField()
    orders = FinanceOrderLinkSerializer(many=True)


class FinanceOrderLinkCandidateSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    account_name = serializers.CharField()
    account_currency = serializers.CharField()
    counterparty_name = serializers.CharField()
    description = serializers.CharField()
    identifier_match = serializers.BooleanField()
    amount_target = serializers.CharField()
    amount_precision = serializers.CharField()
    day_distance = serializers.IntegerField()
    account_match = serializers.BooleanField()


class FinanceOrderLinkCandidatesResponseSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    candidates = FinanceOrderLinkCandidateSerializer(many=True)


class FinanceOrderLinkWriteSerializer(serializers.Serializer):
    transaction_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class FinanceTransactionSearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(allow_blank=True)


class FinanceTransactionSearchSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    account = FinanceTransactionAccountSerializer()
    counterparty_name = serializers.CharField()
    description = serializers.CharField()


class FinanceTransactionCounterpartSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)

    def validate_account_id(self, value: int) -> int:
        if not FinancialAccount.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Unknown account.")
        return value


class FinanceTransactionWriteSerializer(serializers.Serializer):
    date = serializers.DateField()
    account_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    kind = serializers.ChoiceField(choices=FinancialTransaction.KIND_CHOICES)
    income_type = serializers.ChoiceField(
        choices=FinancialTransaction.INCOME_TYPE_CHOICES,
        allow_blank=True,
    )
    expense_type = serializers.ChoiceField(
        choices=FinancialTransaction.EXPENSE_TYPE_CHOICES,
        allow_blank=True,
    )
    counterparty_name = serializers.CharField(allow_blank=True, max_length=255)
    counterparty_iban = serializers.CharField(allow_blank=True, max_length=34)
    description = serializers.CharField(allow_blank=True)
    crm_order_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)
    transfer_pair = serializers.ChoiceField(
        choices=[(PAIR_NONE, PAIR_NONE), (PAIR_LINK, PAIR_LINK), (PAIR_CREATE, PAIR_CREATE)]
    )
    matched_transaction_id = serializers.IntegerField(allow_null=True)
    counterpart = FinanceTransactionCounterpartSerializer(allow_null=True)

    def validate_account_id(self, value: int) -> int:
        if not FinancialAccount.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Unknown account.")
        return value

    def validate_crm_order_ids(self, value: list[int]) -> list[int]:
        ids: list[int] = []
        for order_id in value:
            if order_id not in ids:
                ids.append(order_id)
        found = set(CrmOrder.objects.filter(pk__in=ids, deleted=False).values_list("pk", flat=True))
        if any(order_id not in found for order_id in ids):
            raise serializers.ValidationError("Unknown order.")
        return ids

    def validate(self, attrs):
        kind = attrs["kind"]
        income_type = attrs["income_type"]
        expense_type = attrs["expense_type"]
        if kind == FinancialTransaction.KIND_INCOME:
            if expense_type != "":
                raise serializers.ValidationError(
                    {"expense_type": "Expense type is only allowed for expenses."}
                )
        elif kind == FinancialTransaction.KIND_EXPENSE:
            if income_type != "":
                raise serializers.ValidationError(
                    {"income_type": "Income type is only allowed for income."}
                )
        elif income_type != "" or expense_type != "":
            raise serializers.ValidationError(
                {"kind": "Income and expense types are only allowed for income and expense."}
            )
        pair = attrs["transfer_pair"]
        matched_id = attrs["matched_transaction_id"]
        counterpart = attrs["counterpart"]
        if kind != FinancialTransaction.KIND_TRANSFER:
            if pair != PAIR_NONE or matched_id is not None or counterpart is not None:
                raise serializers.ValidationError(
                    {"transfer_pair": "A pair is only allowed for transfers."}
                )
            return attrs
        if pair == PAIR_NONE:
            if matched_id is not None or counterpart is not None:
                raise serializers.ValidationError(
                    {"transfer_pair": "A transfer without a pair must not include a counterpart."}
                )
            return attrs
        if pair == PAIR_LINK:
            if counterpart is not None or matched_id is None:
                raise serializers.ValidationError(
                    {"matched_transaction_id": "Choose a transaction to link."}
                )
            if not FinancialTransaction.objects.filter(pk=matched_id).exists():
                raise serializers.ValidationError({"matched_transaction_id": "Unknown transaction."})
            if "transaction_id" in self.context and matched_id == self.context["transaction_id"]:
                raise serializers.ValidationError(
                    {"matched_transaction_id": "A transaction cannot be linked to itself."}
                )
            return attrs
        if matched_id is not None or counterpart is None:
            raise serializers.ValidationError({"counterpart": "Create the other side of the transfer."})
        if counterpart["account_id"] == attrs["account_id"]:
            raise serializers.ValidationError(
                {"counterpart": "The other side must use a different account."}
            )
        return attrs


class ExchangeRatesSerializer(serializers.Serializer):
    date = serializers.DateField()
    rates = serializers.DictField(child=serializers.CharField())


class SocialSourceSerializer(serializers.ModelSerializer):
    network_slug = serializers.CharField(source="network.slug", read_only=True)
    network_name = serializers.CharField(source="network.name", read_only=True)

    class Meta:
        model = SocialSource
        fields = [
            "id",
            "username",
            "enabled",
            "title",
            "telegram_id",
            "last_message_id",
            "network_slug",
            "network_name",
        ]
        read_only_fields = ["title", "telegram_id", "last_message_id", "network_slug", "network_name"]

    def create(self, validated_data):
        validated_data["network"] = SocialNetwork.objects.get(slug="telegram")
        return super().create(validated_data)


class SocialKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialKeyword
        fields = ["id", "word", "vertical"]


class LeadVerticalSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeadVertical
        fields = [
            "id",
            "slug",
            "name",
            "enabled",
            "telegram_chat_id",
            "prompt_classify",
            "prompt_geo",
            "prompt_context",
            "prompt_profile",
        ]


class SocialSearchQuerySerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialSearchQuery
        fields = ["id", "query", "kind", "recent", "post_limit", "enabled", "position"]

    def validate_kind(self, value: str) -> str:
        if value not in ("heavy", "light"):
            raise serializers.ValidationError("Unknown kind.")
        return value


class SocialSearchQueryPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialSearchQuery
        fields = ["query", "kind", "recent", "post_limit"]


class SocialLeadSerializer(serializers.ModelSerializer):
    vertical_slug = serializers.CharField(source="vertical.slug", read_only=True)
    vertical_name = serializers.CharField(source="vertical.name", read_only=True)

    class Meta:
        model = SocialLead
        fields = [
            "id",
            "vertical_slug",
            "vertical_name",
            "keyword_match",
            "potential_lead",
            "lead",
            "lead_notified",
            "processing_history",
        ]


class SocialMessageSerializer(serializers.ModelSerializer):
    channel_username = serializers.CharField(source="channel.username", read_only=True)
    channel_title = serializers.CharField(source="channel.title", read_only=True)
    network_slug = serializers.CharField(source="channel.network.slug", read_only=True)
    network_name = serializers.CharField(source="channel.network.name", read_only=True)
    leads = SocialLeadSerializer(many=True, read_only=True)

    class Meta:
        model = SocialMessage
        fields = [
            "id",
            "sent_at",
            "text",
            "sender_id",
            "sender_username",
            "leads",
            "context",
            "location",
            "topic",
            "channel_username",
            "channel_title",
            "network_slug",
            "network_name",
            "url",
            "processing_history",
        ]


class SocialPotentialLeadSerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialMessage
        fields = ["id", "url", "text", "sent_at", "sender_username"]


class SocialMessageContextItemSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=255, allow_blank=True)
    text = serializers.CharField(allow_blank=True)
    sent_at = serializers.DateTimeField()
    url = serializers.CharField(max_length=2048)


class SocialProfilePostSerializer(serializers.Serializer):
    text = serializers.CharField(allow_blank=True)
    sent_at = serializers.DateTimeField()
    url = serializers.CharField(max_length=2048)


class SocialProfileSerializer(serializers.Serializer):
    title = serializers.CharField(allow_blank=True)
    description = serializers.CharField(allow_blank=True)
    posts = SocialProfilePostSerializer(many=True)


class SocialMessageContextSerializer(serializers.Serializer):
    context = SocialMessageContextItemSerializer(many=True)
    profile = SocialProfileSerializer()


class SocialNetworkSerializer(serializers.ModelSerializer):
    class Meta:
        model = SocialNetwork
        fields = ["id", "slug", "name"]


class SocialMessageIngestItemSerializer(serializers.Serializer):
    source_key = serializers.CharField(max_length=255)
    source_title = serializers.CharField(max_length=255, allow_blank=True)
    external_id = serializers.CharField(max_length=255)
    url = serializers.CharField(max_length=2048)
    text = serializers.CharField(allow_blank=True)
    sent_at = serializers.DateTimeField()
    sender_id = serializers.CharField(max_length=255, allow_blank=True)
    sender_username = serializers.CharField(max_length=255, allow_blank=True)
    location = serializers.CharField(max_length=255, allow_blank=True)
    topic = serializers.CharField(max_length=255, allow_blank=True)


class SocialMessageIngestSerializer(serializers.Serializer):
    network = serializers.SlugField(max_length=64)
    messages = SocialMessageIngestItemSerializer(many=True)

    def validate_network(self, value: str) -> str:
        if not SocialNetwork.objects.filter(slug=value).exists():
            raise serializers.ValidationError("Unknown network.")
        return value


CLIENT_ORDERING = {
    "name": "name",
    "-name": "-name",
    "nickname": "nickname",
    "-nickname": "-nickname",
    "orders": "orders_count",
    "-orders": "-orders_count",
    "last": "last_date",
    "-last": "-last_date",
    "first": "first_date",
    "-first": "-first_date",
}


class CrmClientQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(required=False, min_value=1)
    name = serializers.CharField(required=False, allow_blank=True)
    nickname = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    orders_min = serializers.IntegerField(required=False, min_value=0)
    orders_max = serializers.IntegerField(required=False, min_value=0)
    last_from = serializers.DateField(required=False)
    last_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(choices=list(CLIENT_ORDERING), required=False)


class CrmClientSerializer(serializers.ModelSerializer):
    orders_count = serializers.IntegerField()
    first_date = serializers.DateField(allow_null=True)
    last_date = serializers.DateField(allow_null=True)
    revenue = serializers.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        model = Client
        fields = [
            "id",
            "name",
            "nickname",
            "names",
            "nicknames",
            "phones",
            "notes",
            "orders_count",
            "first_date",
            "last_date",
            "revenue",
            "created_at",
            "updated_at",
        ]


class CrmClientWriteSerializer(serializers.ModelSerializer):
    phones = serializers.ListField(child=serializers.CharField(allow_blank=False), required=False)

    class Meta:
        model = Client
        fields = ["name", "nickname", "phones", "notes"]


def _order_client_name(order: CrmOrder) -> str | None:
    if order.client_id is None:
        return None
    if order.client.name:
        return order.client.name
    if order.client.nickname:
        return order.client.nickname
    return ""


class CrmClientPageQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(required=False, min_value=1)


class CrmClientReviewListSerializer(serializers.ModelSerializer):
    order_id = serializers.IntegerField(source="order.id")
    order_date = serializers.DateField(source="order.date")
    client_id = serializers.IntegerField(source="order.client_id", allow_null=True)
    client_name = serializers.SerializerMethodField()
    contact = serializers.CharField(source="order.contact")
    nickname = serializers.CharField(source="order.nickname")
    delivered_at = serializers.SerializerMethodField()
    sms_sent_at = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderReview
        fields = [
            "id",
            "rating",
            "text",
            "created_at",
            "updated_at",
            "order_id",
            "order_date",
            "client_id",
            "client_name",
            "contact",
            "nickname",
            "delivered_at",
            "sms_sent_at",
        ]

    def get_client_name(self, instance: CrmOrderReview) -> str | None:
        return _order_client_name(instance.order)

    def get_delivered_at(self, instance: CrmOrderReview) -> datetime | None:
        return order_delivered_at(instance.order)

    def get_sms_sent_at(self, instance: CrmOrderReview) -> datetime | None:
        for sms in instance.order.sms_messages.all():
            if sms.review_requested:
                return sms.created_at
        return None


class CrmClientReviewSmsListSerializer(serializers.ModelSerializer):
    order_id = serializers.IntegerField(source="order.id")
    order_date = serializers.DateField(source="order.date")
    client_id = serializers.IntegerField(source="order.client_id", allow_null=True)
    client_name = serializers.SerializerMethodField()
    contact = serializers.CharField(source="order.contact")
    nickname = serializers.CharField(source="order.nickname")
    delivered_at = serializers.SerializerMethodField()
    review_left = serializers.SerializerMethodField()
    review = serializers.SerializerMethodField()

    class Meta:
        model = CrmOrderSms
        fields = [
            "id",
            "created_at",
            "destination",
            "content",
            "order_id",
            "order_date",
            "client_id",
            "client_name",
            "contact",
            "nickname",
            "delivered_at",
            "review_left",
            "review",
        ]

    def get_client_name(self, instance: CrmOrderSms) -> str | None:
        return _order_client_name(instance.order)

    def get_delivered_at(self, instance: CrmOrderSms) -> datetime | None:
        return order_delivered_at(instance.order)

    def get_review_left(self, instance: CrmOrderSms) -> bool:
        return instance.order_id in self.context["reviews"]

    def get_review(self, instance: CrmOrderSms) -> dict[str, int | str | datetime] | None:
        review = self.context["reviews"].get(instance.order_id)
        if review is None:
            return None
        return {"rating": review.rating, "text": review.text, "created_at": review.created_at}
