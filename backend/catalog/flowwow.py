from decimal import ROUND_CEILING, Decimal

from catalog.models import Option, OptionGroup, Product
from menu.models import Ingredient, SemiProduct, TechCard
from menu.recipes import tech_card_modifier_lines


def flowwow_price(price: Decimal, markup_percent: Decimal) -> Decimal:
    marked = price * (Decimal("100") + markup_percent) / Decimal("100")
    return marked.to_integral_value(rounding=ROUND_CEILING)


def flowwow_ingredients(tech_card: TechCard | None, option_group_ids: list[int]) -> list[Ingredient]:
    cards: list[TechCard] = []
    seen_cards: set[int] = set()
    if tech_card is not None:
        cards.append(tech_card)
        seen_cards.add(tech_card.pk)
    for option in Option.objects.filter(
        group_id__in=option_group_ids,
        group__flowwow_role=OptionGroup.FLOWWOW_ROLE_WEIGHT,
        is_active=True,
        tech_card__isnull=False,
    ).select_related("tech_card"):
        if option.tech_card_id not in seen_cards:
            cards.append(option.tech_card)
            seen_cards.add(option.tech_card_id)
    filling_modifier_ids = {
        modifier_id
        for modifier_id in Option.objects.filter(
            group_id__in=option_group_ids,
            group__flowwow_role=OptionGroup.FLOWWOW_ROLE_FILLING,
            is_active=True,
        ).values_list("modifiers__id", flat=True)
        if modifier_id is not None
    }
    found: list[Ingredient] = []
    seen_ingredients: set[int] = set()

    def add(ingredient: Ingredient) -> None:
        if ingredient.pk in seen_ingredients:
            return
        seen_ingredients.add(ingredient.pk)
        found.append(ingredient)

    def walk_semi(semi: SemiProduct, path: set[int]) -> None:
        if semi.pk in path:
            return
        nested = path | {semi.pk}
        for line in semi.lines.select_related("ingredient", "semi_product"):
            if line.ingredient_id is not None:
                add(line.ingredient)
            elif line.semi_product_id is not None:
                walk_semi(line.semi_product, nested)

    def walk_lines(lines, card_path: set[int]) -> None:
        for line in lines:
            if line.ingredient_id is not None:
                add(line.ingredient)
            elif line.semi_product_id is not None:
                walk_semi(line.semi_product, set())
            elif line.nested_tech_card_id is not None:
                walk_card(line.nested_tech_card, card_path)
            elif line.nested_section_id is not None:
                walk_lines(
                    line.nested_section.lines.select_related(
                        "ingredient", "semi_product", "nested_tech_card"
                    ),
                    card_path,
                )

    def walk_card(card: TechCard, path: set[int]) -> None:
        if card.pk in path:
            return
        nested = path | {card.pk}
        walk_lines(
            card.lines.select_related(
                "ingredient", "semi_product", "nested_tech_card", "nested_section"
            ),
            nested,
        )

    for card in cards:
        walk_card(card, set())
    for card in cards:
        for line in tech_card_modifier_lines(card):
            if line.modifier_id not in filling_modifier_ids:
                continue
            if line.ingredient_id is not None:
                add(line.ingredient)
            elif line.semi_product_id is not None:
                walk_semi(line.semi_product, set())
            elif line.nested_tech_card_id is not None:
                walk_card(line.nested_tech_card, {card.pk})
    return found


def flowwow_composition(product: Product) -> str:
    group_ids = list(product.product_option_groups.values_list("option_group_id", flat=True))
    excluded = set(product.flowwow_excluded_ingredients.values_list("pk", flat=True))
    names = [
        ingredient.name
        for ingredient in flowwow_ingredients(product.tech_card, group_ids)
        if ingredient.pk not in excluded
    ]
    return ", ".join(names)
