from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

DELIVERY_SCHEDULE_ALL_DAY = "all_day"
DELIVERY_SCHEDULE_EXPRESS = "express"
DELIVERY_SCHEDULE_SAME_DAY = "same_day"
DELIVERY_SCHEDULE_NEXT_DAY = "next_day"
DELIVERY_SCHEDULE_PLUS_2 = "plus_2"
DELIVERY_SCHEDULE_PLUS_3 = "plus_3"
DELIVERY_SCHEDULE_TIER_CHOICES = [
    (DELIVERY_SCHEDULE_ALL_DAY, _("All day")),
    (DELIVERY_SCHEDULE_EXPRESS, _("Within 1.5 hours")),
    (DELIVERY_SCHEDULE_SAME_DAY, _("Same day or later")),
    (DELIVERY_SCHEDULE_NEXT_DAY, _("Next day or later")),
    (DELIVERY_SCHEDULE_PLUS_2, _("Two days or later")),
    (DELIVERY_SCHEDULE_PLUS_3, _("Three days or later")),
]


class Category(models.Model):
    name = models.CharField(max_length=120, verbose_name=_("Name"))
    slug = models.SlugField(max_length=140, unique=True, verbose_name=_("Slug"))
    page_slug = models.SlugField(max_length=140, blank=True, verbose_name=_("Page slug"))
    page_heading = models.CharField(max_length=200, blank=True, verbose_name=_("Page heading"))
    page_description = models.TextField(blank=True, verbose_name=_("Page description"))
    seo_title = models.CharField(max_length=200, blank=True, verbose_name=_("SEO title"))
    seo_description = models.TextField(blank=True, verbose_name=_("SEO description"))
    image = models.ImageField(upload_to="categories/", blank=True, verbose_name=_("Image"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    is_active = models.BooleanField(default=True, verbose_name=_("Is active"))
    delivery_schedule_tier = models.CharField(
        max_length=20,
        choices=DELIVERY_SCHEDULE_TIER_CHOICES,
        default=DELIVERY_SCHEDULE_SAME_DAY,
        verbose_name=_("Delivery schedule tier"),
    )
    flowwow_sub_category_id = models.IntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow subcategory"),
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        ordering = ["position", "name"]
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")
        constraints = [
            models.UniqueConstraint(
                fields=["page_slug_en"],
                condition=~models.Q(page_slug_en=""),
                name="uniq_category_page_slug_en",
            ),
            models.UniqueConstraint(
                fields=["page_slug_ka"],
                condition=~models.Q(page_slug_ka=""),
                name="uniq_category_page_slug_ka",
            ),
            models.UniqueConstraint(
                fields=["page_slug_ru"],
                condition=~models.Q(page_slug_ru=""),
                name="uniq_category_page_slug_ru",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        page_slugs = {
            slug
            for slug in (self.page_slug_en, self.page_slug_ka, self.page_slug_ru)
            if slug
        }
        if not page_slugs:
            return
        conflicts = Category.objects.exclude(pk=self.pk).filter(
            models.Q(page_slug_en__in=page_slugs)
            | models.Q(page_slug_ka__in=page_slugs)
            | models.Q(page_slug_ru__in=page_slugs)
        )
        if conflicts.exists():
            raise ValidationError(_("Page slugs must be unique across all languages."))
        landing_conflicts = CategoryLanding.objects.filter(
            models.Q(page_slug_en__in=page_slugs)
            | models.Q(page_slug_ka__in=page_slugs)
            | models.Q(page_slug_ru__in=page_slugs)
        )
        if landing_conflicts.exists():
            raise ValidationError(_("Page slugs must not collide with existing category landings."))


class CategoryLanding(models.Model):
    slug = models.SlugField(max_length=140, unique=True, verbose_name=_("Slug"))
    sources = models.ManyToManyField(
        Category,
        through="CategoryLandingSource",
        related_name="landings",
        verbose_name=_("Sources"),
    )
    page_slug = models.SlugField(max_length=140, blank=True, verbose_name=_("Page slug"))
    page_heading = models.CharField(max_length=200, blank=True, verbose_name=_("Page heading"))
    page_description = models.TextField(blank=True, verbose_name=_("Page description"))
    seo_title = models.CharField(max_length=200, blank=True, verbose_name=_("SEO title"))
    seo_description = models.TextField(blank=True, verbose_name=_("SEO description"))
    image = models.ImageField(upload_to="category_landings/", blank=True, verbose_name=_("Image"))
    is_active = models.BooleanField(default=True, verbose_name=_("Is active"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        ordering = ["slug"]
        verbose_name = _("Category landing")
        verbose_name_plural = _("Category landings")
        constraints = [
            models.UniqueConstraint(
                fields=["page_slug_en"],
                condition=~models.Q(page_slug_en=""),
                name="uniq_category_landing_page_slug_en",
            ),
            models.UniqueConstraint(
                fields=["page_slug_ka"],
                condition=~models.Q(page_slug_ka=""),
                name="uniq_category_landing_page_slug_ka",
            ),
            models.UniqueConstraint(
                fields=["page_slug_ru"],
                condition=~models.Q(page_slug_ru=""),
                name="uniq_category_landing_page_slug_ru",
            ),
        ]

    def __str__(self) -> str:
        return self.slug

    def clean(self) -> None:
        page_slugs = {
            slug
            for slug in (self.page_slug_en, self.page_slug_ka, self.page_slug_ru)
            if slug
        }
        if not page_slugs:
            return
        conflicts = CategoryLanding.objects.exclude(pk=self.pk).filter(
            models.Q(page_slug_en__in=page_slugs)
            | models.Q(page_slug_ka__in=page_slugs)
            | models.Q(page_slug_ru__in=page_slugs)
        )
        if conflicts.exists():
            raise ValidationError(_("Page slugs must be unique across all languages."))
        category_conflicts = Category.objects.filter(
            models.Q(page_slug_en__in=page_slugs)
            | models.Q(page_slug_ka__in=page_slugs)
            | models.Q(page_slug_ru__in=page_slugs)
        )
        if category_conflicts.exists():
            raise ValidationError(_("Page slugs must not collide with existing categories."))


class CategoryLandingSource(models.Model):
    landing = models.ForeignKey(
        CategoryLanding,
        related_name="landing_sources",
        on_delete=models.CASCADE,
        verbose_name=_("Landing"),
    )
    category = models.ForeignKey(
        Category,
        related_name="landing_sources",
        on_delete=models.CASCADE,
        verbose_name=_("Category"),
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("Category landing source")
        verbose_name_plural = _("Category landing sources")
        constraints = [
            models.UniqueConstraint(
                fields=["landing", "category"],
                name="uniq_category_landing_source",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.landing.slug}: {self.category.name}"


class OptionGroup(models.Model):
    SELECTION_SINGLE = "single"
    SELECTION_MULTI = "multi"
    SELECTION_CHOICES = [
        (SELECTION_SINGLE, _("Single")),
        (SELECTION_MULTI, _("Multi")),
    ]
    FLOWWOW_ROLE_NONE = "none"
    FLOWWOW_ROLE_WEIGHT = "weight"
    FLOWWOW_ROLE_FILLING = "filling"
    FLOWWOW_ROLE_CHOICES = [
        (FLOWWOW_ROLE_NONE, _("None")),
        (FLOWWOW_ROLE_WEIGHT, _("Weight")),
        (FLOWWOW_ROLE_FILLING, _("Filling")),
    ]

    name = models.CharField(max_length=120, verbose_name=_("Name"))
    slug = models.SlugField(max_length=140, unique=True, verbose_name=_("Slug"))
    selection_type = models.CharField(
        max_length=10,
        choices=SELECTION_CHOICES,
        default=SELECTION_SINGLE,
        verbose_name=_("Selection type"),
    )
    is_required_default = models.BooleanField(default=True, verbose_name=_("Required by default"))
    affects_production = models.BooleanField(default=True, verbose_name=_("Affects production"))
    flowwow_role = models.CharField(
        max_length=10,
        choices=FLOWWOW_ROLE_CHOICES,
        default=FLOWWOW_ROLE_NONE,
        verbose_name=_("Flowwow role"),
    )
    min_selections = models.PositiveIntegerField(default=0, verbose_name=_("Minimum selections"))
    max_selections = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Maximum selections"),
    )

    class Meta:
        ordering = ["name"]
        verbose_name = _("Option group")
        verbose_name_plural = _("Option groups")

    def __str__(self) -> str:
        return self.name


class Option(models.Model):
    group = models.ForeignKey(
        OptionGroup,
        related_name="options",
        on_delete=models.CASCADE,
        verbose_name=_("Group"),
    )
    name = models.CharField(max_length=120, verbose_name=_("Name"))
    image = models.ImageField(upload_to="options/", blank=True, verbose_name=_("Image"))
    crop_left = models.FloatField(null=True, blank=True, verbose_name=_("Crop left"))
    crop_top = models.FloatField(null=True, blank=True, verbose_name=_("Crop top"))
    crop_size = models.FloatField(null=True, blank=True, verbose_name=_("Crop size"))
    price_delta = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_("Price delta"),
    )
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        verbose_name=_("Weight, kg"),
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    is_active = models.BooleanField(default=True, verbose_name=_("Is active"))
    modifiers = models.ManyToManyField(
        "menu.Modifier",
        blank=True,
        related_name="catalog_options",
        verbose_name=_("Modifiers"),
    )
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="catalog_options",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )

    class Meta:
        ordering = ["position", "name"]
        verbose_name = _("Option")
        verbose_name_plural = _("Options")

    def __str__(self) -> str:
        return f"{self.group.name}: {self.name}"


class Product(models.Model):
    DELIVERY_SCHEDULE_ALL_DAY = DELIVERY_SCHEDULE_ALL_DAY
    DELIVERY_SCHEDULE_EXPRESS = DELIVERY_SCHEDULE_EXPRESS
    DELIVERY_SCHEDULE_SAME_DAY = DELIVERY_SCHEDULE_SAME_DAY
    DELIVERY_SCHEDULE_NEXT_DAY = DELIVERY_SCHEDULE_NEXT_DAY
    DELIVERY_SCHEDULE_PLUS_2 = DELIVERY_SCHEDULE_PLUS_2
    DELIVERY_SCHEDULE_PLUS_3 = DELIVERY_SCHEDULE_PLUS_3
    DELIVERY_SCHEDULE_TIER_CHOICES = DELIVERY_SCHEDULE_TIER_CHOICES

    category = models.ForeignKey(
        Category,
        related_name="products",
        on_delete=models.PROTECT,
        verbose_name=_("Category"),
    )
    name = models.CharField(max_length=200, verbose_name=_("Name"))
    slug = models.SlugField(max_length=220, unique=True, verbose_name=_("Slug"))
    description = models.TextField(blank=True, verbose_name=_("Description"))
    base_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_("Base price"))
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        null=True,
        blank=True,
        verbose_name=_("Weight, kg"),
    )
    delivery_schedule_tier = models.CharField(
        max_length=20,
        choices=DELIVERY_SCHEDULE_TIER_CHOICES,
        null=True,
        blank=True,
        verbose_name=_("Delivery schedule tier"),
    )
    tech_card = models.ForeignKey(
        "menu.TechCard",
        related_name="products",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Tech card"),
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    is_active = models.BooleanField(default=True, verbose_name=_("Is active"))
    flowwow_publish = models.BooleanField(default=False, verbose_name=_("Publish on Flowwow"))
    flowwow_image = models.ImageField(
        upload_to="products/flowwow/",
        blank=True,
        verbose_name=_("Flowwow image"),
    )
    flowwow_production_minutes = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow production time, minutes"),
    )
    flowwow_width_cm = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow width, cm"),
    )
    flowwow_height_cm = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow height, cm"),
    )
    flowwow_excluded_ingredients = models.ManyToManyField(
        "menu.Ingredient",
        blank=True,
        related_name="+",
        verbose_name=_("Flowwow excluded ingredients"),
    )
    flowwow_stock = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow stock"),
    )
    flowwow_min_order = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow minimum order"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created at"))

    option_groups = models.ManyToManyField(
        OptionGroup,
        through="ProductOptionGroup",
        related_name="products",
        verbose_name=_("Option groups"),
    )

    class Meta:
        ordering = ["position", "-created_at"]
        verbose_name = _("Product")
        verbose_name_plural = _("Products")

    def __str__(self) -> str:
        return self.name

    @property
    def effective_delivery_schedule_tier(self) -> str:
        if self.delivery_schedule_tier is None:
            return self.category.delivery_schedule_tier
        return self.delivery_schedule_tier


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        related_name="images",
        on_delete=models.CASCADE,
        verbose_name=_("Product"),
    )
    image = models.ImageField(upload_to="products/", verbose_name=_("Image"))
    alt = models.CharField(max_length=200, blank=True, verbose_name=_("Alt text"))
    crop_left = models.FloatField(null=True, blank=True, verbose_name=_("Crop left"))
    crop_top = models.FloatField(null=True, blank=True, verbose_name=_("Crop top"))
    crop_size = models.FloatField(null=True, blank=True, verbose_name=_("Crop size"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("Product image")
        verbose_name_plural = _("Product images")

    def __str__(self) -> str:
        return f"{self.product.name} image #{self.pk}"


class ProductOptionGroup(models.Model):
    product = models.ForeignKey(
        Product,
        related_name="product_option_groups",
        on_delete=models.CASCADE,
        verbose_name=_("Product"),
    )
    option_group = models.ForeignKey(
        OptionGroup,
        related_name="product_links",
        on_delete=models.PROTECT,
        verbose_name=_("Option group"),
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    is_required = models.BooleanField(null=True, blank=True, verbose_name=_("Is required"))

    class Meta:
        ordering = ["position", "id"]
        verbose_name = _("Product option group")
        verbose_name_plural = _("Product option groups")
        constraints = [
            models.UniqueConstraint(fields=["product", "option_group"], name="uniq_product_option_group"),
        ]

    def __str__(self) -> str:
        return f"{self.product.name} - {self.option_group.name}"

    @property
    def effective_is_required(self) -> bool:
        if self.is_required is None:
            return self.option_group.is_required_default
        return self.is_required

    @property
    def effective_min_selections(self) -> int:
        group = self.option_group
        if group.selection_type == OptionGroup.SELECTION_SINGLE:
            return 1 if self.effective_is_required else 0
        if self.effective_is_required and group.min_selections < 1:
            return 1
        return group.min_selections

    @property
    def effective_max_selections(self) -> int | None:
        group = self.option_group
        if group.selection_type == OptionGroup.SELECTION_SINGLE:
            return 1
        return group.max_selections


class FlowwowSettings(models.Model):
    markup_percent = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0"),
        verbose_name=_("Flowwow markup, percent"),
    )

    class Meta:
        verbose_name = _("Flowwow settings")
        verbose_name_plural = _("Flowwow settings")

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
        return "Flowwow settings"


def flowwow_offer_id(product_id: int, option_id: int | None) -> str:
    if option_id is None:
        return f"site-{product_id}"
    return f"site-{product_id}-{option_id}"


class ProductFlowwowListing(models.Model):
    product = models.ForeignKey(
        Product,
        related_name="flowwow_listings",
        on_delete=models.CASCADE,
        verbose_name=_("Product"),
    )
    option = models.ForeignKey(
        Option,
        related_name="flowwow_listings",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_("Option"),
    )
    enabled = models.BooleanField(default=False, verbose_name=_("Enabled"))
    offer_id = models.CharField(max_length=50, unique=True, verbose_name=_("Offer id"))
    flowwow_product_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name=_("Flowwow product id"),
    )
    last_error = models.TextField(blank=True, default="", verbose_name=_("Last error"))
    synced_at = models.DateTimeField(null=True, blank=True, verbose_name=_("Synced at"))

    class Meta:
        verbose_name = _("Flowwow listing")
        verbose_name_plural = _("Flowwow listings")
        constraints = [
            models.UniqueConstraint(
                fields=["product", "option"],
                name="uniq_catalog_flowwow_listing_option",
            ),
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(option__isnull=True),
                name="uniq_catalog_flowwow_listing_base",
            ),
        ]

    def __str__(self) -> str:
        return self.offer_id
