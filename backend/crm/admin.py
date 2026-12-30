from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.forms.models import BaseInlineFormSet
from django.shortcuts import redirect
from django.template.defaultfilters import linebreaksbr
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from accounts.permissions import can_set_order_status
from crm.bog_personal_statement import import_bog_personal_statement
from crm.bog_statement import import_bog_statement
from crm.flowwow import sync_flowwow_order_status_from_crm
from crm.flowwow_statement import import_flowwow_statement
from crm.history import record_crm_order_event, snapshot_crm_order
from crm.liberty_statement import import_liberty_statement
from crm.tbc_statement import import_tbc_statement
from crm.models import (
    CardSmsMessage,
    CrmOrder,
    CrmOrderEvent,
    CrmOrderReview,
    CrmOrderImage,
    CrmSettings,
    FinancialAccount,
    FinancialTransaction,
    FinancialTransactionRule,
    FinancialTransactionRuleCondition,
    FlowwowFilling,
    FlowwowProduct,
    FlowwowSubcategory,
    FlowwowSubcategoryTechCard,
    ResolvedTelegramPhone,
    LeadVertical,
    SocialKeyword,
    SocialLead,
    SocialMessage,
    SocialNetwork,
    SocialSearchQuery,
    SocialSource,
    TelegramNumberCheck,
    WhatsAppGetNewQr,
    WhatsAppNumberCheck,
    WoltProduct,
)
from accounts.permissions import can_set_order_status
from crm.serializers import confirmation_blocked_by_saved_items
from crm.transaction_rules import categorize_uncategorized_expenses
from crm.late_prep_alerts import schedule_crm_order_telegram_sync
from delivery.interface import sync_order_delivery
from crm.telegram_channels import refresh_keyword_matches
from crm.telegram_user import resolve_phone
from crm.website import sync_website_order_status_from_crm
from crm.wolt_statement import import_wolt_statement
from orders.email import schedule_order_confirmed_email
from crm.whatsapp import check_number, get_new_qr
from inventory.services import sync_order_write_off


class AssignedFilter(admin.SimpleListFilter):
    def lookups(self, request, model_admin):
        return (("yes", _("Yes")), ("no", _("No")))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(**{f"{self.parameter_name}__isnull": False}).distinct()
        if self.value() == "no":
            return queryset.filter(**{f"{self.parameter_name}__isnull": True})
        return queryset


class TechCardAssignedFilter(AssignedFilter):
    title = _("Tech card")
    parameter_name = "tech_card"


class ModifiersAssignedFilter(AssignedFilter):
    title = _("Modifiers")
    parameter_name = "modifiers"


def filling_title_choices(
    instance: FlowwowFilling,
) -> list[tuple[str, list[tuple[str, str]]]]:
    subcategory_names = dict(
        FlowwowSubcategory.objects.values_list("sub_category_id", "name")
    )
    other = str(_("Other"))
    labels: dict[str, str] = {}
    groups: dict[str, dict[str, str]] = {}
    for sub_category_id, fillings in FlowwowProduct.objects.values_list("sub_category_id", "fillings"):
        group_name = subcategory_names.get(sub_category_id, other)
        bucket = groups.setdefault(group_name, {})
        for raw in fillings:
            text = raw.strip()
            title = text.casefold()
            if not title:
                continue
            labels.setdefault(title, text)
            bucket.setdefault(title, labels[title])
    other_bucket = groups.setdefault(other, {})
    for title in FlowwowFilling.objects.filter(modifiers=None).values_list("title", flat=True):
        if title not in labels:
            labels[title] = title
            other_bucket[title] = title
    mapped = set(FlowwowFilling.objects.exclude(modifiers=None).values_list("title", flat=True))
    if instance.pk:
        mapped.discard(instance.title)
        if instance.title not in labels:
            labels[instance.title] = instance.title
            other_bucket[instance.title] = instance.title
    for bucket in groups.values():
        for title in [title for title in bucket if title in mapped]:
            del bucket[title]
    choices: list[tuple[str, list[tuple[str, str]]]] = []
    for name in sorted(groups, key=lambda name: (name == other, name)):
        bucket = groups[name]
        if not bucket:
            continue
        choices.append((name, sorted(bucket.items(), key=lambda item: item[1])))
    return choices


def subcategory_pair_choices(instance: FlowwowSubcategoryTechCard) -> list[tuple[str, str]]:
    taken = set(FlowwowSubcategoryTechCard.objects.values_list("sub_category_id", "volume_grams"))
    if instance.pk:
        taken.discard((instance.sub_category_id, instance.volume_grams))
    names = {row.sub_category_id: row for row in FlowwowSubcategory.objects.all()}
    choices: list[tuple[str, str]] = []
    seen: set[tuple[int, int]] = set()
    rows = (
        FlowwowProduct.objects.exclude(volume_grams=None)
        .values_list("sub_category_id", "volume_grams")
        .distinct()
    )
    for sub_category_id, volume_grams in rows:
        _append_subcategory_pair(choices, seen, names, taken, sub_category_id, volume_grams)
    if instance.pk:
        _append_subcategory_pair(
            choices,
            seen,
            names,
            taken,
            instance.sub_category_id,
            instance.volume_grams,
        )
    choices.sort(key=lambda item: item[1])
    return choices


def _append_subcategory_pair(
    choices: list[tuple[str, str]],
    seen: set[tuple[int, int]],
    names: dict[int, FlowwowSubcategory],
    taken: set[tuple[int, int]],
    sub_category_id: int,
    volume_grams: int,
) -> None:
    key = (sub_category_id, volume_grams)
    if key in seen or key in taken or sub_category_id not in names:
        return
    subcategory = names[sub_category_id]
    seen.add(key)
    label = f"{subcategory.category_name} / {subcategory.name} — {volume_grams} g"
    choices.append((f"{sub_category_id}:{volume_grams}", label))


class FlowwowFillingAdminForm(forms.ModelForm):
    title = forms.ChoiceField(label=_("Title"))

    class Meta:
        model = FlowwowFilling
        fields = ["title", "modifiers"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].choices = filling_title_choices(self.instance)


class FlowwowSubcategoryTechCardAdminForm(forms.ModelForm):
    pair = forms.ChoiceField(label=_("Subcategory"))

    class Meta:
        model = FlowwowSubcategoryTechCard
        fields = ["tech_card"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pair"].choices = subcategory_pair_choices(self.instance)
        if self.instance.pk:
            self.fields["pair"].initial = (
                f"{self.instance.sub_category_id}:{self.instance.volume_grams}"
            )

    def save(self, commit=True):
        sub_category_id, volume_grams = self.cleaned_data["pair"].split(":")
        self.instance.sub_category_id = int(sub_category_id)
        self.instance.volume_grams = int(volume_grams)
        return super().save(commit)


class WhatsAppNumberCheckForm(forms.Form):
    number = forms.CharField(label=_("Number"))


class TelegramNumberCheckForm(forms.Form):
    number = forms.CharField(label=_("Number"))


class BogStatementUploadForm(forms.Form):
    file = forms.FileField(label=_("File"))


@admin.register(CrmSettings)
class CrmSettingsAdmin(admin.ModelAdmin):
    fields = ["monthly_rent"]

    def has_add_permission(self, request):
        return not CrmSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = CrmSettings.load()
        return redirect(reverse("admin:crm_crmsettings_change", args=[obj.pk]))


class CrmOrderAdminForm(forms.ModelForm):
    class Meta:
        model = CrmOrder
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        if (
            self.instance.pk
            and self.instance.status == CrmOrder.STATUS_UNCONFIRMED
            and cleaned.get("status") == CrmOrder.STATUS_NEW
            and confirmation_blocked_by_saved_items(self.instance)
        ):
            raise ValidationError(
                _("Set order items without review before confirming."),
            )
        return cleaned


class CrmOrderImageInline(admin.TabularInline):
    model = CrmOrderImage
    extra = 1
    fields = ["image", "position"]


@admin.register(CrmOrder)
class CrmOrderAdmin(admin.ModelAdmin):
    form = CrmOrderAdminForm
    list_display = [
        "id",
        "date",
        "time_slot",
        "contact_summary",
        "nickname",
        "fulfillment_type",
        "status",
        "taken_by",
        "created_by",
        "delivered_by",
        "weight",
        "filling",
        "cake_price",
        "delivery_price",
        "prepayment",
        "is_paid",
        "payment_type",
        "deleted",
    ]
    list_display_links = ["id", "date"]
    list_filter = ["date", "fulfillment_type", "status", "is_paid", "payment_type", "deleted"]
    search_fields = [
        "id",
        "contact",
        "nickname",
        "delivery_address",
        "filling",
        "description",
        "internal_description",
        "weight",
        "wolt_order_id",
    ]
    date_hierarchy = "date"
    inlines = [CrmOrderImageInline]
    change_list_template = "admin/crm/crmorder/change_list.html"
    readonly_fields = [
        "id",
        "created_at",
        "updated_at",
        "telegram_message_id",
        "telegram_media_ids",
        "telegram_payload_hash",
        "telegram_posted_date",
        "telegram_posted_time_start",
        "telegram_posted_time_end",
        "telegram_posted_when_ready",
        "telegram_posted_items",
        "wolt_order_id",
    ]

    def get_urls(self):
        urls = [
            path(
                "upload-wolt/",
                self.admin_site.admin_view(self.upload_wolt_view),
                name="crm_crmorder_upload_wolt",
            ),
        ]
        return urls + super().get_urls()

    def upload_wolt_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_wolt_statement(form.cleaned_data["file"], request.user)
                if result.error:
                    self.message_user(
                        request,
                        format_html(
                            '{} <a href="{}">{}</a>',
                            linebreaksbr(result.error),
                            reverse(f"{self.admin_site.name}:crm_woltproduct_changelist"),
                            _("Wolt products"),
                        ),
                        level=messages.ERROR,
                    )
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s orders, skipped %(skipped)s existing, %(rejected)s rejected.")
                        % {
                            "created": result.created,
                            "skipped": result.skipped,
                            "rejected": result.rejected,
                        },
                    )
                    return redirect(f"{self.admin_site.name}:crm_crmorder_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload Wolt statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )
    fieldsets = (
        (
            _("Schedule"),
            {
                "fields": ("date", "time_start", "time_end", "when_ready"),
            },
        ),
        (
            _("Customer & Delivery"),
            {
                "fields": (
                    "contact",
                    "is_gift",
                    "nickname",
                    "delivery_address",
                    "fulfillment_type",
                    "status",
                    "taken_by",
                    "created_by",
                    "delivered_by",
                ),
            },
        ),
        (
            _("Cake Details"),
            {
                "fields": ("weight", "filling", "description", "internal_description"),
            },
        ),
        (
            _("Payment"),
            {
                "fields": (
                    "cake_price",
                    "delivery_price",
                    "prepayment",
                    "is_paid",
                    "payment_type",
                    "payment_date",
                ),
            },
        ),
        (
            _("Metadata"),
            {
                "fields": ("id", "wolt_order_id", "deleted", "created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
        (
            _("Telegram"),
            {
                "fields": (
                    "telegram_message_id",
                    "telegram_media_ids",
                    "telegram_payload_hash",
                    "telegram_posted_date",
                    "telegram_posted_time_start",
                    "telegram_posted_time_end",
                    "telegram_posted_when_ready",
                    "telegram_posted_items",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description=_("Time"))
    def time_slot(self, obj: CrmOrder) -> str:
        if obj.when_ready:
            return _("When ready")
        if obj.time_start is None:
            return _("Unknown")
        if obj.time_end:
            return f"{obj.time_start.strftime('%H:%M')} – {obj.time_end.strftime('%H:%M')}"
        return obj.time_start.strftime("%H:%M")

    @admin.display(description=_("Contact"))
    def contact_summary(self, obj: CrmOrder) -> str:
        return obj.contact[:50]

    def save_model(self, request, obj, form, change):
        previous_status = form.initial["status"] if change else None
        if (
            obj.status == CrmOrder.STATUS_EATEN_BY_OPOSSUMS
            and obj.status != previous_status
            and not can_set_order_status(request.user, obj.fulfillment_type, obj.status)
        ):
            raise PermissionDenied
        if change:
            request.crm_order_event_before = snapshot_crm_order(CrmOrder.objects.get(pk=obj.pk))
            sync_flowwow_order_status_from_crm(obj, form.initial["status"])
        else:
            request.crm_order_event_before = None
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        action = (
            CrmOrderEvent.ACTION_CREATED
            if request.crm_order_event_before is None
            else CrmOrderEvent.ACTION_UPDATED
        )
        record_crm_order_event(
            form.instance,
            action,
            CrmOrderEvent.SOURCE_ADMIN,
            request.user,
            request.crm_order_event_before,
        )
        sync_order_write_off(form.instance)
        sync_website_order_status_from_crm(form.instance)
        schedule_crm_order_telegram_sync(form.instance.pk)
        sync_order_delivery(form.instance.pk)
        if request.crm_order_event_before is not None:
            schedule_order_confirmed_email(
                form.instance,
                request.crm_order_event_before["status"],
            )


@admin.register(FlowwowProduct)
class FlowwowProductAdmin(admin.ModelAdmin):
    list_display = [
        "product_id",
        "name",
        "sub_category_id",
        "volume_grams",
        "type",
        "is_active",
        "tech_card",
    ]
    list_filter = ["sub_category_id", "type", "is_active", TechCardAssignedFilter]
    search_fields = ["name"]
    filter_horizontal = ["modifiers"]
    readonly_fields = [
        "product_id",
        "offer_id",
        "name",
        "type",
        "category_id",
        "sub_category_id",
        "volume_grams",
        "fillings",
        "is_active",
        "is_archived",
        "synced_at",
    ]

    def has_add_permission(self, request):
        return False


@admin.register(FlowwowSubcategoryTechCard)
class FlowwowSubcategoryTechCardAdmin(admin.ModelAdmin):
    form = FlowwowSubcategoryTechCardAdminForm
    list_display = ["subcategory_name", "volume_grams", "tech_card"]
    list_filter = ["sub_category_id"]
    autocomplete_fields = ["tech_card"]

    @admin.display(description=_("Subcategory"))
    def subcategory_name(self, obj: FlowwowSubcategoryTechCard) -> str:
        return str(FlowwowSubcategory.objects.get(sub_category_id=obj.sub_category_id))


@admin.register(WoltProduct)
class WoltProductAdmin(admin.ModelAdmin):
    list_display = ["name", "tech_card", "weight_kg"]
    list_filter = [TechCardAssignedFilter]
    search_fields = ["name"]
    autocomplete_fields = ["tech_card"]
    filter_horizontal = ["modifiers"]


@admin.register(FlowwowFilling)
class FlowwowFillingAdmin(admin.ModelAdmin):
    form = FlowwowFillingAdminForm
    list_display = ["title", "created_at"]
    search_fields = ["title"]
    list_filter = [ModifiersAssignedFilter]
    filter_horizontal = ["modifiers"]


@admin.register(WhatsAppNumberCheck)
class WhatsAppNumberCheckAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        form = WhatsAppNumberCheckForm(request.GET or None)
        result = None
        if form.is_valid():
            result = check_number(form.cleaned_data["number"])

        context = {
            **self.admin_site.each_context(request),
            "title": _("WhatsApp number check"),
            "form": form,
            "result": result,
            "opts": self.model._meta,
            "cl": {"opts": self.model._meta},
        }
        if extra_context:
            context.update(extra_context)

        return TemplateResponse(
            request,
            "admin/crm/whatsappnumbercheck/change_list.html",
            context,
        )


@admin.register(WhatsAppGetNewQr)
class WhatsAppGetNewQrAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        result = None
        if request.method == "POST":
            result = get_new_qr()

        context = {
            **self.admin_site.each_context(request),
            "title": _("WhatsApp get new QR"),
            "result": result,
            "opts": self.model._meta,
            "cl": {"opts": self.model._meta},
        }
        if extra_context:
            context.update(extra_context)

        return TemplateResponse(
            request,
            "admin/crm/whatsappgetnewqr/change_list.html",
            context,
        )


@admin.register(SocialNetwork)
class SocialNetworkAdmin(admin.ModelAdmin):
    list_display = ["slug", "name"]
    search_fields = ["slug", "name"]


@admin.register(LeadVertical)
class LeadVerticalAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "enabled", "telegram_chat_id"]
    search_fields = ["name", "slug"]
    list_filter = ["enabled"]


@admin.register(SocialSearchQuery)
class SocialSearchQueryAdmin(admin.ModelAdmin):
    list_display = ["query", "kind", "recent", "post_limit", "enabled", "position"]
    list_filter = ["kind", "enabled", "recent"]
    search_fields = ["query"]


@admin.register(SocialLead)
class SocialLeadAdmin(admin.ModelAdmin):
    list_display = ["message", "vertical", "keyword_match", "potential_lead", "lead", "lead_notified"]
    list_filter = ["vertical", "keyword_match", "potential_lead", "lead", "lead_notified"]

    def has_add_permission(self, request):
        return False


@admin.register(SocialKeyword)
class SocialKeywordAdmin(admin.ModelAdmin):
    list_display = ["word", "vertical"]
    list_filter = ["vertical"]
    search_fields = ["word"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        refresh_keyword_matches()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        refresh_keyword_matches()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        refresh_keyword_matches()


@admin.register(SocialSource)
class SocialSourceAdmin(admin.ModelAdmin):
    list_display = ["username", "network", "enabled", "title", "telegram_id", "last_message_id"]
    list_filter = ["network", "enabled"]
    search_fields = ["username", "title"]
    readonly_fields = ["title", "telegram_id", "last_message_id"]


@admin.register(SocialMessage)
class SocialMessageAdmin(admin.ModelAdmin):
    list_display = [
        "sent_at",
        "channel",
        "external_id",
        "sender_id",
        "sender_username",
        "text",
    ]
    list_filter = ["channel"]
    search_fields = ["text", "sender_username"]
    date_hierarchy = "sent_at"

    def has_add_permission(self, request):
        return False


@admin.register(ResolvedTelegramPhone)
class ResolvedTelegramPhoneAdmin(admin.ModelAdmin):
    list_display = ["number", "resolved", "user_id", "username", "checked_at"]
    search_fields = ["number"]
    list_filter = ["resolved"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TelegramNumberCheck)
class TelegramNumberCheckAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        form = TelegramNumberCheckForm(request.GET or None)
        result = None
        if form.is_valid():
            result = resolve_phone(form.cleaned_data["number"])

        context = {
            **self.admin_site.each_context(request),
            "title": _("Telegram number check"),
            "form": form,
            "result": result,
            "opts": self.model._meta,
            "cl": {"opts": self.model._meta},
        }
        if extra_context:
            context.update(extra_context)

        return TemplateResponse(
            request,
            "admin/crm/telegramnumbercheck/change_list.html",
            context,
        )


@admin.register(FinancialAccount)
class FinancialAccountAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "bank_name", "iban", "currency", "cards", "sms_names", "card_type"]
    search_fields = ["name", "bank_name", "iban"]


@admin.register(CardSmsMessage)
class CardSmsMessageAdmin(admin.ModelAdmin):
    list_display = [
        "received_at",
        "status",
        "card_last4",
        "currency",
        "amount",
        "merchant",
        "sms_date",
        "finance_db",
        "transaction_id",
    ]
    list_filter = ["status", "currency", "finance_db"]
    search_fields = ["message_id", "merchant", "card_last4"]

    def has_add_permission(self, request):
        return False


class FinancialTransactionRuleConditionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        count = 0
        for form in self.forms:
            if not form.cleaned_data:
                continue
            if form.cleaned_data.get("DELETE"):
                continue
            count += 1
        if count == 0:
            raise ValidationError(_("Add at least one condition."))


class FinancialTransactionRuleConditionInline(admin.TabularInline):
    model = FinancialTransactionRuleCondition
    formset = FinancialTransactionRuleConditionFormSet
    extra = 1
    fields = ["field", "pattern"]


@admin.register(FinancialTransactionRule)
class FinancialTransactionRuleAdmin(admin.ModelAdmin):
    list_display = ["name", "expense_type", "operator", "priority", "is_active"]
    list_filter = ["expense_type", "operator", "is_active"]
    ordering = ["priority", "id"]
    inlines = [FinancialTransactionRuleConditionInline]


@admin.register(FinancialTransaction)
class FinancialTransactionAdmin(admin.ModelAdmin):
    list_display = [
        "date",
        "account",
        "amount",
        "kind",
        "income_type",
        "expense_type",
        "matched_transaction",
        "crm_orders_display",
    ]
    list_filter = ["kind", "income_type", "expense_type", "account"]
    date_hierarchy = "date"
    search_fields = ["description", "counterparty_name", "external_id"]
    autocomplete_fields = ["account", "crm_orders", "matched_transaction"]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("matched_transaction__account")
            .prefetch_related("crm_orders")
        )

    @admin.display(description=_("CRM orders"))
    def crm_orders_display(self, obj: FinancialTransaction) -> str:
        return ", ".join(str(order) for order in obj.crm_orders.all())
    change_list_template = "admin/crm/financialtransaction/change_list.html"

    def get_urls(self):
        urls = [
            path(
                "upload-bog/",
                self.admin_site.admin_view(self.upload_bog_view),
                name="crm_financialtransaction_upload_bog",
            ),
            path(
                "upload-bog-personal/",
                self.admin_site.admin_view(self.upload_bog_personal_view),
                name="crm_financialtransaction_upload_bog_personal",
            ),
            path(
                "upload-liberty/",
                self.admin_site.admin_view(self.upload_liberty_view),
                name="crm_financialtransaction_upload_liberty",
            ),
            path(
                "upload-flowwow/",
                self.admin_site.admin_view(self.upload_flowwow_view),
                name="crm_financialtransaction_upload_flowwow",
            ),
            path(
                "upload-tbc/",
                self.admin_site.admin_view(self.upload_tbc_view),
                name="crm_financialtransaction_upload_tbc",
            ),
            path(
                "apply-rules/",
                self.admin_site.admin_view(self.apply_rules_view),
                name="crm_financialtransaction_apply_rules",
            ),
        ]
        return urls + super().get_urls()

    def apply_rules_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_change_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            categorized = categorize_uncategorized_expenses()
            self.message_user(
                request,
                _("Categorized %(count)s transactions.") % {"count": categorized},
            )
            return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": _("Apply categorization rules"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/apply_rules.html",
            context,
        )

    def upload_bog_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_bog_statement(form.cleaned_data["file"])
                if result.error:
                    self.message_user(request, result.error, level=messages.ERROR)
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s, skipped %(skipped)s duplicates.")
                        % {"created": result.created, "skipped": result.skipped},
                    )
                    return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload Bank of Georgia statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )

    def upload_bog_personal_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_bog_personal_statement(form.cleaned_data["file"])
                if result.error:
                    self.message_user(request, result.error, level=messages.ERROR)
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s, skipped %(skipped)s duplicates.")
                        % {"created": result.created, "skipped": result.skipped},
                    )
                    return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload Bank of Georgia personal statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )

    def upload_liberty_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_liberty_statement(form.cleaned_data["file"])
                if result.error:
                    self.message_user(request, result.error, level=messages.ERROR)
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s, skipped %(skipped)s duplicates.")
                        % {"created": result.created, "skipped": result.skipped},
                    )
                    return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload Liberty statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )

    def upload_flowwow_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_flowwow_statement(form.cleaned_data["file"])
                if result.error:
                    self.message_user(request, result.error, level=messages.ERROR)
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s, skipped %(skipped)s duplicates.")
                        % {"created": result.created, "skipped": result.skipped},
                    )
                    return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload Flowwow statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )

    def upload_tbc_view(self, request):
        request.current_app = self.admin_site.name
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            form = BogStatementUploadForm(request.POST, request.FILES)
            if form.is_valid():
                result = import_tbc_statement(form.cleaned_data["file"])
                if result.error:
                    self.message_user(request, result.error, level=messages.ERROR)
                else:
                    self.message_user(
                        request,
                        _("Imported %(created)s, skipped %(skipped)s duplicates.")
                        % {"created": result.created, "skipped": result.skipped},
                    )
                    return redirect(f"{self.admin_site.name}:crm_financialtransaction_changelist")
        else:
            form = BogStatementUploadForm()
        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "opts": self.model._meta,
            "title": _("Upload TBC statement"),
        }
        return TemplateResponse(
            request,
            "admin/crm/financialtransaction/upload_bog.html",
            context,
        )


class PersonalFinancialTransactionAdmin(FinancialTransactionAdmin):
    list_display = [
        "date",
        "account",
        "amount",
        "kind",
        "income_type",
        "expense_type",
        "matched_transaction",
    ]
    autocomplete_fields = ["account", "matched_transaction"]
    exclude = ["crm_orders", "waybills", "invoices"]


class PersonalAdminSite(admin.AdminSite):
    site_header = _("Personal finance")
    site_title = _("Personal finance")
    index_title = _("Personal finance")


personal_admin_site = PersonalAdminSite(name="personal_admin")
@admin.register(CrmOrderReview)
class CrmOrderReviewAdmin(admin.ModelAdmin):
    list_display = ["order", "rating", "text", "created_at", "updated_at"]
    list_filter = ["rating"]
    search_fields = ["order__id", "text"]
    ordering = ["-created_at"]


personal_admin_site.register(FinancialAccount, FinancialAccountAdmin)
personal_admin_site.register(FinancialTransactionRule, FinancialTransactionRuleAdmin)
personal_admin_site.register(FinancialTransaction, PersonalFinancialTransactionAdmin)
