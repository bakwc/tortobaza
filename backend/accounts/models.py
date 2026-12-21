from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserProfile(models.Model):
    GENDER_MALE = "male"
    GENDER_FEMALE = "female"
    GENDER_CHOICES = [
        (GENDER_MALE, _("Male")),
        (GENDER_FEMALE, _("Female")),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="profile",
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    hourly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("Hourly rate"),
    )
    monthly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("Monthly rate"),
    )
    can_login = models.BooleanField(default=True, verbose_name=_("Can log in"))
    telegram_username = models.CharField(max_length=32, blank=True, verbose_name=_("Telegram username"))
    phone = models.CharField(max_length=64, blank=True, default="", verbose_name=_("Phone"))
    internal_name = models.CharField(max_length=64, blank=True, verbose_name=_("Internal name"))
    gender = models.CharField(
        max_length=6,
        choices=GENDER_CHOICES,
        default=GENDER_FEMALE,
        verbose_name=_("Gender"),
    )
    is_active_courier = models.BooleanField(default=False, verbose_name=_("Active courier"))
    bark_device_key = models.CharField(max_length=128, blank=True, verbose_name=_("Bark device key"))
    position = models.CharField(max_length=64, blank=True, default="", verbose_name=_("Position"))
    in_schedule = models.BooleanField(default=False, verbose_name=_("In schedule"))
    skip_late_alerts = models.BooleanField(default=False, verbose_name=_("Skip late alerts"))
    shift_start_time = models.TimeField(null=True, blank=True, verbose_name=_("Shift start time"))
    earliest_arrival_time = models.TimeField(
        null=True,
        blank=True,
        verbose_name=_("Earliest possible arrival"),
    )
    car_number = models.CharField(max_length=32, blank=True, default="", verbose_name=_("Car number"))

    class Meta:
        verbose_name = _("Profile")
        verbose_name_plural = _("Profiles")

    def __str__(self) -> str:
        return f"{self.user} profile"


class SectionAccess(models.Model):
    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ("view_orders", _("Orders: view")),
            ("view_assigned_orders", _("Orders: view assigned")),
            ("edit_orders", _("Orders: create, edit, delete")),
            ("require_ready_photo", _("Orders: require a photo when marking ready")),
            ("view_menu", _("Menu: view")),
            ("edit_menu", _("Menu: edit")),
            ("view_inventory", _("Inventory: view")),
            ("edit_inventory", _("Inventory: edit")),
            ("view_finished", _("Finished goods: view")),
            ("edit_own_finished", _("Finished goods: create and edit own")),
            ("edit_finished", _("Finished goods: create and edit all")),
            ("view_finance", _("Finance: view")),
            ("edit_finance", _("Finance: edit")),
            ("view_employees", _("Employees: view")),
            ("edit_employees", _("Employees: edit")),
            ("view_schedule", _("Schedule: view")),
            ("edit_schedule", _("Schedule: edit timesheet and schedule")),
            ("view_rsge", _("RSGE: view")),
            ("edit_rsge", _("RSGE: edit")),
            ("view_analytics", _("Analytics: view")),
            ("view_history", _("History: view")),
            ("view_costs", _("See costs, suppliers and supplies")),
            ("view_catalog", _("Catalog: view")),
            ("edit_catalog", _("Catalog: edit")),
            ("view_leads", _("Leads: view")),
            ("edit_leads", _("Leads: edit")),
            ("view_wishlist", _("Wishlist: view")),
            ("edit_wishlist", _("Wishlist: edit")),
            ("view_gallery", _("Gallery: view")),
            ("view_clients", _("Clients: view")),
            ("edit_clients", _("Clients: edit")),
            ("view_pigs", _("Pigs: view")),
            ("view_delivery", _("Delivery: view")),
            ("edit_delivery", _("Delivery: edit")),
            ("view_order_delivery_time", _("Orders: view delivery time")),
            ("view_order_delivery_cooking_time", _("Orders: view delivery cooking time")),
            ("view_order_delivery_address", _("Orders: view delivery address")),
            ("view_order_delivery_contacts", _("Orders: view delivery contacts")),
            ("view_order_delivery_price", _("Orders: view delivery price")),
            ("view_order_pickup_time", _("Orders: view pickup time")),
            ("view_order_pickup_cooking_time", _("Orders: view pickup cooking time")),
            ("view_order_pickup_address", _("Orders: view pickup address")),
            ("view_order_pickup_contacts", _("Orders: view pickup contacts")),
            ("view_order_pickup_price", _("Orders: view pickup price")),
            ("view_order_payment_link", _("Orders: view payment link")),
            ("edit_order_payment_link", _("Orders: create payment link")),
            ("set_order_delivery_status_unconfirmed", _("Orders: set delivery status to unconfirmed")),
            ("set_order_delivery_status_new", _("Orders: set delivery status to new")),
            ("set_order_delivery_status_in_work", _("Orders: set delivery status to in work")),
            ("set_order_delivery_status_ready", _("Orders: set delivery status to ready")),
            ("set_order_delivery_status_client_approved", _("Orders: set delivery status to client approved")),
            ("set_order_delivery_status_in_delivery", _("Orders: set delivery status to in delivery")),
            ("set_order_delivery_status_delivered", _("Orders: set delivery status to delivered")),
            ("set_order_pickup_status_unconfirmed", _("Orders: set pickup status to unconfirmed")),
            ("set_order_pickup_status_new", _("Orders: set pickup status to new")),
            ("set_order_pickup_status_in_work", _("Orders: set pickup status to in work")),
            ("set_order_pickup_status_ready", _("Orders: set pickup status to ready")),
            ("set_order_pickup_status_client_approved", _("Orders: set pickup status to client approved")),
            ("set_order_pickup_status_in_delivery", _("Orders: set pickup status to in delivery")),
            ("set_order_pickup_status_delivered", _("Orders: set pickup status to delivered")),
        ]

    def __str__(self) -> str:
        return "section access"


def chef_identity(user) -> tuple[str, str | None, str | None, str]:
    profile = UserProfile.objects.filter(user=user).first()
    if profile is None:
        return user.username, None, None, UserProfile.GENDER_FEMALE
    telegram_nick = None
    telegram_url = None
    if profile.telegram_username:
        telegram_nick = profile.telegram_username.lstrip("@")
        telegram_url = f"https://t.me/{telegram_nick}"
    if profile.internal_name:
        display_name = profile.internal_name
    elif telegram_nick is not None:
        display_name = telegram_nick
    else:
        display_name = user.username
    return display_name, telegram_url, telegram_nick, profile.gender
