from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from PIL import Image, ImageOps
from pathlib import Path

from django.conf import settings
from rest_framework import serializers

from catalog.crop import crop_tuple
from catalog.flowwow import flowwow_ingredients
from catalog.models import (
    Category,
    CategoryLanding,
    CategoryLandingSource,
    FlowwowSettings,
    Option,
    OptionGroup,
    Product,
    ProductFlowwowListing,
    ProductImage,
    ProductOptionGroup,
    flowwow_offer_id,
)
from catalog.auto_translate import KIND_FIELDS, LANGUAGES, schedule_translation
from catalog.responsive_urls import detail_image, list_primary_image
from catalog.serializers import landing_source_categories
from crm.models import FlowwowSubcategory
from menu.models import Ingredient, Modifier, ModifierGroup, TechCard


def public_base_url(context: dict) -> str:
    return context["request"].build_absolute_uri("/").rstrip("/")


def image_dimensions(rel: str) -> tuple[int, int]:
    path = Path(settings.MEDIA_ROOT) / rel
    im = ImageOps.exif_transpose(Image.open(path))
    return im.size


def cropped_image_payload(
    context: dict,
    rel: str,
    crop_left: float | None,
    crop_top: float | None,
    crop_size: float | None,
) -> dict:
    base = public_base_url(context)
    crop = crop_tuple(crop_left, crop_top, crop_size)
    width, height = image_dimensions(rel)
    return {
        "original": detail_image(rel, base, None),
        "cropped": detail_image(rel, base, crop),
        "width": width,
        "height": height,
        "crop_left": crop_left,
        "crop_top": crop_top,
        "crop_size": crop_size,
    }


def category_image_payload(context: dict, obj: Category | CategoryLanding) -> dict | None:
    name = obj.image.name if obj.image else ""
    if not name and isinstance(obj, CategoryLanding):
        for category in landing_source_categories(obj, False):
            if category.image.name:
                name = category.image.name
                break
    if not name:
        return None
    base = public_base_url(context)
    return {"preview": list_primary_image(name, base, None)}


def run_model_clean(instance, exclude: list[str]) -> None:
    try:
        instance.full_clean(exclude=exclude)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.message_dict) from exc


def require_filled(attrs: dict, field: str, message: str) -> None:
    if not any((attrs.get(f"{field}_{code}") or "").strip() for code in LANGUAGES):
        raise serializers.ValidationError(message)


class SiteCategorySerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ka",
            "name_ru",
            "page_slug_en",
            "page_slug_ka",
            "page_slug_ru",
            "page_heading_en",
            "page_heading_ka",
            "page_heading_ru",
            "page_description_en",
            "page_description_ka",
            "page_description_ru",
            "seo_title_en",
            "seo_title_ka",
            "seo_title_ru",
            "seo_description_en",
            "seo_description_ka",
            "seo_description_ru",
            "image",
            "position",
            "is_active",
            "delivery_schedule_tier",
            "flowwow_sub_category_id",
            "updated_at",
        ]

    def get_image(self, obj: Category):
        return category_image_payload(self.context, obj)

    def validate(self, attrs):
        require_filled(attrs, "name", "Name is required in at least one language.")
        self._validate_subcategory(attrs)
        return attrs

    def _validate_subcategory(self, attrs: dict) -> None:
        if "flowwow_sub_category_id" not in attrs:
            return
        sub_category_id = attrs["flowwow_sub_category_id"]
        if (
            sub_category_id is not None
            and not FlowwowSubcategory.objects.filter(sub_category_id=sub_category_id).exists()
        ):
            raise serializers.ValidationError("Unknown Flowwow subcategory.")
        if self.instance is None or sub_category_id == self.instance.flowwow_sub_category_id:
            return
        if ProductFlowwowListing.objects.filter(
            product__category=self.instance,
            flowwow_product_id__isnull=False,
        ).exists():
            raise serializers.ValidationError("Flowwow subcategory cannot be changed after a card is created.")

    def create(self, validated_data):
        instance = Category(**validated_data)
        run_model_clean(instance, ["name"])
        instance.save()
        schedule_translation([instance])
        return instance

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        run_model_clean(instance, ["name"])
        instance.save()
        schedule_translation([instance])
        return instance


class SiteCategoryLandingSerializer(serializers.ModelSerializer):
    sources = serializers.SerializerMethodField()
    source_names = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()

    class Meta:
        model = CategoryLanding
        fields = [
            "id",
            "slug",
            "sources",
            "source_names",
            "page_slug_en",
            "page_slug_ka",
            "page_slug_ru",
            "page_heading_en",
            "page_heading_ka",
            "page_heading_ru",
            "page_description_en",
            "page_description_ka",
            "page_description_ru",
            "seo_title_en",
            "seo_title_ka",
            "seo_title_ru",
            "seo_description_en",
            "seo_description_ka",
            "seo_description_ru",
            "image",
            "is_active",
            "updated_at",
        ]

    def get_sources(self, obj: CategoryLanding) -> list[int]:
        return [category.pk for category in landing_source_categories(obj, False)]

    def get_source_names(self, obj: CategoryLanding) -> list[str]:
        return [category.name for category in landing_source_categories(obj, False)]

    def get_image(self, obj: CategoryLanding):
        return category_image_payload(self.context, obj)

    def validate(self, attrs):
        require_filled(attrs, "page_slug", "Page slug is required in at least one language.")
        source_ids = self.initial_data["sources"]
        if not isinstance(source_ids, list) or len(source_ids) == 0:
            raise serializers.ValidationError("Landing sources are required.")
        if any(not isinstance(category_id, int) for category_id in source_ids):
            raise serializers.ValidationError("Landing sources must be category ids.")
        if len(source_ids) != len(set(source_ids)):
            raise serializers.ValidationError("Landing sources must be unique.")
        found = set(Category.objects.filter(pk__in=source_ids).values_list("pk", flat=True))
        if found != set(source_ids):
            raise serializers.ValidationError("Unknown landing source.")
        attrs["sources"] = source_ids
        return attrs

    def create(self, validated_data):
        source_ids = validated_data.pop("sources")
        instance = CategoryLanding(**validated_data)
        run_model_clean(instance, [])
        instance.save()
        self._set_sources(instance, source_ids)
        schedule_translation([instance])
        return instance

    def update(self, instance, validated_data):
        source_ids = validated_data.pop("sources")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        run_model_clean(instance, [])
        instance.save()
        self._set_sources(instance, source_ids)
        schedule_translation([instance])
        return instance

    def _set_sources(self, instance: CategoryLanding, source_ids: list[int]) -> None:
        instance.landing_sources.all().delete()
        CategoryLandingSource.objects.bulk_create(
            [
                CategoryLandingSource(landing=instance, category_id=category_id, position=position)
                for position, category_id in enumerate(source_ids)
            ]
        )


class SiteOptionInputSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False, allow_null=True)
    name_en = serializers.CharField(max_length=120, allow_blank=True)
    name_ka = serializers.CharField(max_length=120, allow_blank=True)
    name_ru = serializers.CharField(max_length=120, allow_blank=True)
    price_delta = serializers.DecimalField(max_digits=10, decimal_places=2)
    weight_kg = serializers.DecimalField(
        max_digits=6, decimal_places=3, required=False, allow_null=True
    )
    tech_card = serializers.PrimaryKeyRelatedField(queryset=TechCard.objects.all(), allow_null=True)
    position = serializers.IntegerField(min_value=0)
    is_active = serializers.BooleanField()
    crop_left = serializers.FloatField(required=False, allow_null=True)
    crop_top = serializers.FloatField(required=False, allow_null=True)
    crop_size = serializers.FloatField(required=False, allow_null=True)
    modifiers = serializers.PrimaryKeyRelatedField(
        queryset=Modifier.objects.select_related("group"), many=True
    )

    def validate(self, attrs):
        seen_groups: set[int] = set()
        for modifier in attrs["modifiers"]:
            group = modifier.group
            if group.selection_type != ModifierGroup.SELECTION_SINGLE:
                continue
            if group.pk in seen_groups:
                raise serializers.ValidationError(
                    f"Only one modifier can be selected in group {group.name}."
                )
            seen_groups.add(group.pk)
        return attrs


class SiteOptionGroupSerializer(serializers.ModelSerializer):
    options = SiteOptionInputSerializer(many=True, write_only=True)

    class Meta:
        model = OptionGroup
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ka",
            "name_ru",
            "selection_type",
            "is_required_default",
            "affects_production",
            "flowwow_role",
            "min_selections",
            "max_selections",
            "options",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        rows = []
        for option in instance.options.all():
            row = {
                "id": option.pk,
                "name_en": option.name_en,
                "name_ka": option.name_ka,
                "name_ru": option.name_ru,
                "price_delta": str(option.price_delta),
                "weight_kg": str(option.weight_kg) if option.weight_kg is not None else None,
                "tech_card": option.tech_card_id,
                "position": option.position,
                "is_active": option.is_active,
                "crop_left": option.crop_left,
                "crop_top": option.crop_top,
                "crop_size": option.crop_size,
                "modifiers": [modifier.pk for modifier in option.modifiers.all()],
                "image": None,
            }
            if option.image.name:
                row["image"] = cropped_image_payload(
                    self.context,
                    option.image.name,
                    option.crop_left,
                    option.crop_top,
                    option.crop_size,
                )
            rows.append(row)
        data["options"] = rows
        return data

    def validate(self, attrs):
        max_selections = attrs.get("max_selections")
        min_selections = attrs["min_selections"]
        if max_selections is not None and max_selections < min_selections:
            raise serializers.ValidationError("Maximum must not be less than minimum.")
        options = attrs["options"]
        existing_ids = set()
        if self.instance is not None:
            existing_ids = set(self.instance.options.values_list("id", flat=True))
        for row in options:
            if row.get("id") is not None and row["id"] not in existing_ids:
                raise serializers.ValidationError("Unknown option id.")
            require_filled(row, "name", "Name is required in at least one language.")
        require_filled(attrs, "name", "Name is required in at least one language.")
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        options = validated_data.pop("options")
        instance = OptionGroup.objects.create(**validated_data)
        self._save_options(instance, options)
        saved = OptionGroup.objects.prefetch_related("options__modifiers").get(pk=instance.pk)
        schedule_translation([saved, *saved.options.all()])
        return saved

    @transaction.atomic
    def update(self, instance, validated_data):
        options = validated_data.pop("options")
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        self._save_options(instance, options)
        saved = OptionGroup.objects.prefetch_related("options__modifiers").get(pk=instance.pk)
        schedule_translation([saved, *saved.options.all()])
        return saved

    def _save_options(self, instance: OptionGroup, options: list[dict]) -> None:
        kept = {row["id"] for row in options if row.get("id") is not None}
        instance.options.exclude(pk__in=kept).delete()
        for row in options:
            option_id = row.get("id")
            modifiers = row["modifiers"]
            payload = {
                "name_en": row["name_en"],
                "name_ka": row["name_ka"],
                "name_ru": row["name_ru"],
                "price_delta": row["price_delta"],
                "weight_kg": row.get("weight_kg"),
                "tech_card": row["tech_card"],
                "position": row["position"],
                "is_active": row["is_active"],
                "crop_left": row.get("crop_left"),
                "crop_top": row.get("crop_top"),
                "crop_size": row.get("crop_size"),
            }
            if option_id is None:
                option = Option.objects.create(group=instance, **payload)
            else:
                Option.objects.filter(pk=option_id, group=instance).update(**payload)
                option = Option.objects.get(pk=option_id, group=instance)
            option.modifiers.set(modifiers)


class SiteProductImageSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = [
            "id",
            "position",
            "alt_en",
            "alt_ka",
            "alt_ru",
            "crop_left",
            "crop_top",
            "crop_size",
            "image",
        ]

    def get_image(self, obj: ProductImage):
        return cropped_image_payload(
            self.context,
            obj.image.name,
            obj.crop_left,
            obj.crop_top,
            obj.crop_size,
        )


class SiteProductOptionGroupInputSerializer(serializers.Serializer):
    option_group = serializers.IntegerField()
    position = serializers.IntegerField(min_value=0)
    is_required = serializers.BooleanField(required=False, allow_null=True)


class SiteProductListSerializer(serializers.ModelSerializer):
    base_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    category_name = serializers.CharField(source="category.name", read_only=True)
    primary_image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ka",
            "name_ru",
            "base_price",
            "category",
            "category_name",
            "position",
            "is_active",
            "primary_image",
        ]

    def get_primary_image(self, obj: Product):
        first = obj.images.order_by("position", "id").first()
        if first is None:
            return None
        base = public_base_url(self.context)
        crop = crop_tuple(first.crop_left, first.crop_top, first.crop_size)
        return list_primary_image(first.image.name, base, crop)


class SiteProductFlowwowListingSerializer(serializers.Serializer):
    option = serializers.IntegerField(source="option_id", allow_null=True)
    enabled = serializers.BooleanField()
    offer_id = serializers.CharField(read_only=True)
    flowwow_product_id = serializers.IntegerField(read_only=True, allow_null=True)
    last_error = serializers.CharField(read_only=True)
    synced_at = serializers.DateTimeField(read_only=True, allow_null=True)


class SiteFlowwowSubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = FlowwowSubcategory
        fields = ["sub_category_id", "category_id", "category_name", "name"]


class SiteProductSerializer(serializers.ModelSerializer):
    base_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    option_groups = SiteProductOptionGroupInputSerializer(many=True, write_only=True, required=False)
    images = SiteProductImageSerializer(many=True, read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    tech_card_name = serializers.CharField(source="tech_card.name", read_only=True, allow_null=True)
    flowwow_image = serializers.SerializerMethodField()
    flowwow_listings = SiteProductFlowwowListingSerializer(many=True, required=False)
    flowwow_excluded_ingredients = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Ingredient.objects.all(),
        required=False,
    )
    flowwow_ingredients = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ka",
            "name_ru",
            "description_en",
            "description_ka",
            "description_ru",
            "base_price",
            "weight_kg",
            "category",
            "category_name",
            "delivery_schedule_tier",
            "tech_card",
            "tech_card_name",
            "position",
            "is_active",
            "flowwow_publish",
            "flowwow_image",
            "flowwow_production_minutes",
            "flowwow_width_cm",
            "flowwow_height_cm",
            "flowwow_excluded_ingredients",
            "flowwow_ingredients",
            "flowwow_stock",
            "flowwow_min_order",
            "flowwow_listings",
            "created_at",
            "option_groups",
            "images",
        ]

    def get_flowwow_ingredients(self, obj: Product) -> list[dict]:
        group_ids = [link.option_group_id for link in obj.product_option_groups.all()]
        return [
            {"id": row.pk, "name": row.name}
            for row in flowwow_ingredients(obj.tech_card, group_ids)
        ]

    def get_flowwow_image(self, obj: Product) -> str | None:
        if not obj.flowwow_image:
            return None
        return f"{public_base_url(self.context)}/{settings.MEDIA_URL}{obj.flowwow_image.name}"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        links = instance.product_option_groups.select_related("option_group").order_by(
            "position", "id"
        )
        data["option_groups"] = [
            {
                "option_group": link.option_group_id,
                "option_group_name": link.option_group.name,
                "position": link.position,
                "is_required": link.is_required,
            }
            for link in links
        ]
        return data

    def validate(self, attrs):
        require_filled(attrs, "name", "Name is required in at least one language.")
        self._validate_category_subcategory(attrs)
        self._validate_listings(attrs)
        if attrs.get("flowwow_publish"):
            self._validate_flowwow_required(attrs)
        return attrs

    def _validate_category_subcategory(self, attrs: dict) -> None:
        if self.instance is None or "category" not in attrs:
            return
        if not self.instance.flowwow_listings.filter(flowwow_product_id__isnull=False).exists():
            return
        if attrs["category"].flowwow_sub_category_id != self.instance.category.flowwow_sub_category_id:
            raise serializers.ValidationError("Flowwow subcategory cannot be changed after a card is created.")

    def _weight_option_ids(self, attrs: dict) -> set[int]:
        if "option_groups" in attrs:
            group_ids = [row["option_group"] for row in attrs["option_groups"]]
        elif self.instance is not None:
            group_ids = list(
                self.instance.product_option_groups.values_list("option_group_id", flat=True)
            )
        else:
            group_ids = []
        return set(
            Option.objects.filter(
                group_id__in=group_ids,
                group__flowwow_role=OptionGroup.FLOWWOW_ROLE_WEIGHT,
                is_active=True,
            ).values_list("pk", flat=True)
        )

    def _listing_rows(self, attrs: dict) -> list[dict]:
        if "flowwow_listings" in attrs:
            return attrs["flowwow_listings"]
        if self.instance is None:
            return []
        return [
            {"option_id": row.option_id, "enabled": row.enabled}
            for row in self.instance.flowwow_listings.all()
        ]

    def _validate_listings(self, attrs: dict) -> None:
        if "flowwow_listings" not in attrs:
            return
        option_ids = self._weight_option_ids(attrs)
        for row in attrs["flowwow_listings"]:
            option_id = row["option_id"]
            if option_ids:
                if option_id not in option_ids:
                    raise serializers.ValidationError("Unknown Flowwow weight option.")
                continue
            if option_id is not None:
                raise serializers.ValidationError("Unknown Flowwow weight option.")

    def _flowwow_composition_names(self, attrs: dict) -> list[str]:
        if "tech_card" in attrs:
            tech_card = attrs["tech_card"]
        elif self.instance is not None:
            tech_card = self.instance.tech_card
        else:
            tech_card = None
        if "option_groups" in attrs:
            group_ids = [row["option_group"] for row in attrs["option_groups"]]
        elif self.instance is not None:
            group_ids = list(
                self.instance.product_option_groups.values_list("option_group_id", flat=True)
            )
        else:
            group_ids = []
        if "flowwow_excluded_ingredients" in attrs:
            excluded = {row.pk for row in attrs["flowwow_excluded_ingredients"]}
        elif self.instance is not None:
            excluded = set(self.instance.flowwow_excluded_ingredients.values_list("pk", flat=True))
        else:
            excluded = set()
        return [
            row.name
            for row in flowwow_ingredients(tech_card, group_ids)
            if row.pk not in excluded
        ]

    def _flowwow_category(self, attrs: dict) -> Category | None:
        if "category" in attrs:
            return attrs["category"]
        if self.instance is not None:
            return self.instance.category
        return None

    def _validate_flowwow_required(self, attrs: dict) -> None:
        description = (attrs.get("description_ru") or "").strip()
        category = self._flowwow_category(attrs)
        if category is None or category.flowwow_sub_category_id is None:
            raise serializers.ValidationError("Flowwow subcategory is required.")
        production_minutes = attrs.get("flowwow_production_minutes")
        stock = attrs.get("flowwow_stock")
        if (production_minutes is None) == (stock is None):
            raise serializers.ValidationError("Fill exactly one of Flowwow production time or Flowwow stock.")
        if stock is not None and stock < 1:
            raise serializers.ValidationError("Flowwow stock must be at least 1.")
        if attrs.get("flowwow_width_cm") is None or attrs["flowwow_width_cm"] < 1:
            raise serializers.ValidationError("Flowwow width is required.")
        if attrs.get("flowwow_height_cm") is None or attrs["flowwow_height_cm"] < 1:
            raise serializers.ValidationError("Flowwow height is required.")
        if not self._flowwow_composition_names(attrs):
            raise serializers.ValidationError("Flowwow composition is required.")
        min_order = attrs.get("flowwow_min_order")
        if min_order is None or min_order < 1 or min_order > 15:
            raise serializers.ValidationError("Flowwow minimum order must be from 1 to 15.")
        if not description:
            raise serializers.ValidationError("Russian description is required for Flowwow.")
        option_ids = self._weight_option_ids(attrs)
        enabled = [row for row in self._listing_rows(attrs) if row["enabled"]]
        if not enabled:
            raise serializers.ValidationError("Select at least one Flowwow card.")
        for row in enabled:
            option_id = row["option_id"]
            if option_id is None:
                weight = attrs.get("weight_kg")
                if weight is None and self.instance is not None and "weight_kg" not in attrs:
                    weight = self.instance.weight_kg
            else:
                weight = Option.objects.get(pk=option_id).weight_kg
            if weight is None:
                raise serializers.ValidationError("Flowwow listing weight is required.")
            if option_ids and option_id not in option_ids:
                raise serializers.ValidationError("Unknown Flowwow weight option.")

    @transaction.atomic
    def create(self, validated_data):
        option_groups = validated_data.pop("option_groups", [])
        listings = validated_data.pop("flowwow_listings", [])
        excluded = validated_data.pop("flowwow_excluded_ingredients", [])
        instance = Product.objects.create(**validated_data)
        instance.flowwow_excluded_ingredients.set(excluded)
        self._save_option_groups(instance, option_groups)
        self._save_listings(instance, listings)
        schedule_translation([instance, *instance.images.all()])
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        option_groups = validated_data.pop("option_groups", [])
        listings = validated_data.pop("flowwow_listings", None)
        excluded = validated_data.pop("flowwow_excluded_ingredients", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if excluded is not None:
            instance.flowwow_excluded_ingredients.set(excluded)
        self._save_option_groups(instance, option_groups)
        if listings is not None:
            self._save_listings(instance, listings)
        schedule_translation([instance, *instance.images.all()])
        return instance

    def _save_option_groups(self, product: Product, rows: list[dict]) -> None:
        product.product_option_groups.all().delete()
        for row in rows:
            ProductOptionGroup.objects.create(
                product=product,
                option_group_id=row["option_group"],
                position=row["position"],
                is_required=row.get("is_required"),
            )

    def _save_listings(self, product: Product, rows: list[dict]) -> None:
        for row in rows:
            option_id = row["option_id"]
            listing = ProductFlowwowListing.objects.filter(product=product, option_id=option_id).first()
            if listing is None:
                ProductFlowwowListing.objects.create(
                    product=product,
                    option_id=option_id,
                    enabled=row["enabled"],
                    offer_id=flowwow_offer_id(product.pk, option_id),
                )
                continue
            listing.enabled = row["enabled"]
            listing.save(update_fields=["enabled"])


class SiteFlowwowSettingsSerializer(serializers.ModelSerializer):
    markup_percent = serializers.DecimalField(
        max_digits=6,
        decimal_places=2,
        min_value=Decimal("0"),
    )

    class Meta:
        model = FlowwowSettings
        fields = ["markup_percent"]


class SiteProductImageUploadSerializer(serializers.Serializer):
    image = serializers.ImageField()
    alt_en = serializers.CharField(max_length=200, required=False, allow_blank=True)
    alt_ka = serializers.CharField(max_length=200, required=False, allow_blank=True)
    alt_ru = serializers.CharField(max_length=200, required=False, allow_blank=True)
    crop_left = serializers.FloatField(required=False, allow_null=True)
    crop_top = serializers.FloatField(required=False, allow_null=True)
    crop_size = serializers.FloatField(required=False, allow_null=True)


class SiteProductImagePatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = [
            "position",
            "alt_en",
            "alt_ka",
            "alt_ru",
            "crop_left",
            "crop_top",
            "crop_size",
        ]


class SiteImageUploadSerializer(serializers.Serializer):
    image = serializers.ImageField()


class SiteProductImageReorderSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class SiteTranslationItemSerializer(serializers.Serializer):
    key = serializers.CharField()
    kind = serializers.ChoiceField(choices=list(KIND_FIELDS))
    id = serializers.IntegerField(allow_null=True)
    fields = serializers.DictField(
        child=serializers.CharField(allow_blank=True, trim_whitespace=False)
    )

    def validate(self, attrs):
        unknown = set(attrs["fields"]) - set(KIND_FIELDS[attrs["kind"]])
        if unknown:
            raise serializers.ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        if not any(value.strip() for value in attrs["fields"].values()):
            raise serializers.ValidationError("Nothing to translate.")
        return attrs


class SiteTranslationRequestSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=LANGUAGES)
    items = SiteTranslationItemSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        keys = [item["key"] for item in attrs["items"]]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("Translation item keys must be unique.")
        return attrs


class SiteModifierChoiceSerializer(serializers.ModelSerializer):
    group_name = serializers.CharField(source="group.name", read_only=True)
    group_selection_type = serializers.CharField(source="group.selection_type", read_only=True)

    class Meta:
        model = Modifier
        fields = ["id", "name", "group_name", "group_selection_type", "is_active"]


class SiteTechCardChoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = TechCard
        fields = ["id", "name"]
