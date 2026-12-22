from django.contrib import admin

from menu.models import (
    Ingredient,
    IngredientCategory,
    Modifier,
    ModifierGroup,
    SemiProduct,
    SemiProductCategory,
    SemiProductImage,
    SemiProductLine,
    TechCard,
    TechCardCategory,
    TechCardDraft,
    TechCardImage,
    TechCardLine,
    TechCardModifierGroup,
    TechCardModifierLine,
    TechCardSection,
)


@admin.register(IngredientCategory)
class IngredientCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "position"]
    list_editable = ["position"]
    search_fields = ["name"]


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "category",
        "unit",
        "avg_cost",
        "cost_quantity",
        "sale_price",
        "is_active",
        "in_inventory_blank",
    ]
    list_filter = ["category", "unit", "is_active", "in_inventory_blank"]
    search_fields = ["name"]


@admin.register(SemiProductCategory)
class SemiProductCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "position"]
    list_editable = ["position"]
    search_fields = ["name"]


class SemiProductImageInline(admin.TabularInline):
    model = SemiProductImage
    extra = 0
    fields = ["image", "position"]


class SemiProductLineInline(admin.TabularInline):
    model = SemiProductLine
    fk_name = "parent"
    extra = 1
    fields = ["ingredient", "semi_product", "quantity", "quantity_unit", "loss_quantity", "position"]
    autocomplete_fields = ["ingredient", "semi_product"]


@admin.register(SemiProduct)
class SemiProductAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "unit", "yield_quantity", "is_produced", "avg_cost", "is_active"]
    list_filter = ["category", "is_produced", "is_active"]
    search_fields = ["name"]
    readonly_fields = ["avg_cost"]
    inlines = [SemiProductImageInline, SemiProductLineInline]


class ModifierInline(admin.TabularInline):
    model = Modifier
    extra = 1
    fields = ["name", "default_modifier", "position", "is_active"]


@admin.register(ModifierGroup)
class ModifierGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "selection_type", "is_required", "is_global", "has_quantity", "min_selections", "max_selections", "priority", "position"]
    list_filter = ["is_global", "is_required", "selection_type"]
    filter_horizontal = ["categories"]
    search_fields = ["name"]
    inlines = [ModifierInline]


@admin.register(Modifier)
class ModifierAdmin(admin.ModelAdmin):
    list_display = ["name", "group", "is_active"]
    list_filter = ["group", "is_active"]
    search_fields = ["name", "group__name"]


class TechCardImageInline(admin.TabularInline):
    model = TechCardImage
    extra = 0
    fields = ["image", "position"]


class TechCardSectionInline(admin.TabularInline):
    model = TechCardSection
    extra = 0
    fields = ["name", "method", "position"]


class TechCardLineInline(admin.TabularInline):
    model = TechCardLine
    fk_name = "tech_card"
    extra = 1
    fields = ["section", "ingredient", "semi_product", "nested_tech_card", "nested_section", "quantity", "quantity_unit", "loss_quantity", "position"]
    autocomplete_fields = ["ingredient", "semi_product", "nested_tech_card"]


class TechCardModifierGroupInline(admin.TabularInline):
    model = TechCardModifierGroup
    extra = 1
    fields = ["group", "is_required", "position"]


class TechCardModifierLineInline(admin.TabularInline):
    model = TechCardModifierLine
    fk_name = "tech_card"
    extra = 1
    fields = ["modifier", "ingredient", "semi_product", "nested_tech_card", "quantity", "quantity_unit", "loss_quantity", "scales_by_weight", "position"]
    autocomplete_fields = ["modifier", "ingredient", "semi_product", "nested_tech_card"]


@admin.register(TechCardCategory)
class TechCardCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "position", "review_kind"]
    list_editable = ["position", "review_kind"]
    search_fields = ["name"]


@admin.register(TechCardDraft)
class TechCardDraftAdmin(admin.ModelAdmin):
    list_display = ["name", "tech_card", "updated_by", "client_updated_at"]
    search_fields = ["name"]


@admin.register(TechCard)
class TechCardAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "kind", "basis_weight_kg", "basis_quantity", "sale_price", "is_active", "created_at"]
    list_filter = ["category", "kind", "is_active"]
    search_fields = ["name"]
    inlines = [
        TechCardImageInline,
        TechCardSectionInline,
        TechCardLineInline,
        TechCardModifierGroupInline,
        TechCardModifierLineInline,
    ]
