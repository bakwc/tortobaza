import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def generate_courier_token() -> str:
    return secrets.token_hex(32)


class DeliveryTask(models.Model):
    STATUS_WAITING = "waiting"
    STATUS_TO_DELIVER = "to_deliver"
    STATUS_IN_DELIVERY = "in_delivery"
    STATUS_DELIVERED = "delivered"
    STATUS_CHOICES = [
        (STATUS_WAITING, _("Waiting")),
        (STATUS_TO_DELIVER, _("To deliver")),
        (STATUS_IN_DELIVERY, _("In delivery")),
        (STATUS_DELIVERED, _("Delivered")),
    ]

    order = models.OneToOneField(
        "crm.CrmOrder",
        related_name="delivery_task",
        on_delete=models.CASCADE,
        verbose_name=_("Order"),
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        verbose_name=_("Status"),
    )
    pickup_at = models.DateTimeField(null=True, blank=True, verbose_name=_("Pickup at"))
    courier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="delivery_tasks",
        on_delete=models.PROTECT,
        verbose_name=_("Courier"),
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="delivery_tasks_assigned",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Assigned by"),
    )
    assigned_at = models.DateTimeField(verbose_name=_("Assigned at"))
    synced_hash = models.CharField(max_length=64, blank=True, default="", verbose_name=_("Synced hash"))
    last_reminder_slot = models.IntegerField(null=True, blank=True, verbose_name=_("Last reminder slot"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("Delivery task")
        verbose_name_plural = _("Delivery tasks")
        ordering = ["pickup_at", "id"]

    def __str__(self) -> str:
        return f"Delivery task #{self.pk} order #{self.order_id}"


class CourierDevice(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="courier_devices",
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_courier_token,
        verbose_name=_("Token"),
    )
    fcm_token = models.CharField(max_length=512, blank=True, default="", verbose_name=_("FCM token"))
    app_version = models.CharField(max_length=64, blank=True, default="", verbose_name=_("App version"))
    last_seen_at = models.DateTimeField(default=timezone.now, verbose_name=_("Last seen at"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))

    class Meta:
        verbose_name = _("Courier device")
        verbose_name_plural = _("Courier devices")

    def __str__(self) -> str:
        return f"Courier device #{self.pk} user #{self.user_id}"


class CourierLocation(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="courier_locations",
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    lat = models.DecimalField(max_digits=9, decimal_places=6, verbose_name=_("Latitude"))
    lng = models.DecimalField(max_digits=9, decimal_places=6, verbose_name=_("Longitude"))
    accuracy_meters = models.FloatField(null=True, blank=True, verbose_name=_("Accuracy meters"))
    recorded_at = models.DateTimeField(verbose_name=_("Recorded at"))

    class Meta:
        verbose_name = _("Courier location")
        verbose_name_plural = _("Courier locations")
        ordering = ["recorded_at", "id"]
        indexes = [
            models.Index(fields=["user", "recorded_at"], name="delivery_loc_user_recorded"),
        ]

    def __str__(self) -> str:
        return f"Courier location #{self.pk} user #{self.user_id}"
