from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Prefetch, Q
from django.utils.translation import gettext as _

from menu.models import (
    UNIT_GRAM,
    UNIT_MILLILITER,
    UNIT_PIECE,
    Ingredient,
    Modifier,
    ModifierGroup,
    SemiProduct,
    TechCard,
    TechCardLine,
    TechCardModifierGroup,
    TechCardModifierLine,
    TechCardSection,
)

Component = Ingredient | SemiProduct
Needs = dict[Component, Decimal]

_ONE = Decimal("1")
_CENT = Decimal("0.01")
_GRAM = Decimal("0.001")

_query_cache: ContextVar[dict | None] = ContextVar("menu_recipe_query_cache", default=None)


@contextmanager
def recipe_query_cache() -> Iterator[None]:
    token = _query_cache.set({})
    try:
        yield
    finally:
        _query_cache.reset(token)


def _cached(key: tuple, load: Callable[[], list]) -> list:
    cache = _query_cache.get()
    if cache is None:
        return load()
    if key not in cache:
        cache[key] = load()
    return cache[key]


def gross_quantity(quantity: Decimal, loss_quantity: Decimal) -> Decimal:
    return quantity + loss_quantity


def component_quantity(component: Component, quantity: Decimal, quantity_unit: str) -> Decimal:
    if quantity_unit == component.unit:
        return quantity
    if quantity_unit == UNIT_GRAM and isinstance(component, Ingredient) and component.unit != UNIT_GRAM:
        if component.grams_per_unit is None:
            raise ValidationError(
                _("Ingredient %(name)s has no grams per unit.") % {"name": component.name}
            )
        return quantity / component.grams_per_unit
    raise ValidationError(
        _("Quantity unit %(quantity_unit)s cannot be converted to %(unit)s for %(name)s.")
        % {"quantity_unit": quantity_unit, "unit": component.unit, "name": component.name}
    )


def line_component_quantity(line) -> Decimal:
    return component_quantity(
        line.component,
        gross_quantity(line.quantity, line.loss_quantity),
        line.quantity_unit,
    )


def _add(needs: Needs, component: Component, quantity: Decimal) -> None:
    needs[component] = needs.get(component, Decimal("0")) + quantity


def _merge(target: Needs, source: Needs) -> None:
    for component, quantity in source.items():
        _add(target, component, quantity)


def _semi_lines(semi_product: SemiProduct):
    return _cached(
        ("semi_lines", semi_product.pk),
        lambda: list(semi_product.lines.select_related("ingredient", "semi_product")),
    )


def _tech_card_lines(tech_card: TechCard):
    return _cached(
        ("tech_card_lines", tech_card.pk),
        lambda: list(
            tech_card.lines.select_related("ingredient", "semi_product", "nested_tech_card", "nested_section")
        ),
    )


def _section_lines(section: TechCardSection):
    return _cached(
        ("section_lines", section.pk),
        lambda: list(section.lines.select_related("ingredient", "semi_product", "nested_tech_card")),
    )


def line_gram_quantity(line: TechCardLine) -> Decimal:
    return _line_gram_quantity(line, frozenset())


def _line_gram_quantity(line: TechCardLine, path: frozenset[int]) -> Decimal:
    if line.quantity is None:
        return Decimal("0")
    if (
        line.nested_tech_card_id is not None
        and line.nested_tech_card.kind == TechCard.KIND_PIECE
        and line.quantity_unit == UNIT_PIECE
    ):
        if line.nested_tech_card_id in path or not line.nested_tech_card.basis_quantity:
            return Decimal("0")
        net = _tech_card_net_grams(line.nested_tech_card, path)
        return (line.quantity * net / Decimal(line.nested_tech_card.basis_quantity)).quantize(_GRAM)
    if line.quantity_unit == UNIT_GRAM:
        return line.quantity
    grams_per_unit = line.ingredient.grams_per_unit if line.ingredient_id is not None else None
    if line.quantity_unit == UNIT_MILLILITER:
        if grams_per_unit is None:
            return line.quantity
        return line.quantity * grams_per_unit
    if line.quantity_unit == UNIT_PIECE and grams_per_unit is not None:
        return line.quantity * grams_per_unit
    return Decimal("0")


def _tech_card_net_grams(card: TechCard, path: frozenset[int]) -> Decimal:
    if card.pk in path:
        return Decimal("0")
    nested = path | {card.pk}
    total = Decimal("0")
    for line in _tech_card_lines(card):
        if line.section_id is not None or line.nested_section_id is not None:
            continue
        total += _line_gram_quantity(line, nested)
    for section in card.sections.all():
        total += _section_gram_quantity(section, nested)
    return total


def section_gram_quantity(section: TechCardSection) -> Decimal:
    return _section_gram_quantity(section, frozenset())


def _section_gram_quantity(section: TechCardSection, path: frozenset[int]) -> Decimal:
    total = Decimal("0")
    for line in _section_lines(section):
        total += _line_gram_quantity(line, path)
    return total


def _explode(component: Component, quantity: Decimal, needs: Needs, path: frozenset[int]) -> None:
    if isinstance(component, Ingredient) or component.is_produced:
        _add(needs, component, quantity)
        return
    if component.pk in path:
        raise ValidationError(_("Semi-product %(name)s contains itself.") % {"name": component.name})
    factor = quantity / component.yield_quantity
    nested_path = path | {component.pk}
    for line in _semi_lines(component):
        _explode(
            line.component,
            line_component_quantity(line) * factor,
            needs,
            nested_path,
        )


def expand_component(component: Component, quantity: Decimal) -> Needs:
    needs: Needs = {}
    _explode(component, quantity, needs, frozenset())
    return needs


def expand_semi_product(semi_product: SemiProduct, quantity: Decimal) -> Needs:
    needs: Needs = {}
    factor = quantity / semi_product.yield_quantity
    path = frozenset({semi_product.pk})
    for line in _semi_lines(semi_product):
        _explode(
            line.component,
            line_component_quantity(line) * factor,
            needs,
            path,
        )
    return needs


def _min_selections(group: ModifierGroup, required: bool) -> int:
    if group.selection_type == ModifierGroup.SELECTION_SINGLE:
        return 1 if required else 0
    if required and group.min_selections < 1:
        return 1
    return group.min_selections


def _max_selections(group: ModifierGroup) -> int | None:
    if group.selection_type == ModifierGroup.SELECTION_SINGLE:
        return 1
    return group.max_selections


def _auto_groups() -> list[ModifierGroup]:
    return _cached(
        ("auto_groups",),
        lambda: list(
            ModifierGroup.objects.filter(Q(is_global=True) | Q(categories__isnull=False))
            .distinct()
            .prefetch_related(
                "categories",
                Prefetch(
                    "modifiers",
                    queryset=Modifier.objects.select_related("ingredient", "semi_product", "nested_tech_card"),
                ),
            )
        ),
    )


def tech_card_group_links(tech_card: TechCard) -> list[TechCardModifierGroup]:
    links = list(tech_card.modifier_groups.select_related("group"))
    linked_ids = {link.group_id for link in links}
    category_id = tech_card.category_id
    for group in _auto_groups():
        if group.pk in linked_ids:
            continue
        if not group.is_global and (
            category_id is None or category_id not in {row.pk for row in group.categories.all()}
        ):
            continue
        if any(modifier.nested_tech_card_id == tech_card.pk for modifier in group.modifiers.all()):
            continue
        links.append(TechCardModifierGroup(tech_card=tech_card, group=group, is_required=None))
    links.sort(key=lambda link: -link.group.priority)
    return links


def _virtual_modifier_line(tech_card: TechCard, modifier: Modifier) -> TechCardModifierLine | None:
    if modifier.ingredient_id is not None:
        unit = modifier.ingredient.unit
        fields = {"ingredient": modifier.ingredient}
    elif modifier.semi_product_id is not None:
        unit = modifier.semi_product.unit
        fields = {"semi_product": modifier.semi_product}
    elif modifier.nested_tech_card_id is not None:
        unit = modifier.nested_tech_card.unit
        fields = {"nested_tech_card": modifier.nested_tech_card}
    else:
        return None
    return TechCardModifierLine(
        tech_card=tech_card,
        modifier=modifier,
        quantity=Decimal("1"),
        quantity_unit=unit,
        loss_quantity=Decimal("0"),
        scales_by_weight=False,
        **fields,
    )


def tech_card_modifier_lines(tech_card: TechCard) -> list[TechCardModifierLine]:
    lines = list(
        tech_card.modifier_lines.select_related("ingredient", "semi_product", "nested_tech_card", "modifier")
    )
    for link in tech_card_group_links(tech_card):
        if link.pk is not None:
            continue
        for modifier in link.group.modifiers.all():
            if not modifier.is_active:
                continue
            line = _virtual_modifier_line(tech_card, modifier)
            if line is not None:
                lines.append(line)
    return lines


def order_item_errors(
    tech_card: TechCard | None,
    weight_kg: Decimal | None,
    modifiers: list[tuple[Modifier, int]],
) -> list[str]:
    errors: list[str] = []
    if tech_card is None:
        if modifiers:
            errors.append(_("An item without a tech card cannot have modifiers."))
        return errors
    if tech_card.kind == TechCard.KIND_WEIGHTED and (weight_kg is None or weight_kg <= 0):
        errors.append(
            _("Tech card %(name)s is per kilogram, weight is required.") % {"name": tech_card.name}
        )
    links = {link.group_id: link for link in tech_card_group_links(tech_card)}
    counts: dict[int, int] = defaultdict(int)
    seen: set[int] = set()
    for modifier, quantity in modifiers:
        if quantity < 1:
            errors.append(_("Modifier quantity must be at least 1."))
        if not modifier.group.has_quantity and quantity != 1:
            errors.append(_("Modifier %(name)s does not take a quantity.") % {"name": modifier.name})
        if modifier.pk in seen:
            errors.append(_("Modifier %(name)s is selected twice.") % {"name": modifier.name})
        seen.add(modifier.pk)
        if modifier.group_id not in links:
            errors.append(
                _("Modifier %(name)s is not available for tech card %(card)s.")
                % {"name": modifier.name, "card": tech_card.name}
            )
        counts[modifier.group_id] += 1
    for link in links.values():
        group = link.group
        selected = counts[group.pk]
        minimum = _min_selections(group, link.effective_is_required)
        maximum = _max_selections(group)
        if selected < minimum:
            errors.append(
                _("Choose at least %(count)s in group %(group)s.")
                % {"count": minimum, "group": group.name}
            )
        if maximum is not None and selected > maximum:
            errors.append(
                _("Choose at most %(count)s in group %(group)s.")
                % {"count": maximum, "group": group.name}
            )
    return errors


def validate_order_item(
    tech_card: TechCard | None,
    weight_kg: Decimal | None,
    modifiers: list[tuple[Modifier, int]],
) -> None:
    errors = order_item_errors(tech_card, weight_kg, modifiers)
    if errors:
        raise ValidationError(errors)


def _nested_base_needs(tech_card: TechCard, quantity: Decimal) -> Needs:
    if tech_card.kind == TechCard.KIND_WEIGHTED:
        return expand_order_item(tech_card, quantity / Decimal("1000"), 1, [], [])
    return expand_order_item(tech_card, None, quantity, [], [])


def line_needs(component: Ingredient | SemiProduct | TechCard, quantity: Decimal) -> Needs:
    if isinstance(component, TechCard):
        return _nested_base_needs(component, quantity)
    needs: Needs = {}
    _explode(component, quantity, needs, frozenset())
    return needs


def _line_needs(line, factor: Decimal, needs: Needs) -> None:
    if isinstance(line, TechCardLine) and line.nested_section_id is not None:
        for section_line in _section_lines(line.nested_section):
            _line_needs(section_line, factor, needs)
        return
    if line.quantity is None:
        return
    if line.nested_tech_card_id is not None:
        gross = line_component_quantity(line) * factor
        _merge(needs, _nested_base_needs(line.nested_tech_card, gross))
        return
    _explode(
        line.component,
        line_component_quantity(line) * factor,
        needs,
        frozenset(),
    )


def expand_order_item(
    tech_card: TechCard | None,
    weight_kg: Decimal | None,
    quantity: int | Decimal,
    modifiers: list[tuple[Modifier, int]],
    lines: list[tuple[Ingredient | SemiProduct | TechCard, Decimal]],
) -> Needs:
    needs: Needs = {}
    item_quantity = Decimal(quantity)
    if tech_card is not None:
        if tech_card.kind == TechCard.KIND_WEIGHTED:
            weight_factor = weight_kg / tech_card.basis_weight_kg
            line_factor = weight_factor * item_quantity
        else:
            weight_factor = _ONE
            line_factor = item_quantity / Decimal(tech_card.basis_quantity)
        card_lines = _tech_card_lines(tech_card)
        referenced = {line.nested_section_id for line in card_lines if line.nested_section_id is not None}
        for line in card_lines:
            if line.section_id is not None and line.section_id in referenced:
                continue
            _line_needs(line, line_factor, needs)
        if modifiers:
            by_modifier = defaultdict(list)
            for line in tech_card_modifier_lines(tech_card):
                by_modifier[line.modifier_id].append(line)
            for modifier, modifier_quantity in modifiers:
                for line in by_modifier[modifier.pk]:
                    factor = Decimal(modifier_quantity) * item_quantity
                    if line.scales_by_weight:
                        factor = factor * weight_factor
                    _line_needs(line, factor, needs)
    for component, line_quantity in lines:
        _merge(needs, line_needs(component, line_quantity))
    return needs


def expand_order(crm_order) -> Needs:
    needs: Needs = {}
    items = crm_order.items.select_related("tech_card").prefetch_related(
        "modifiers__modifier",
        "lines__ingredient",
        "lines__semi_product",
        "lines__tech_card",
    )
    for item in items:
        _merge(
            needs,
            expand_order_item(
                item.tech_card,
                item.weight_kg,
                item.quantity,
                [(row.modifier, row.quantity) for row in item.modifiers.all()],
                [(row.component, row.quantity) for row in item.lines.all()],
            ),
        )
    return needs


def component_extended_cost(component: Component, quantity: Decimal) -> Decimal:
    return _component_extended_cost(component, quantity, frozenset())


def _component_extended_cost(component: Component, quantity: Decimal, path: frozenset[int]) -> Decimal:
    if isinstance(component, Ingredient) or (component.is_produced and component.avg_cost != 0):
        return quantity * component.avg_cost
    if component.pk in path:
        raise ValidationError(_("Semi-product %(name)s contains itself.") % {"name": component.name})
    factor = quantity / component.yield_quantity
    total = Decimal("0")
    nested_path = path | {component.pk}
    for line in _semi_lines(component):
        total += _component_extended_cost(
            line.component,
            line_component_quantity(line) * factor,
            nested_path,
        )
    return total


def _raw_cost(needs: Needs) -> Decimal:
    total = Decimal("0")
    for component, quantity in needs.items():
        total += component_extended_cost(component, quantity)
    return total


def needs_cost(needs: Needs) -> Decimal:
    return _raw_cost(needs).quantize(_CENT)


def _recipe_needs(component: Component, quantity: Decimal, needs: Needs, path: frozenset[int]) -> None:
    if isinstance(component, Ingredient):
        _add(needs, component, quantity)
        return
    if component.pk in path:
        raise ValidationError(_("Semi-product %(name)s contains itself.") % {"name": component.name})
    factor = quantity / component.yield_quantity
    nested_path = path | {component.pk}
    for line in _semi_lines(component):
        _recipe_needs(
            line.component,
            line_component_quantity(line) * factor,
            needs,
            nested_path,
        )


def semi_product_cost(semi_product: SemiProduct) -> Decimal:
    needs: Needs = {}
    _recipe_needs(semi_product, semi_product.yield_quantity, needs, frozenset())
    return needs_cost(needs)


def stock_line_cost(line) -> Decimal | None:
    if isinstance(line, TechCardLine) and line.nested_section_id is not None:
        total = Decimal("0")
        for section_line in _section_lines(line.nested_section):
            cost = stock_line_cost(section_line)
            if cost is not None:
                total += cost
        return total.quantize(_CENT)
    if line.quantity is None:
        return None
    if isinstance(line, (TechCardLine, TechCardModifierLine)) and line.nested_tech_card_id is not None:
        needs: Needs = {}
        _line_needs(line, _ONE, needs)
        return needs_cost(needs)
    return needs_cost(expand_component(line.component, line_component_quantity(line)))


def recipe_line_cost(line) -> Decimal:
    needs: Needs = {}
    _recipe_needs(line.component, line_component_quantity(line), needs, frozenset())
    return needs_cost(needs)


def tech_card_cost(
    tech_card: TechCard,
    modifiers: list[tuple[Modifier, int]],
    weight_kg: Decimal | None,
) -> Decimal:
    count = 1 if tech_card.kind == TechCard.KIND_WEIGHTED else tech_card.basis_quantity
    return needs_cost(expand_order_item(tech_card, weight_kg, count, modifiers, []))


def _modifier_lines_cost(lines, item_quantity: Decimal, weight_factor: Decimal) -> Decimal:
    needs: Needs = {}
    for line in lines:
        factor = item_quantity
        if line.scales_by_weight:
            factor = factor * weight_factor
        _line_needs(line, factor, needs)
    return _raw_cost(needs)


def _selection_cost_bounds(
    group: ModifierGroup,
    required: bool,
    costs: list[Decimal],
) -> tuple[Decimal, Decimal]:
    if not costs:
        return Decimal("0"), Decimal("0")
    ordered = sorted(costs)
    take = min(_min_selections(group, required), len(ordered))
    if take == 0:
        return Decimal("0"), Decimal("0")
    low = sum(ordered[:take], Decimal("0"))
    high = sum(ordered[-take:], Decimal("0"))
    return low, high


def tech_card_cost_range(
    tech_card: TechCard,
    weight_kg: Decimal | None,
) -> tuple[Decimal, Decimal]:
    count = 1 if tech_card.kind == TechCard.KIND_WEIGHTED else tech_card.basis_quantity
    if tech_card.kind == TechCard.KIND_WEIGHTED:
        weight_factor = weight_kg / tech_card.basis_weight_kg
    else:
        weight_factor = _ONE
    item_quantity = Decimal(count)
    base = _raw_cost(expand_order_item(tech_card, weight_kg, count, [], []))
    lines_by_modifier: dict[int, list] = defaultdict(list)
    for line in tech_card_modifier_lines(tech_card):
        lines_by_modifier[line.modifier_id].append(line)
    low = base
    high = base
    for link in tech_card_group_links(tech_card):
        costs = [
            _modifier_lines_cost(lines_by_modifier[modifier.pk], item_quantity, weight_factor)
            for modifier in link.group.modifiers.filter(is_active=True)
        ]
        group_low, group_high = _selection_cost_bounds(link.group, link.effective_is_required, costs)
        low += group_low
        high += group_high
    return low.quantize(_CENT), high.quantize(_CENT)


def order_cost(crm_order) -> Decimal:
    return needs_cost(expand_order(crm_order))


def item_food_cost(item) -> Decimal | None:
    tech_card = item.tech_card
    lines = list(item.lines.all())
    if tech_card is None and len(lines) == 0:
        return None
    if (
        tech_card is not None
        and tech_card.kind == TechCard.KIND_WEIGHTED
        and (item.weight_kg is None or item.weight_kg <= 0)
    ):
        return None
    return needs_cost(
        expand_order_item(
            tech_card,
            item.weight_kg,
            item.quantity,
            [(row.modifier, row.quantity) for row in item.modifiers.all()],
            [(row.component, row.quantity) for row in lines],
        )
    )


def modifier_lines_sale_price(
    lines,
    tech_card: TechCard,
    weight_kg: Decimal | None,
    quantity: int,
    modifiers: list[tuple[Modifier, int]],
) -> Decimal:
    if tech_card.kind == TechCard.KIND_WEIGHTED:
        weight_factor = weight_kg / tech_card.basis_weight_kg
    else:
        weight_factor = _ONE
    item_quantity = Decimal(quantity)
    by_modifier: dict[int, list] = defaultdict(list)
    for line in lines:
        by_modifier[line.modifier_id].append(line)
    total = Decimal("0")
    for modifier, modifier_quantity in modifiers:
        for line in by_modifier[modifier.pk]:
            nested = line.nested_tech_card
            if nested is None or nested.sale_price is None or line.quantity is None:
                continue
            factor = Decimal(modifier_quantity) * item_quantity
            if line.scales_by_weight:
                factor = factor * weight_factor
            net = line.quantity * factor
            if nested.kind == TechCard.KIND_WEIGHTED:
                total += nested.sale_price * (net / Decimal("1000")) / nested.basis_weight_kg
            else:
                total += nested.sale_price * net
    return total


def modifiers_sale_price(
    tech_card: TechCard,
    weight_kg: Decimal | None,
    quantity: int,
    modifiers: list[tuple[Modifier, int]],
) -> Decimal:
    return modifier_lines_sale_price(
        tech_card_modifier_lines(tech_card),
        tech_card,
        weight_kg,
        quantity,
        modifiers,
    )


def _nested_tech_cards(pk: int) -> list[int]:
    modifier_lines = TechCardModifierLine.objects.filter(
        tech_card_id=pk, nested_tech_card__isnull=False
    ).values_list("nested_tech_card_id", flat=True)
    card_lines = TechCardLine.objects.filter(tech_card_id=pk, nested_tech_card__isnull=False).values_list(
        "nested_tech_card_id", flat=True
    )
    return list(modifier_lines) + list(card_lines)


def tech_card_cycle_errors(instance: TechCard) -> list[str]:
    visited: set[int] = set()
    stack = _nested_tech_cards(instance.pk)
    while stack:
        pk = stack.pop()
        if pk == instance.pk:
            return [f"Tech card {instance.name} contains itself."]
        if pk in visited:
            continue
        visited.add(pk)
        stack.extend(_nested_tech_cards(pk))
    return []


def missing_modifier_compositions(tech_card: TechCard) -> list[Modifier]:
    filled = set(tech_card.modifier_lines.values_list("modifier_id", flat=True))
    group_ids = tech_card.modifier_groups.values_list("group_id", flat=True)
    return list(
        Modifier.objects.filter(group_id__in=group_ids, is_active=True)
        .exclude(pk__in=filled)
        .select_related("group")
    )
