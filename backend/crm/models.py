import secrets
import string
from datetime import time
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Case, IntegerField, Value, When
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from crm.clients import attach_order_to_client
from crm.phone import phones_from_fields
from menu.models import ComponentRef, Ingredient, SemiProduct, TechCard


def generate_crm_client_token() -> str:
    return secrets.token_hex(32)


def generate_crm_review_token() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(8))


class CrmSettings(models.Model):
    monthly_rent = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("Monthly rent"),
    )

    class Meta:
        verbose_name = _("CRM settings")
        verbose_name_plural = _("CRM settings")

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return

    @classmethod
    def load(cls):
        obj, _created = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return "CRM settings"


LEGACY_CRM_ORDER_ID_START = 1_000_000


class Client(models.Model):
    name = models.CharField(max_length=200, blank=True, default="", verbose_name=_("Name"))
    nickname = models.CharField(max_length=100, blank=True, default="", verbose_name=_("Nickname"))
    names = models.JSONField(default=list, verbose_name=_("Names"))
    nicknames = models.JSONField(default=list, verbose_name=_("Nicknames"))
    phones = models.JSONField(default=list, verbose_name=_("Phones"))
    notes = models.TextField(blank=True, default="", verbose_name=_("Notes"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("Client")
        verbose_name_plural = _("Clients")
        ordering = ["id"]

    def __str__(self) -> str:
        if self.name:
            return self.name
        if self.nickname:
            return self.nickname
        return f"Client {self.pk}"


class CrmOrder(models.Model):
    FULFILLMENT_DELIVERY = "delivery"
    FULFILLMENT_PICKUP = "pickup"
    FULFILLMENT_CHOICES = [
        (FULFILLMENT_DELIVERY, _("Delivery")),
        (FULFILLMENT_PICKUP, _("Pickup")),
    ]

    PAYMENT_UNKNOWN = "unknown"
    PAYMENT_CASH = "cash"
    PAYMENT_TERMINAL = "terminal"
    PAYMENT_TBC = "tbc"
    PAYMENT_BOG = "bog"
    PAYMENT_TBANK = "tbank"
    PAYMENT_FLOWWOW = "flowwow"
    PAYMENT_WOLT = "wolt"
    PAYMENT_CRYPTO = "crypto"
    PAYMENT_PAYPAL = "paypal"
    PAYMENT_ONLINE = "online"
    PAYMENT_TYPE_CHOICES = [
        (PAYMENT_UNKNOWN, _("Unknown")),
        (PAYMENT_CASH, _("Cash")),
        (PAYMENT_TERMINAL, _("Terminal")),
        (PAYMENT_TBC, _("TBC Transfer")),
        (PAYMENT_BOG, _("BOG Transfer")),
        (PAYMENT_TBANK, _("T-Bank Transfer")),
        (PAYMENT_FLOWWOW, _("Flowwow")),
        (PAYMENT_WOLT, _("Wolt")),
        (PAYMENT_CRYPTO, _("Cryptocurrency")),
        (PAYMENT_PAYPAL, _("PayPal")),
        (PAYMENT_ONLINE, _("Online on website")),
    ]

    date = models.DateField(verbose_name=_("Date"))
    time_start = models.TimeField(null=True, blank=True, verbose_name=_("Time start"))
    time_end = models.TimeField(null=True, blank=True, verbose_name=_("Time end"))
    when_ready = models.BooleanField(default=False, verbose_name=_("When ready"))
    contact = models.TextField(verbose_name=_("Contact"))
    is_gift = models.BooleanField(default=False, verbose_name=_("Gift"))
    is_problem = models.BooleanField(default=False, verbose_name=_("Problem order"))
    nickname = models.CharField(max_length=100, blank=True, verbose_name=_("Nickname"))
    phones = models.JSONField(default=list, verbose_name=_("Phones"))
    client = models.ForeignKey(
        Client,
        related_name="orders",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Client"),
    )
    delivery_address = models.TextField(blank=True, verbose_name=_("Delivery address"))
    delivery_distance_meters = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Delivery distance meters"),
    )
    delivery_duration_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Delivery duration seconds"),
    )
    delivery_route_computed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Delivery route computed at"),
    )
    fulfillment_type = models.CharField(
        max_length=10,
        choices=FULFILLMENT_CHOICES,
        default=FULFILLMENT_DELIVERY,
        verbose_name=_("Fulfillment type"),
    )
    STATUS_UNCONFIRMED = "unconfirmed"
    STATUS_NEW = "new"
    STATUS_IN_WORK = "in_work"
    STATUS_READY = "ready"
    STATUS_CLIENT_APPROVED = "client_approved"
    STATUS_IN_DELIVERY = "in_delivery"
    STATUS_DELIVERED = "delivered"
    STATUS_EATEN_BY_OPOSSUMS = "eaten_by_opossums"
    STATUS_CHOICES = [
        (STATUS_UNCONFIRMED, _("Unconfirmed")),
        (STATUS_NEW, _("New")),
        (STATUS_IN_WORK, _("In work")),
        (STATUS_READY, _("Ready")),
        (STATUS_CLIENT_APPROVED, _("Client approved")),
        (STATUS_IN_DELIVERY, _("In delivery")),
        (STATUS_DELIVERED, _("Delivered")),
        (STATUS_EATEN_BY_OPOSSUMS, _("Eaten by opossums")),
    ]
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_NEW,
        verbose_name=_("Status"),
    )
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="crm_orders_taken",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Taken by"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="crm_orders_created",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Created by"),
    )
    delivered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="crm_orders_delivered",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Delivered by"),
    )
    weight = models.CharField(max_length=50, blank=True, verbose_name=_("Weight"))
    filling = models.CharField(max_length=255, blank=True, verbose_name=_("Filling"))
    description = models.TextField(blank=True, verbose_name=_("Description"))
    internal_description = models.TextField(blank=True, verbose_name=_("Internal description"))
    cake_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_("Cake price"))
    delivery_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_("Delivery price"),
    )
    prepayment = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_("Prepayment"))
    is_paid = models.BooleanField(default=False, verbose_name=_("Is paid"))
    payment_type = models.CharField(
        max_length=20,
        choices=PAYMENT_TYPE_CHOICES,
        default=PAYMENT_UNKNOWN,
        verbose_name=_("Payment type"),
    )
    payment_date = models.DateField(null=True, blank=True, verbose_name=_("Payment date"))
    paypal_link_id = models.CharField(max_length=50, blank=True, default="", verbose_name=_("PayPal link id"))
    paypal_payment_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        verbose_name=_("PayPal payment URL"),
    )
    paypal_amount_usd = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("PayPal amount USD"),
    )
    website_order = models.OneToOneField(
        "orders.Order",
        related_name="crm_order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Website order"),
    )
    flowwow_order_id = models.IntegerField(unique=True, null=True, blank=True, verbose_name=_("Flowwow order id"))
    wolt_order_id = models.IntegerField(unique=True, null=True, blank=True, verbose_name=_("Wolt order id"))
    flowwow_synced_description = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Flowwow synced description"),
    )
    flowwow_synced_internal_description = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Flowwow synced internal description"),
    )
    deleted = models.BooleanField(default=False, verbose_name=_("Deleted"))
    client_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        editable=False,
        default=generate_crm_client_token,
        verbose_name=_("Client token"),
    )
    review_token = models.CharField(
        max_length=8,
        unique=True,
        db_index=True,
        editable=False,
        default=generate_crm_review_token,
        verbose_name=_("Review token"),
    )
    telegram_message_id = models.BigIntegerField(null=True, blank=True, verbose_name=_("Telegram message id"))
    telegram_media_ids = models.JSONField(default=list, verbose_name=_("Telegram media ids"))
    telegram_payload_hash = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name=_("Telegram payload hash"),
    )
    telegram_posted_date = models.DateField(null=True, blank=True, verbose_name=_("Telegram posted date"))
    telegram_posted_time_start = models.TimeField(
        null=True,
        blank=True,
        verbose_name=_("Telegram posted time start"),
    )
    telegram_posted_time_end = models.TimeField(
        null=True,
        blank=True,
        verbose_name=_("Telegram posted time end"),
    )
    telegram_posted_when_ready = models.BooleanField(default=False, verbose_name=_("Telegram posted when ready"))
    telegram_posted_delivery_address = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Telegram posted delivery address"),
    )
    telegram_posted_items = models.JSONField(default=list, verbose_name=_("Telegram posted items"))
    late_prep_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Late prep message id"),
    )
    late_prep_closed = models.BooleanField(default=False, verbose_name=_("Late prep closed"))
    ready_photos_posted = models.BooleanField(default=False, verbose_name=_("Ready photos posted"))
    ready_photos_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Ready photos message id"),
    )
    ready_photos_approved = models.BooleanField(default=False, verbose_name=_("Ready photos approved"))
    ready_photos_caption_key = models.CharField(
        max_length=16,
        blank=True,
        default="",
        verbose_name=_("Ready photos caption key"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("CRM order")
        verbose_name_plural = _("CRM orders")
        ordering = [
            "date",
            Case(
                When(time_start=time(0, 0), then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            ),
            "time_start",
        ]

    @property
    def total_price(self) -> Decimal:
        return self.cake_price + self.delivery_price

    def __str__(self) -> str:
        if self.when_ready:
            time_display = "when ready"
        elif self.time_start is None:
            time_display = "unknown"
        elif self.time_end:
            time_display = (
                f"{self.time_start.strftime('%H:%M')}-{self.time_end.strftime('%H:%M')}"
            )
        else:
            time_display = self.time_start.strftime("%H:%M")
        return f"{self.date} {time_display} - {self.contact[:30]}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.pk is None:
            max_id = CrmOrder.objects.filter(pk__lt=LEGACY_CRM_ORDER_ID_START).aggregate(
                max_id=models.Max("id")
            )["max_id"]
            self.pk = (max_id or 0) + 1
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "contact" in update_fields or "nickname" in update_fields:
            self.phones = phones_from_fields(self.contact, self.nickname)
            if update_fields is not None and "phones" not in update_fields:
                update_fields = [*update_fields, "phones"]
                kwargs["update_fields"] = update_fields
        address_changed = False
        if self.pk is not None and (update_fields is None or "delivery_address" in update_fields):
            previous_address = (
                CrmOrder.objects.filter(pk=self.pk)
                .values_list("delivery_address", flat=True)
                .first()
            )
            if previous_address != self.delivery_address:
                address_changed = True
                self.delivery_distance_meters = None
                self.delivery_duration_seconds = None
                self.delivery_route_computed_at = None
                if update_fields is not None:
                    for name in (
                        "delivery_distance_meters",
                        "delivery_duration_seconds",
                        "delivery_route_computed_at",
                    ):
                        if name not in update_fields:
                            update_fields = [*update_fields, name]
                    kwargs["update_fields"] = update_fields
        super().save(*args, **kwargs)
        if address_changed:
            DeliveryRouteResolveFailure.objects.filter(order_id=self.pk).delete()
        should_attach = self.wolt_order_id is None and (
            update_fields is None
            or "contact" in update_fields
            or "nickname" in update_fields
            or "phones" in update_fields
            or self.client_id is None
        )
        if should_attach:
            attach_order_to_client(self)


class CrmOrderReview(models.Model):
    order = models.OneToOneField(CrmOrder, related_name="review", on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name=_("Rating"),
    )
    text = models.TextField(blank=True, max_length=500, verbose_name=_("Text"))
    telegram_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Telegram message id"),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Order review")
        verbose_name_plural = _("Order reviews")

    def __str__(self) -> str:
        return f"#{self.order_id} {self.rating}"


class CrmOrderEvent(models.Model):
    ACTION_CREATED = "created"
    ACTION_UPDATED = "updated"
    ACTION_DELETED = "deleted"
    ACTION_CHOICES = [
        (ACTION_CREATED, _("Created")),
        (ACTION_UPDATED, _("Updated")),
        (ACTION_DELETED, _("Deleted")),
    ]

    SOURCE_CRM = "crm"
    SOURCE_ADMIN = "admin"
    SOURCE_WEBSITE = "website"
    SOURCE_FLOWWOW = "flowwow"
    SOURCE_COURIER = "courier"
    SOURCE_CHOICES = [
        (SOURCE_CRM, _("CRM")),
        (SOURCE_ADMIN, _("Admin")),
        (SOURCE_WEBSITE, _("Website")),
        (SOURCE_FLOWWOW, _("Flowwow")),
        (SOURCE_COURIER, _("Courier")),
    ]

    order = models.ForeignKey(CrmOrder, related_name="events", on_delete=models.CASCADE)
    created_at = models.DateTimeField(default=timezone.now)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="crm_order_events",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    changes = models.JSONField()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["order", "created_at"], name="crm_order_event_order_at"),
        ]

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.source} order #{self.order_id}"


class CrmOrderSms(models.Model):
    order = models.ForeignKey(CrmOrder, related_name="sms_messages", on_delete=models.CASCADE)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="crm_order_sms_messages",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    destination = models.CharField(max_length=32)
    content = models.TextField()
    response = models.TextField()
    review_requested = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["order", "created_at"], name="crm_order_sms_order_at"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["order"],
                condition=models.Q(review_requested=True),
                name="uniq_crm_order_sms_review_requested",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} SMS order #{self.order_id}"


class ResolvedYandexAddress(models.Model):
    address = models.TextField(unique=True)
    yandex_url = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.address[:50]


class YandexAddressResolveFailure(models.Model):
    address = models.TextField(unique=True)
    failure_count = models.PositiveSmallIntegerField()


class ResolvedGoogleAddress(models.Model):
    address = models.TextField(unique=True)
    google_url = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.address[:50]


class GoogleAddressResolveFailure(models.Model):
    address = models.TextField(unique=True)
    failure_count = models.PositiveSmallIntegerField()


class DeliveryRouteResolveFailure(models.Model):
    order = models.OneToOneField(CrmOrder, on_delete=models.CASCADE)
    failure_count = models.PositiveSmallIntegerField()


class ResolvedTelegramPhone(models.Model):
    number = models.CharField(max_length=15, unique=True, verbose_name=_("Number"))
    resolved = models.BooleanField(verbose_name=_("Resolved"))
    user_id = models.BigIntegerField(null=True, blank=True, verbose_name=_("User ID"))
    username = models.CharField(max_length=32, blank=True, default="", verbose_name=_("Username"))
    checked_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Checked at"))

    class Meta:
        verbose_name = _("Resolved Telegram phone")
        verbose_name_plural = _("Resolved Telegram phones")

    def __str__(self) -> str:
        return self.number


class CrmOrderImage(models.Model):
    order = models.ForeignKey(CrmOrder, related_name="images", on_delete=models.CASCADE, verbose_name=_("Order"))
    image = models.ImageField(upload_to="crm_orders/", verbose_name=_("Image"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    source_url = models.TextField(null=True, blank=True, verbose_name=_("Source URL"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("CRM order image")
        verbose_name_plural = _("CRM order images")
        constraints = [
            models.UniqueConstraint(
                fields=["order", "source_url"],
                name="uniq_crmorderimage_order_source_url",
            ),
        ]

    def __str__(self) -> str:
        return f"Image #{self.pk} for CrmOrder #{self.order_id}"


class CrmOrderReadyImage(models.Model):
    order = models.ForeignKey(
        CrmOrder,
        related_name="ready_images",
        on_delete=models.CASCADE,
        verbose_name=_("Order"),
    )
    image = models.ImageField(upload_to="crm_order_ready/", verbose_name=_("Image"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("CRM order ready image")
        verbose_name_plural = _("CRM order ready images")

    def __str__(self) -> str:
        return f"Ready image #{self.pk} for CrmOrder #{self.order_id}"


class CrmOrderItem(models.Model):
    order = models.ForeignKey(CrmOrder, related_name="items", on_delete=models.CASCADE, verbose_name=_("Order"))
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="crm_order_items",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )
    quantity = models.PositiveIntegerField(default=1, verbose_name=_("Quantity"))
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        verbose_name=_("Weight, kg"),
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("Price"),
    )
    comment = models.TextField(blank=True, verbose_name=_("Comment"))
    needs_review = models.BooleanField(default=False, verbose_name=_("Needs review"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("CRM order item")
        verbose_name_plural = _("CRM order items")

    def __str__(self) -> str:
        if self.tech_card_id is not None:
            return self.tech_card.name
        return ""


class CrmOrderItemModifier(models.Model):
    item = models.ForeignKey(
        CrmOrderItem,
        related_name="modifiers",
        on_delete=models.CASCADE,
        verbose_name=_("Order item"),
    )
    modifier = models.ForeignKey(
        "menu.Modifier",
        related_name="crm_order_items",
        on_delete=models.PROTECT,
        verbose_name=_("Modifier"),
    )
    quantity = models.PositiveIntegerField(default=1, verbose_name=_("Quantity"))

    class Meta:
        ordering = ["id"]
        verbose_name = _("CRM order item modifier")
        verbose_name_plural = _("CRM order item modifiers")


class CrmOrderItemLine(ComponentRef):
    item = models.ForeignKey(
        CrmOrderItem,
        related_name="lines",
        on_delete=models.CASCADE,
        verbose_name=_("Order item"),
    )
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="crm_order_item_lines",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=3, verbose_name=_("Quantity"))

    class Meta(ComponentRef.Meta):
        ordering = ["id"]
        verbose_name = _("CRM order item line")
        verbose_name_plural = _("CRM order item lines")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        ingredient__isnull=False,
                        semi_product__isnull=True,
                        tech_card__isnull=True,
                    )
                    | models.Q(
                        ingredient__isnull=True,
                        semi_product__isnull=False,
                        tech_card__isnull=True,
                    )
                    | models.Q(
                        ingredient__isnull=True,
                        semi_product__isnull=True,
                        tech_card__isnull=False,
                    )
                ),
                name="%(app_label)s_%(class)s_one_component",
            ),
        ]

    @property
    def component(self) -> Ingredient | SemiProduct | TechCard:
        if self.ingredient_id is not None:
            return self.ingredient
        if self.semi_product_id is not None:
            return self.semi_product
        return self.tech_card


class FlowwowWebhookEvent(models.Model):
    uuid = models.CharField(max_length=36, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FlowwowProduct(models.Model):
    product_id = models.BigIntegerField(unique=True, verbose_name=_("Product id"))
    offer_id = models.CharField(max_length=255, blank=True, verbose_name=_("Offer id"))
    name = models.CharField(max_length=500, verbose_name=_("Name"))
    type = models.PositiveIntegerField(verbose_name=_("Type"))
    category_id = models.IntegerField(verbose_name=_("Category id"))
    sub_category_id = models.IntegerField(verbose_name=_("Subcategory id"))
    volume_grams = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Volume, grams"),
    )
    fillings = models.JSONField(default=list, verbose_name=_("Fillings"))
    is_active = models.BooleanField(verbose_name=_("Is active"))
    is_archived = models.BooleanField(verbose_name=_("Is archived"))
    synced_at = models.DateTimeField(verbose_name=_("Synced at"))
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="flowwow_products",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )
    modifiers = models.ManyToManyField(
        "menu.Modifier",
        blank=True,
        related_name="flowwow_products",
        verbose_name=_("Modifiers"),
    )

    class Meta:
        ordering = ["name", "product_id"]
        verbose_name = _("Flowwow product")
        verbose_name_plural = _("Flowwow products")

    def __str__(self) -> str:
        return self.name


class FlowwowSubcategory(models.Model):
    sub_category_id = models.IntegerField(unique=True, verbose_name=_("Subcategory id"))
    category_id = models.IntegerField(verbose_name=_("Category id"))
    category_name = models.CharField(max_length=255, verbose_name=_("Category"))
    name = models.CharField(max_length=255, verbose_name=_("Name"))

    class Meta:
        ordering = ["category_name", "name", "sub_category_id"]
        verbose_name = _("Flowwow subcategory")
        verbose_name_plural = _("Flowwow subcategories")

    def __str__(self) -> str:
        return f"{self.category_name} / {self.name}"


class FlowwowSubcategoryTechCard(models.Model):
    sub_category_id = models.IntegerField(verbose_name=_("Subcategory id"))
    volume_grams = models.PositiveIntegerField(verbose_name=_("Volume, grams"))
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="flowwow_subcategory_rules",
        on_delete=models.PROTECT,
        verbose_name=_("Tech card"),
    )

    class Meta:
        ordering = ["sub_category_id", "volume_grams"]
        verbose_name = _("Flowwow subcategory tech card")
        verbose_name_plural = _("Flowwow subcategory tech cards")
        constraints = [
            models.UniqueConstraint(
                fields=["sub_category_id", "volume_grams"],
                name="uniq_crm_flowwow_subcategory_volume",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sub_category_id} / {self.volume_grams} g"


class FlowwowFilling(models.Model):
    title = models.CharField(max_length=255, unique=True, verbose_name=_("Title"))
    modifiers = models.ManyToManyField(
        "menu.Modifier",
        blank=True,
        related_name="flowwow_fillings",
        verbose_name=_("Modifiers"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))

    class Meta:
        ordering = ["title"]
        verbose_name = _("Flowwow filling")
        verbose_name_plural = _("Flowwow fillings")

    def __str__(self) -> str:
        return self.title


class WoltProduct(models.Model):
    name = models.CharField(max_length=500, unique=True, verbose_name=_("Name"))
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="wolt_products",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        verbose_name=_("Weight, kg"),
    )
    modifiers = models.ManyToManyField(
        "menu.Modifier",
        blank=True,
        related_name="wolt_products",
        verbose_name=_("Modifiers"),
    )

    class Meta:
        ordering = ["name"]
        verbose_name = _("Wolt product")
        verbose_name_plural = _("Wolt products")

    def __str__(self) -> str:
        return self.name


class FinancialAccount(models.Model):
    KIND_BANK = "bank"
    KIND_CASH = "cash"
    KIND_CRYPTO = "crypto"
    KIND_VIRTUAL = "virtual"
    KIND_CHOICES = [
        (KIND_BANK, _("Bank")),
        (KIND_CASH, _("Cash")),
        (KIND_CRYPTO, _("Crypto")),
        (KIND_VIRTUAL, _("Virtual")),
    ]

    name = models.CharField(max_length=100, verbose_name=_("Name"))
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, verbose_name=_("Kind"))
    bank_name = models.CharField(max_length=100, blank=True, verbose_name=_("Bank name"))
    iban = models.CharField(max_length=34, blank=True, verbose_name=_("IBAN"))
    currency = models.CharField(max_length=3, default="GEL", verbose_name=_("Currency"))
    cards = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Cards"))
    sms_names = models.CharField(max_length=255, blank=True, default="", verbose_name=_("SMS names"))
    card_type = models.CharField(max_length=64, blank=True, default="", verbose_name=_("Card type"))
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0"),
        verbose_name=_("Balance at creation"),
    )

    class Meta:
        verbose_name = _("Financial account")
        verbose_name_plural = _("Financial accounts")

    def clean(self):
        super().clean()
        self.card_type = self.card_type.strip()
        raw = self.cards.strip()
        if raw == "":
            self.cards = ""
        else:
            parts = [part.strip() for part in raw.split(",")]
            if any(len(part) != 4 or not part.isdigit() for part in parts):
                raise ValidationError(
                    {"cards": _("Enter the last 4 digits of each card, separated by commas.")}
                )
            self.cards = ",".join(parts)
        raw_sms_names = self.sms_names.strip()
        if raw_sms_names == "":
            self.sms_names = ""
            return
        sms_parts = [part.strip() for part in raw_sms_names.split(",")]
        if any(part == "" for part in sms_parts):
            raise ValidationError(
                {"sms_names": _("Enter SMS names separated by commas.")}
            )
        self.sms_names = ",".join(sms_parts)

    def __str__(self) -> str:
        return self.name


class CardSmsMessage(models.Model):
    STATUS_UNPARSED = "unparsed"
    STATUS_UNMATCHED = "unmatched"
    STATUS_AMBIGUOUS = "ambiguous"
    STATUS_INSERTED = "inserted"
    STATUS_CHOICES = [
        (STATUS_UNPARSED, _("Unparsed")),
        (STATUS_UNMATCHED, _("Unmatched")),
        (STATUS_AMBIGUOUS, _("Ambiguous")),
        (STATUS_INSERTED, _("Inserted")),
    ]
    KIND_EXPENSE = "expense"
    KIND_INCOME = "income"
    KIND_CHOICES = [
        (KIND_EXPENSE, _("Expense")),
        (KIND_INCOME, _("Income")),
    ]

    message_id = models.CharField(max_length=512, unique=True, verbose_name=_("Message id"))
    received_at = models.DateTimeField(verbose_name=_("Received at"))
    raw_body = models.TextField(verbose_name=_("Body"))
    card_last4 = models.CharField(max_length=4, blank=True, default="", verbose_name=_("Card"))
    currency = models.CharField(max_length=3, blank=True, default="", verbose_name=_("Currency"))
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("Amount"),
    )
    kind = models.CharField(
        max_length=20,
        choices=KIND_CHOICES,
        default=KIND_EXPENSE,
        verbose_name=_("Kind"),
    )
    merchant = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Merchant"))
    sms_date = models.DateField(null=True, blank=True, verbose_name=_("SMS date"))
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, verbose_name=_("Status"))
    finance_db = models.CharField(max_length=16, blank=True, default="", verbose_name=_("Finance database"))
    transaction_id = models.PositiveIntegerField(null=True, blank=True, verbose_name=_("Transaction id"))

    class Meta:
        verbose_name = _("Card SMS")
        verbose_name_plural = _("Card SMS")
        ordering = ["-received_at", "-id"]

    def __str__(self) -> str:
        return self.message_id


class ExchangeRateSnapshot(models.Model):
    fetched_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Fetched at"))
    rates_date = models.DateField(verbose_name=_("Rates date"))
    rates = models.JSONField(verbose_name=_("Rates"))

    class Meta:
        verbose_name = _("Exchange rate snapshot")
        verbose_name_plural = _("Exchange rate snapshots")

    def __str__(self) -> str:
        return str(self.rates_date)


class FinancialTransaction(models.Model):
    KIND_INCOME = "income"
    KIND_EXPENSE = "expense"
    KIND_TRANSFER = "transfer"
    KIND_WITHDRAWAL = "withdrawal"
    KIND_INVESTMENT = "investment"
    KIND_CORRECTION = "correction"
    KIND_OTHER = "other"
    KIND_CHOICES = [
        (KIND_INCOME, _("Income")),
        (KIND_EXPENSE, _("Expense")),
        (KIND_TRANSFER, _("Transfer")),
        (KIND_WITHDRAWAL, _("Withdrawal")),
        (KIND_INVESTMENT, _("Investment")),
        (KIND_CORRECTION, _("Correction")),
        (KIND_OTHER, _("Other")),
    ]

    EXPENSE_SALARY = "salary"
    EXPENSE_RENT = "rent"
    EXPENSE_PRODUCTS = "products"
    EXPENSE_CONSUMABLES = "consumables"
    EXPENSE_EQUIPMENT = "equipment"
    EXPENSE_FEES = "fees"
    EXPENSE_TAXI = "taxi"
    EXPENSE_GASOLINE = "gasoline"
    EXPENSE_MARKETING = "marketing"
    EXPENSE_TRAINING = "training"
    EXPENSE_TYPE_CHOICES = [
        (EXPENSE_SALARY, _("Salary")),
        (EXPENSE_RENT, _("Rent")),
        (EXPENSE_PRODUCTS, pgettext_lazy("expense type", "Products")),
        (EXPENSE_CONSUMABLES, _("Consumables")),
        (EXPENSE_EQUIPMENT, _("Equipment")),
        (EXPENSE_FEES, _("Fees")),
        (EXPENSE_TAXI, _("Taxi")),
        (EXPENSE_GASOLINE, _("Gasoline")),
        (EXPENSE_MARKETING, _("Marketing")),
        (EXPENSE_TRAINING, _("Training")),
    ]

    INCOME_ONLINE = "online"
    INCOME_TERMINAL = "terminal"
    INCOME_CASH = "cash"
    INCOME_TRANSFER = "transfer"
    INCOME_TYPE_CHOICES = [
        (INCOME_ONLINE, _("Online")),
        (INCOME_TERMINAL, _("Terminal")),
        (INCOME_CASH, _("Cash")),
        (INCOME_TRANSFER, _("Transfer")),
    ]

    account = models.ForeignKey(
        FinancialAccount,
        related_name="transactions",
        on_delete=models.PROTECT,
        verbose_name=_("Account"),
    )
    date = models.DateField(verbose_name=_("Date"))
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name=_("Amount"))
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, verbose_name=_("Kind"))
    expense_type = models.CharField(
        max_length=20,
        choices=EXPENSE_TYPE_CHOICES,
        blank=True,
        verbose_name=_("Expense type"),
    )
    income_type = models.CharField(
        max_length=20,
        choices=INCOME_TYPE_CHOICES,
        blank=True,
        verbose_name=_("Income type"),
    )
    transfer_id = models.UUIDField(null=True, blank=True, verbose_name=_("Transfer id"))
    counterparty_name = models.CharField(max_length=255, blank=True, verbose_name=_("Counterparty name"))
    counterparty_iban = models.CharField(max_length=34, blank=True, verbose_name=_("Counterparty IBAN"))
    description = models.TextField(blank=True, verbose_name=_("Description"))
    external_id = models.CharField(max_length=512, blank=True, verbose_name=_("External id"))
    crm_orders = models.ManyToManyField(
        CrmOrder,
        related_name="financial_transactions",
        blank=True,
        verbose_name=_("CRM orders"),
    )
    waybills = models.ManyToManyField(
        "rsge.Waybill",
        related_name="financial_transactions",
        blank=True,
        verbose_name=_("Waybills"),
    )
    invoices = models.ManyToManyField(
        "rsge.Invoice",
        related_name="financial_transactions",
        blank=True,
        verbose_name=_("Invoices"),
    )
    matched_transaction = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Matched transaction"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("Financial transaction")
        verbose_name_plural = _("Financial transactions")
        ordering = ["-date", "-id"]
        indexes = [
            models.Index(fields=["date"], name="crm_fin_tx_date"),
            models.Index(fields=["transfer_id"], name="crm_fin_tx_transfer"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "external_id"],
                condition=~models.Q(external_id=""),
                name="uniq_fin_tx_account_external_id",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.date} {self.amount} {self.account}"


class FinancialTransactionRule(models.Model):
    OPERATOR_AND = "and"
    OPERATOR_OR = "or"
    OPERATOR_CHOICES = [
        (OPERATOR_AND, _("And")),
        (OPERATOR_OR, _("Or")),
    ]

    name = models.CharField(max_length=255, verbose_name=_("Name"))
    expense_type = models.CharField(
        max_length=20,
        choices=FinancialTransaction.EXPENSE_TYPE_CHOICES,
        verbose_name=_("Expense type"),
    )
    priority = models.IntegerField(verbose_name=_("Priority"))
    is_active = models.BooleanField(default=True, verbose_name=_("Active"))
    operator = models.CharField(max_length=3, choices=OPERATOR_CHOICES, verbose_name=_("Operator"))

    class Meta:
        verbose_name = _("Financial transaction rule")
        verbose_name_plural = _("Financial transaction rules")
        ordering = ["priority", "id"]

    def __str__(self) -> str:
        return self.name


class FinancialTransactionRuleCondition(models.Model):
    FIELD_ACCOUNT_IBAN = "account_iban"
    FIELD_COUNTERPARTY_IBAN = "counterparty_iban"
    FIELD_COUNTERPARTY_NAME = "counterparty_name"
    FIELD_DESCRIPTION = "description"
    FIELD_CHOICES = [
        (FIELD_ACCOUNT_IBAN, _("Account IBAN")),
        (FIELD_COUNTERPARTY_IBAN, _("Counterparty IBAN")),
        (FIELD_COUNTERPARTY_NAME, _("Counterparty name")),
        (FIELD_DESCRIPTION, _("Description")),
    ]

    rule = models.ForeignKey(
        FinancialTransactionRule,
        related_name="conditions",
        on_delete=models.CASCADE,
        verbose_name=_("Rule"),
    )
    field = models.CharField(max_length=32, choices=FIELD_CHOICES, verbose_name=_("Field"))
    pattern = models.CharField(max_length=512, verbose_name=_("Pattern"))

    class Meta:
        verbose_name = _("Financial transaction rule condition")
        verbose_name_plural = _("Financial transaction rule conditions")
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.field} {self.pattern}"


class AnalyticsOrderComposition(models.Model):
    PARSER_RULES = "rules"
    PARSER_LLM = "llm"
    PARSER_CHOICES = [
        (PARSER_RULES, _("Rules")),
        (PARSER_LLM, _("LLM")),
    ]

    order = models.OneToOneField(
        CrmOrder,
        related_name="analytics_composition",
        on_delete=models.CASCADE,
        verbose_name=_("Order"),
    )
    source_hash = models.CharField(max_length=64, verbose_name=_("Source hash"))
    parser = models.CharField(max_length=16, choices=PARSER_CHOICES, verbose_name=_("Parser"))
    parsed_at = models.DateTimeField(auto_now=True, verbose_name=_("Parsed at"))

    class Meta:
        verbose_name = _("Analytics order composition")
        verbose_name_plural = _("Analytics order compositions")

    def __str__(self) -> str:
        return f"Analytics composition for CrmOrder #{self.order_id}"


class AnalyticsOrderCompositionItem(models.Model):
    KIND_CAKE = "cake"
    KIND_BENTO = "bento"
    KIND_CUPCAKE = "cupcake"
    KIND_MACARON = "macaron"
    KIND_ADDON = "addon"
    KIND_OTHER = "other"
    KIND_CHOICES = [
        (KIND_CAKE, _("Cake")),
        (KIND_BENTO, _("Bento")),
        (KIND_CUPCAKE, _("Cupcake")),
        (KIND_MACARON, _("Macaron")),
        (KIND_ADDON, _("Addon")),
        (KIND_OTHER, _("Other")),
    ]

    composition = models.ForeignKey(
        AnalyticsOrderComposition,
        related_name="items",
        on_delete=models.CASCADE,
        verbose_name=_("Composition"),
    )
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, verbose_name=_("Kind"))
    name = models.CharField(max_length=255, verbose_name=_("Name"))
    quantity = models.PositiveIntegerField(verbose_name=_("Quantity"))
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        verbose_name=_("Weight, kg"),
    )
    filling = models.CharField(max_length=255, blank=True, verbose_name=_("Filling"))
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("Price"),
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("Analytics order composition item")
        verbose_name_plural = _("Analytics order composition items")

    def __str__(self) -> str:
        return self.name


def normalize_telegram_username(value: str) -> str:
    username = value.strip()
    lowered = username.lower()
    marker = "t.me/"
    index = lowered.find(marker)
    if index != -1:
        username = username[index + len(marker) :]
    username = username.split("?", 1)[0]
    username = username.strip("/")
    username = username.split("/", 1)[0]
    if username.startswith("@"):
        username = username[1:]
    return username


class SocialNetwork(models.Model):
    slug = models.SlugField(max_length=64, unique=True, verbose_name=_("Slug"))
    name = models.CharField(max_length=255, verbose_name=_("Name"))

    class Meta:
        verbose_name = _("Social network")
        verbose_name_plural = _("Social networks")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class LeadVertical(models.Model):
    slug = models.SlugField(max_length=64, unique=True, verbose_name=_("Slug"))
    name = models.CharField(max_length=255, verbose_name=_("Name"))
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    telegram_chat_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name=_("Telegram chat id"),
    )
    prompt_classify = models.TextField(verbose_name=_("Classify prompt"))
    prompt_geo = models.TextField(verbose_name=_("Geo prompt"))
    prompt_context = models.TextField(verbose_name=_("Context prompt"))
    prompt_profile = models.TextField(verbose_name=_("Profile prompt"))

    class Meta:
        verbose_name = _("Lead vertical")
        verbose_name_plural = _("Lead verticals")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class SocialKeyword(models.Model):
    vertical = models.ForeignKey(
        LeadVertical,
        related_name="keywords",
        on_delete=models.CASCADE,
        verbose_name=_("Vertical"),
    )
    word = models.CharField(max_length=255, verbose_name=_("Word"))

    class Meta:
        verbose_name = _("Social keyword")
        verbose_name_plural = _("Social keywords")
        ordering = ["word"]
        constraints = [
            models.UniqueConstraint(
                fields=["vertical", "word"],
                name="uniq_socialkeyword_vertical_word",
            ),
        ]

    def __str__(self) -> str:
        return self.word


class SocialSearchQuery(models.Model):
    query = models.CharField(max_length=255, verbose_name=_("Query"))
    kind = models.CharField(max_length=16, verbose_name=_("Kind"))
    recent = models.BooleanField(default=False, verbose_name=_("Recent"))
    post_limit = models.PositiveIntegerField(verbose_name=_("Post limit"))
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        verbose_name = _("Social search query")
        verbose_name_plural = _("Social search queries")
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.query


class SocialSource(models.Model):
    network = models.ForeignKey(
        SocialNetwork,
        related_name="sources",
        on_delete=models.CASCADE,
        verbose_name=_("Network"),
    )
    username = models.CharField(max_length=255, verbose_name=_("Username"))
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    title = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Title"))
    telegram_id = models.BigIntegerField(null=True, blank=True, verbose_name=_("Telegram ID"))
    last_message_id = models.BigIntegerField(default=0, verbose_name=_("Last message id"))

    class Meta:
        verbose_name = _("Social source")
        verbose_name_plural = _("Social sources")
        ordering = ["username"]
        constraints = [
            models.UniqueConstraint(
                fields=["network", "username"],
                name="uniq_socialsource_network_username",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.network.slug == "telegram":
            self.username = normalize_telegram_username(self.username)
            update_fields = kwargs.get("update_fields")
            if self.pk is not None:
                stored = SocialSource.objects.filter(pk=self.pk).values_list("username", flat=True).first()
                if stored is not None and stored != self.username:
                    self.telegram_id = None
                    self.last_message_id = 0
                    if update_fields is not None:
                        kwargs["update_fields"] = set(update_fields) | {
                            "username",
                            "telegram_id",
                            "last_message_id",
                        }
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.username


class SocialMessage(models.Model):
    channel = models.ForeignKey(
        SocialSource,
        related_name="messages",
        on_delete=models.CASCADE,
        verbose_name=_("Channel"),
    )
    external_id = models.CharField(max_length=255, verbose_name=_("External id"))
    url = models.CharField(max_length=2048, verbose_name=_("URL"))
    location = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Location"))
    topic = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Topic"))
    sent_at = models.DateTimeField(verbose_name=_("Sent at"))
    text = models.TextField(blank=True, default="", verbose_name=_("Text"))
    text_folded = models.TextField(blank=True, default="", editable=False, verbose_name=_("Folded text"))
    sender_id = models.CharField(max_length=255, null=True, blank=True, verbose_name=_("Sender ID"))
    sender_username = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("Sender username"),
    )
    context = models.JSONField(null=True, blank=True, verbose_name=_("Context"))
    profile = models.JSONField(null=True, blank=True, verbose_name=_("Profile"))
    processing_history = models.JSONField(default=list, verbose_name=_("Processing history"))

    class Meta:
        verbose_name = _("Social message")
        verbose_name_plural = _("Social messages")
        ordering = ["-sent_at", "-external_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["channel", "external_id"],
                name="uniq_socialmessage_channel_external_id",
            ),
        ]

    def save(self, *args, **kwargs):
        self.text_folded = self.text.casefold()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "text" in update_fields:
            kwargs["update_fields"] = set(update_fields) | {"text_folded"}
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.channel_id}#{self.external_id}"


class SocialLead(models.Model):
    message = models.ForeignKey(
        SocialMessage,
        related_name="leads",
        on_delete=models.CASCADE,
        verbose_name=_("Message"),
    )
    vertical = models.ForeignKey(
        LeadVertical,
        related_name="social_leads",
        on_delete=models.CASCADE,
        verbose_name=_("Vertical"),
    )
    keyword_match = models.BooleanField(default=False, verbose_name=_("Keyword match"))
    potential_lead = models.BooleanField(null=True, blank=True, verbose_name=_("Potential lead"))
    lead = models.BooleanField(null=True, blank=True, verbose_name=_("Lead"))
    lead_notified = models.BooleanField(default=False, verbose_name=_("Lead notified"))
    processing_history = models.JSONField(default=list, verbose_name=_("Processing history"))

    class Meta:
        verbose_name = _("Social lead")
        verbose_name_plural = _("Social leads")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["message", "vertical"],
                name="uniq_sociallead_message_vertical",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.message_id}:{self.vertical_id}"


def append_processing_event(row: SocialMessage | SocialLead, event: dict) -> None:
    row.processing_history = [
        *row.processing_history,
        {"at": timezone.now().isoformat(), **event},
    ]


class MorningArrivalNotice(models.Model):
    work_date = models.DateField(unique=True, verbose_name=_("Work date"))
    sent_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Sent at"))

    class Meta:
        verbose_name = _("Morning arrival notice")
        verbose_name_plural = _("Morning arrival notices")

    def __str__(self) -> str:
        return str(self.work_date)


class WhatsAppNumberCheck(CrmOrder):
    class Meta:
        proxy = True
        verbose_name = _("WhatsApp number check")
        verbose_name_plural = _("WhatsApp number check")


class WhatsAppGetNewQr(CrmOrder):
    class Meta:
        proxy = True
        verbose_name = _("WhatsApp get new QR")
        verbose_name_plural = _("WhatsApp get new QR")


class TelegramNumberCheck(CrmOrder):
    class Meta:
        proxy = True
        verbose_name = _("Telegram number check")
        verbose_name_plural = _("Telegram number check")
