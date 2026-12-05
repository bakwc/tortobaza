"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import {
  Check,
  ChevronRight,
  Droplets,
  Hash,
  Package,
  Plus,
  RefreshCw,
  Scale,
  Search,
  Trash2,
  Wheat,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MovementsTable } from "@/components/inventory/MovementsTable";
import { EditorDialog } from "@/components/menu/EditorDialog";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { IngredientHistoryMenu } from "@/components/menu/IngredientHistoryMenu";
import {
  Card,
  CardTitle,
  CheckboxField,
  ErrorText,
  Field,
  GroupSelect,
  NativeSelect,
  QueryState,
  formatMoney,
  formatUnitCost,
} from "@/components/menu/ui";
import { useCan } from "@/hooks/useAuth";
import { useIngredientCategories, useIngredients, useSemiProducts, useTechCards } from "@/hooks/useStock";
import { Link, useRouter } from "@/i18n/navigation";
import type { Ingredient, IngredientBody, MenuUnit, SemiProduct, TechCard } from "@/lib/api/types";
import { compareNameMatch, nameMatches } from "@/lib/nameMatch";
import { cn } from "@/lib/utils";

const UNITS: MenuUnit[] = ["g", "ml", "pcs"];

const UNIT_ICONS = { g: Scale, ml: Droplets, pcs: Hash };

function emptyIngredient(withCost: boolean): IngredientBody {
  return {
    name: "",
    category: null,
    unit: "g",
    is_active: true,
    in_inventory_blank: true,
    avg_cost: withCost ? "" : null,
    cost_quantity: withCost ? "1" : null,
    grams_per_unit: null,
    sale_price: null,
  };
}

function ingredientDraft(row: Ingredient): IngredientBody {
  return {
    name: row.name,
    category: row.category,
    unit: row.unit,
    is_active: row.is_active,
    in_inventory_blank: row.in_inventory_blank,
    avg_cost: row.avg_cost === undefined ? null : packPrice(row.avg_cost, row.cost_quantity),
    cost_quantity: row.avg_cost === undefined ? null : unitCostDraft(row.cost_quantity),
    grams_per_unit: row.grams_per_unit === null ? null : unitCostDraft(row.grams_per_unit),
    sale_price: row.sale_price === null ? null : unitCostDraft(row.sale_price),
  };
}

function unitCostDraft(value: string): string {
  return value.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

function decimalNumber(value: string): number {
  return Number(value.replace(",", "."));
}

function trimDecimal(value: number): string {
  return unitCostDraft(String(Math.round(value * 1e6) / 1e6));
}

function packPrice(avgCost: string, costQuantity: string): string {
  return trimDecimal(decimalNumber(avgCost) * decimalNumber(costQuantity));
}

function priceForQuantity(avgCost: string, costQuantity: string, unitLabel: string): string {
  return `${formatUnitCost(packPrice(avgCost, costQuantity))} / ${unitCostDraft(costQuantity)} ${unitLabel}`;
}

function missingPrice(row: Ingredient): boolean {
  if (row.avg_cost === undefined) return true;
  return decimalNumber(row.avg_cost) === 0;
}

function salePriceForQuantity(salePrice: string, costQuantity: string, unitLabel: string): string {
  return `${formatMoney(salePrice)} / ${unitCostDraft(costQuantity)} ${unitLabel}`;
}

function gramsPerUnitRequest(unit: MenuUnit, value: string | null): string | null {
  if (unit === "g" || value === null) return null;
  const normalized = value.replace(",", ".").trim();
  if (unit === "pcs" && (normalized === "" || Number(normalized) === 0)) return null;
  return normalized;
}

function ingredientRequest(draft: IngredientBody): IngredientBody {
  const body: IngredientBody = {
    name: draft.name,
    category: draft.category,
    unit: draft.unit,
    is_active: draft.is_active,
    in_inventory_blank: draft.in_inventory_blank,
    avg_cost: null,
    cost_quantity: null,
    grams_per_unit: gramsPerUnitRequest(draft.unit, draft.grams_per_unit),
    sale_price: draft.sale_price === null ? null : draft.sale_price.replace(",", "."),
  };
  if (draft.cost_quantity !== null) {
    const quantity = draft.cost_quantity.replace(",", ".");
    body.cost_quantity = quantity;
    if (draft.avg_cost !== null && draft.avg_cost.trim() !== "") {
      body.avg_cost = trimDecimal(decimalNumber(draft.avg_cost) / decimalNumber(quantity));
    }
  }
  if (body.avg_cost === null) {
    Reflect.deleteProperty(body, "avg_cost");
  }
  if (body.cost_quantity === null) {
    Reflect.deleteProperty(body, "cost_quantity");
  }
  return body;
}

function semiProductsWithIngredient(ingredientId: number, semiProducts: SemiProduct[]): Set<number> {
  const used = new Set<number>();
  for (const semi of semiProducts) {
    if (semi.lines.some((line) => line.ingredient === ingredientId)) used.add(semi.id);
  }
  let grew = true;
  while (grew) {
    grew = false;
    for (const semi of semiProducts) {
      if (used.has(semi.id)) continue;
      if (semi.lines.some((line) => line.semi_product !== null && used.has(line.semi_product))) {
        used.add(semi.id);
        grew = true;
      }
    }
  }
  return used;
}

function cardUsesIngredient(card: TechCard, ingredientId: number, semiIds: Set<number>): boolean {
  const lines = [...card.lines, ...card.sections.flatMap((section) => section.lines), ...card.modifier_lines];
  return lines.some(
    (line) => line.ingredient === ingredientId || (line.semi_product !== null && semiIds.has(line.semi_product)),
  );
}

function UsageList({
  title,
  rows,
}: {
  title: string;
  rows: { id: number; name: string; is_active: boolean; href: string }[];
}) {
  const t = useTranslations("stock");
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-wide text-[var(--muted-2)]">{title}</p>
      {rows.length === 0 ? (
        <p className="mt-2 text-sm text-[var(--muted-2)]">{t("notUsedInTechCards")}</p>
      ) : (
        <ul className="mt-2 divide-y divide-[var(--line)]">
          {rows.map((row) => (
            <li key={row.id}>
              <Link
                href={row.href}
                className="flex items-center justify-between gap-3 py-2 text-sm font-semibold text-[var(--ink)] hover:text-[var(--brand)]"
              >
                <span className={cn(!row.is_active && "line-through")}>{row.name}</span>
                {row.is_active ? null : (
                  <span className="rounded-full bg-[var(--cream)] px-2 py-0.5 text-[11px] font-semibold text-[var(--muted-2)]">
                    {t("inactive")}
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function IngredientTechCards({ ingredientId }: { ingredientId: number }) {
  const t = useTranslations("stock");
  const techCards = useTechCards();
  const semiProducts = useSemiProducts();
  const semis = semiProducts.list.data ?? [];
  const semiIds = semiProductsWithIngredient(ingredientId, semis);
  const cards = (techCards.list.data ?? []).filter((card) => cardUsesIngredient(card, ingredientId, semiIds));
  return (
    <QueryState
      isLoading={techCards.list.isLoading || semiProducts.list.isLoading}
      isError={techCards.list.isError || semiProducts.list.isError}
    >
      <div className="grid gap-6">
        <UsageList
          title={t("usedInSemiProducts")}
          rows={semis
            .filter((semi) => semiIds.has(semi.id))
            .map((semi) => ({
              id: semi.id,
              name: semi.name,
              is_active: semi.is_active,
              href: `/menu/semi-products?semi=${semi.id}`,
            }))}
        />
        <UsageList
          title={t("usedInTechCards")}
          rows={cards.map((card) => ({
            id: card.id,
            name: card.name,
            is_active: card.is_active,
            href: `/menu?card=${card.id}`,
          }))}
        />
      </div>
    </QueryState>
  );
}

function IngredientRow({
  row,
  unitLabel,
  selecting,
  selected,
  onOpen,
}: {
  row: Ingredient;
  unitLabel: string;
  selecting: boolean;
  selected: boolean;
  onOpen: () => void;
}) {
  const t = useTranslations("stock");
  const UnitIcon = UNIT_ICONS[row.unit];
  return (
    <button
      type="button"
      aria-pressed={selecting ? selected : undefined}
      onClick={onOpen}
      className={cn(
        "group flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-[var(--cream-soft)] focus-visible:bg-[var(--cream-soft)] focus-visible:outline-none",
        !row.is_active && "opacity-60",
        selecting && selected && "bg-[var(--cream-soft)]",
      )}
    >
      {selecting ? (
        <span
          aria-hidden
          className={cn(
            "flex h-5 w-5 shrink-0 items-center justify-center rounded border",
            selected ? "border-[var(--brand)] bg-[var(--brand)] text-white" : "border-[var(--line)] bg-white",
          )}
        >
          {selected ? <Check className="h-3.5 w-3.5" /> : null}
        </span>
      ) : null}
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[var(--brand)]/10 text-[var(--brand)]">
        <UnitIcon className="h-5 w-5" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className={cn("font-semibold text-[var(--ink)]", !row.is_active && "line-through")}>{row.name}</p>
          {row.is_active ? null : (
            <span className="rounded-full bg-[var(--cream)] px-2 py-0.5 text-[11px] font-semibold text-[var(--muted-2)]">
              {t("inactive")}
            </span>
          )}
        </div>
      </div>
      <span className="hidden shrink-0 items-center gap-1 rounded-full bg-[var(--cream)] px-2.5 py-1 text-xs font-semibold text-[var(--ink)] sm:flex">
        <UnitIcon className="h-3.5 w-3.5 text-[var(--brand)]" />
        {unitLabel}
      </span>
      {row.avg_cost !== undefined ? (
        <span className="shrink-0 text-right text-sm font-bold tabular-nums text-[var(--ink)]">
          {priceForQuantity(row.avg_cost, row.cost_quantity, unitLabel)}
        </span>
      ) : null}
      {row.sale_price !== null ? (
        <span className="shrink-0 text-right text-sm font-bold tabular-nums text-[var(--ink)]">
          {salePriceForQuantity(row.sale_price, row.cost_quantity, unitLabel)}
        </span>
      ) : null}
      <ChevronRight className="h-4 w-4 shrink-0 text-[var(--muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--brand)]" />
    </button>
  );
}

export function IngredientsPanel() {
  const t = useTranslations("stock");
  const units = useTranslations("stock.units");
  const canSeeCosts = useCan("view_costs");
  const canViewInventory = useCan("view_inventory");
  const canEdit = useCan("edit_menu");
  const router = useRouter();
  const searchParams = useSearchParams();
  const ingredients = useIngredients();
  const categories = useIngredientCategories();
  const ingredientParam = searchParams.get("ingredient");
  const paramId = ingredientParam === null ? null : Number(ingredientParam);
  const [viewing, setViewing] = useState<Ingredient | null>(null);
  const [draft, setDraft] = useState<IngredientBody | null>(null);
  const [ignoreIngredientParam, setIgnoreIngredientParam] = useState(false);
  const [newCategory, setNewCategory] = useState("");
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [missingPriceOnly, setMissingPriceOnly] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<number[]>([]);
  const [assignCategory, setAssignCategory] = useState("");
  const requestedId = ignoreIngredientParam
    ? viewing === null
      ? null
      : viewing.id
    : viewing !== null
      ? viewing.id
      : paramId !== null && Number.isFinite(paramId)
        ? paramId
        : null;

  useEffect(() => {
    if (ignoreIngredientParam && ingredientParam === null) setIgnoreIngredientParam(false);
  }, [ignoreIngredientParam, ingredientParam]);

  useEffect(() => {
    if (requestedId === null) return;
    if (viewing !== null && viewing.id === requestedId && draft !== null) return;
    const row = (ingredients.list.data ?? []).find((item) => item.id === requestedId);
    if (row === undefined) return;
    setViewing(row);
    setDraft(ingredientDraft(row));
  }, [requestedId, ingredients.list.data, viewing, draft]);

  const openEdit = (row: Ingredient) => {
    ingredients.save.reset();
    ingredients.remove.reset();
    ingredients.recomputeCost.reset();
    setIgnoreIngredientParam(false);
    setViewing(row);
    setDraft(ingredientDraft(row));
    router.replace(`/menu/ingredients?ingredient=${row.id}`, { scroll: false });
  };
  const openNew = () => {
    ingredients.save.reset();
    ingredients.remove.reset();
    ingredients.recomputeCost.reset();
    setIgnoreIngredientParam(true);
    setViewing(null);
    setDraft(emptyIngredient(canSeeCosts));
    router.replace("/menu/ingredients", { scroll: false });
  };
  const close = () => {
    setIgnoreIngredientParam(true);
    setDraft(null);
    setViewing(null);
    router.replace("/menu/ingredients", { scroll: false });
  };
  const toggleSelecting = () => {
    setSelecting((value) => !value);
    setSelected([]);
    setAssignCategory("");
    ingredients.assignCategory.reset();
  };
  const toggleSelected = (id: number) => {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  };
  const setGroupSelected = (ids: number[], checked: boolean) => {
    setSelected((current) => {
      if (checked) return [...new Set([...current, ...ids])];
      const drop = new Set(ids);
      return current.filter((id) => !drop.has(id));
    });
  };
  const recomputeCost = (id: number) => {
    ingredients.recomputeCost.mutate(id, {
      onSuccess: (row) => {
        setViewing(row);
        setDraft((current) =>
          current === null || current.cost_quantity === null || row.avg_cost === undefined
            ? current
            : { ...current, avg_cost: packPrice(row.avg_cost, current.cost_quantity) },
        );
      },
    });
  };
  const assignSelected = () => {
    ingredients.assignCategory.mutate(
      { ids: selected, category: assignCategory === "none" ? null : Number(assignCategory) },
      { onSuccess: () => setSelected([]) },
    );
  };

  const rows = ingredients.list.data ?? [];
  const query = search.trim().toLowerCase();
  const hidePriced = canSeeCosts && missingPriceOnly;
  const allGroups = [
    ...(categories.list.data ?? []).map((category) => ({
      key: String(category.id),
      label: category.name,
      rows: rows.filter((row) => row.category === category.id),
    })),
    { key: "none", label: t("noCategory"), rows: rows.filter((row) => row.category === null) },
  ].filter((group) => group.rows.length > 0);
  const groups = allGroups
    .filter((group) => categoryFilter === "all" || group.key === categoryFilter)
    .map((group) => ({
      ...group,
      rows: group.rows
        .filter((row) => nameMatches(row.name, query) && (!hidePriced || missingPrice(row)))
        .sort((left, right) => compareNameMatch(left.name, right.name, query)),
    }))
    .filter((group) => group.rows.length > 0);
  const missingPriceCount = allGroups
    .filter((group) => categoryFilter === "all" || group.key === categoryFilter)
    .reduce(
      (total, group) => total + group.rows.filter((row) => nameMatches(row.name, query) && missingPrice(row)).length,
      0,
    );
  const activeCount = rows.filter((row) => row.is_active).length;

  return (
    <div className={cn("grid gap-6", selected.length > 0 && "pb-28")}>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-semibold text-[var(--ink)]">{t("menu.ingredients")}</h2>
          <div className="flex flex-wrap items-center gap-2">
            {canEdit ? (
            <Button type="button" variant={selecting ? "primary" : "outline"} onClick={toggleSelecting}>
              {t("selectIngredients")}
            </Button>
            ) : null}
            {canEdit ? (
            <Button type="button" onClick={openNew}>
              <Plus className="mr-1.5 h-4 w-4" />
              {t("add")}
            </Button>
            ) : null}
          </div>
        </div>
        <div className="relative mt-5">
          <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--muted-2)]" />
          <Input
            value={search}
            placeholder={t("searchTechCards")}
            onChange={(event) => setSearch(event.target.value)}
            className="pl-11"
          />
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {[
            { key: "all", label: t("allCategories"), count: rows.length },
            ...allGroups.map((group) => ({ key: group.key, label: group.label, count: group.rows.length })),
          ].map((chip) => (
            <button
              key={chip.key}
              type="button"
              onClick={() => setCategoryFilter(chip.key)}
              className={cn(
                "flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors",
                categoryFilter === chip.key
                  ? "bg-[var(--brand)] text-white"
                  : "border border-[var(--line)] bg-white text-[var(--ink)] hover:bg-[var(--cream-soft)]",
              )}
            >
              {chip.label}
              <span
                className={cn(
                  "rounded-full px-1.5 text-[11px]",
                  categoryFilter === chip.key ? "bg-white/25" : "bg-[var(--cream)]",
                )}
              >
                {chip.count}
              </span>
            </button>
          ))}
          {canSeeCosts ? (
            <button
              type="button"
              onClick={() => setMissingPriceOnly((value) => !value)}
              className={cn(
                "flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors",
                missingPriceOnly
                  ? "bg-[var(--brand)] text-white"
                  : "border border-[var(--line)] bg-white text-[var(--ink)] hover:bg-[var(--cream-soft)]",
              )}
            >
              {t("noPrice")}
              <span
                className={cn(
                  "rounded-full px-1.5 text-[11px]",
                  missingPriceOnly ? "bg-white/25" : "bg-[var(--cream)]",
                )}
              >
                {missingPriceCount}
              </span>
            </button>
          ) : null}
        </div>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-3 border-t border-[var(--line)] pt-4 text-xs sm:gap-6 sm:text-sm">
          <div className="flex items-center gap-1.5 text-[var(--ink)]">
            <Package className="h-4 w-4 text-[var(--muted-2)]" />
            <span>{t("total")}</span>
            <span className="font-bold">{rows.length}</span>
          </div>
          <div className="flex items-center gap-1.5 text-emerald-700">
            <Check className="h-4 w-4" />
            <span>{t("activeCount")}</span>
            <span className="font-bold">
              {activeCount} / {rows.length}
            </span>
          </div>
        </div>
      </Card>

      <QueryState isLoading={ingredients.list.isLoading} isError={ingredients.list.isError}>
        {groups.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-3xl border border-[var(--line)] bg-white p-12 text-center">
            <Wheat className="h-12 w-12 text-[var(--muted)]" />
            <p className="mt-4 text-base font-semibold text-[var(--ink)]">{t("nothingFound")}</p>
          </div>
        ) : (
          <div className="grid gap-4">
            {groups.map((group) => (
              <section
                key={group.key}
                className="overflow-hidden rounded-3xl border border-[var(--line)] bg-white shadow-sm"
              >
                <div className="flex items-center gap-2.5 border-b border-[var(--line)] bg-[var(--cream-soft)] px-4 py-3">
                  {selecting ? (
                    <GroupSelect
                      ids={group.rows.map((row) => row.id)}
                      selected={selected}
                      onChange={setGroupSelected}
                    />
                  ) : null}
                  <h3 className="flex-1 text-sm font-semibold uppercase tracking-wide text-[var(--ink)]/70">
                    {group.label}
                  </h3>
                  <span className="rounded-full bg-[var(--cream)] px-2.5 py-0.5 text-xs font-semibold text-[var(--ink)]/70">
                    {group.rows.length}
                  </span>
                </div>
                <div className="divide-y divide-[var(--line)]">
                  {group.rows.map((row) => (
                    <IngredientRow
                      key={row.id}
                      row={row}
                      unitLabel={units(row.unit)}
                      selecting={selecting}
                      selected={selected.includes(row.id)}
                      onOpen={() => (selecting ? toggleSelected(row.id) : openEdit(row))}
                    />
                  ))}
                </div>
              </section>
            ))}
          </div>
        )}
      </QueryState>

      <Card>
        <CardTitle>{t("categories")}</CardTitle>
        <div className="mt-4 flex flex-wrap gap-2">
          {(categories.list.data ?? []).map((row) => (
            <span
              key={row.id}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--line)] px-3 py-1 text-sm"
            >
              {row.name}
              <button
                type="button"
                aria-label={t("delete")}
                onClick={() => categories.remove.mutate(row.id)}
                className="text-[var(--muted-2)] hover:text-[var(--danger)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </span>
          ))}
        </div>
        <form
          className="mt-4 flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            categories.save.mutate(
              {
                id: null,
                body: { name: newCategory, position: (categories.list.data ?? []).length },
              },
              { onSuccess: () => setNewCategory("") },
            );
          }}
        >
          <Input
            required
            value={newCategory}
            placeholder={t("newCategory")}
            onChange={(event) => setNewCategory(event.target.value)}
          />
          <Button type="submit" disabled={categories.save.isPending}>
            {t("add")}
          </Button>
        </form>
        <div className="mt-2">
          <ErrorText error={categories.save.error ?? categories.remove.error} />
        </div>
      </Card>

      {selected.length > 0 ? (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-[var(--line)] bg-white shadow-lg">
          <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center gap-3 px-4 py-3">
            <p className="text-sm font-semibold text-[var(--ink)]">{t("selectedCount", { count: selected.length })}</p>
            <div className="min-w-[12rem] flex-1">
              <SearchSelect
                options={[
                  { value: "none", label: t("noCategory") },
                  ...(categories.list.data ?? []).map((row) => ({ value: String(row.id), label: row.name })),
                ]}
                value={assignCategory}
                onChange={setAssignCategory}
                placeholder={t("chooseCategory")}
                required={false}
                name={null}
                className=""
                onCreate={null}
                createPending={false}
                keepSelectedOnDigit={false}
              />
            </div>
            <Button
              type="button"
              disabled={assignCategory === "" || ingredients.assignCategory.isPending}
              onClick={assignSelected}
            >
              {t("assignCategory")}
            </Button>
            <Button
              type="button"
              disabled={ingredients.setInventoryBlank.isPending}
              onClick={() => ingredients.setInventoryBlank.mutate({ ids: selected, inInventoryBlank: true })}
            >
              {t("includeInBlank")}
            </Button>
            <Button
              type="button"
              disabled={ingredients.setInventoryBlank.isPending}
              onClick={() => ingredients.setInventoryBlank.mutate({ ids: selected, inInventoryBlank: false })}
            >
              {t("excludeFromBlank")}
            </Button>
            <ErrorText error={ingredients.assignCategory.error ?? ingredients.setInventoryBlank.error} />
          </div>
        </div>
      ) : null}

      {draft ? (
        <EditorDialog
          open
          onOpenChange={(value) => (value ? null : close())}
          onCancel={close}
          title={viewing === null ? t("newIngredient") : draft.name}
          pending={ingredients.save.isPending}
          error={ingredients.save.error ?? ingredients.remove.error ?? ingredients.recomputeCost.error}
          submitLabel={canEdit ? t("save") : null}
          onSubmit={() =>
            ingredients.save.mutate(
              { id: viewing === null ? null : viewing.id, body: ingredientRequest(draft) },
              { onSuccess: close },
            )
          }
          onDelete={canEdit && viewing !== null ? () => ingredients.remove.mutate(viewing.id, { onSuccess: close }) : null}
          deletePending={ingredients.remove.isPending}
          headerAction={
            viewing !== null && canSeeCosts ? (
              <IngredientHistoryMenu ingredientId={viewing.id} categories={categories.list.data ?? []} />
            ) : null
          }
          below={
            viewing === null ? null : (
              <div className="grid gap-8">
                <IngredientTechCards ingredientId={viewing.id} />
                {canViewInventory ? (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-[var(--muted-2)]">
                      {t("movements")}
                    </p>
                    <MovementsTable
                      component={{ ingredient: viewing.id, semi_product: null, finished_good: null }}
                    />
                  </div>
                ) : null}
              </div>
            )
          }
        >
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={t("name")} className="sm:col-span-3">
              <Input required value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
            </Field>
            <Field label={t("category")}>
              <SearchSelect
                options={[
                  { value: "", label: "—" },
                  ...(categories.list.data ?? []).map((row) => ({ value: String(row.id), label: row.name })),
                ]}
                value={draft.category === null ? "" : String(draft.category)}
                onChange={(value) => setDraft({ ...draft, category: value === "" ? null : Number(value) })}
                placeholder="—"
                required={false}
                name={null}
                className=""
                onCreate={null}
                createPending={false}
                keepSelectedOnDigit={false}
              />
            </Field>
            <Field label={t("unit")}>
              <NativeSelect
                value={draft.unit}
                onChange={(event) => {
                  const unit = event.target.value as MenuUnit;
                  setDraft({ ...draft, unit, grams_per_unit: unit === "g" ? null : draft.grams_per_unit });
                }}
              >
                {UNITS.map((unit) => (
                  <option key={unit} value={unit}>
                    {units(unit)}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            {draft.unit === "g" ? null : (
              <Field label={t(draft.unit === "ml" ? "density" : "pieceWeight")}>
                <Input
                  required={draft.unit === "ml"}
                  inputMode="decimal"
                  value={draft.grams_per_unit ?? ""}
                  onChange={(event) => setDraft({ ...draft, grams_per_unit: event.target.value })}
                />
              </Field>
            )}
            {draft.avg_cost !== null && draft.cost_quantity !== null ? (
              <Field label={t("avgCost")}>
                <div className="flex items-center gap-2">
                  <Input
                    inputMode="decimal"
                    value={draft.avg_cost}
                    onChange={(event) => setDraft({ ...draft, avg_cost: event.target.value })}
                  />
                  {canEdit && viewing !== null ? (
                    <button
                      type="button"
                      title={t("recomputeCost")}
                      aria-label={t("recomputeCost")}
                      disabled={ingredients.recomputeCost.isPending}
                      onClick={() => recomputeCost(viewing.id)}
                      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[var(--muted-2)] hover:bg-[var(--cream-soft)] hover:text-[var(--brand)] disabled:opacity-60"
                    >
                      <RefreshCw className={cn("h-4 w-4", ingredients.recomputeCost.isPending && "animate-spin")} />
                    </button>
                  ) : null}
                </div>
              </Field>
            ) : null}
            {draft.avg_cost !== null && draft.cost_quantity !== null ? (
              <Field label={`${t("costQuantity")}, ${units(draft.unit)}`}>
                <Input
                  required
                  inputMode="decimal"
                  value={draft.cost_quantity}
                  onChange={(event) => setDraft({ ...draft, cost_quantity: event.target.value })}
                />
              </Field>
            ) : null}
            <Field
              label={t("salePriceForQuantity", {
                quantity: unitCostDraft(draft.cost_quantity ?? viewing?.cost_quantity ?? "1"),
                unit: units(draft.unit),
              })}
            >
              <Input
                inputMode="decimal"
                value={draft.sale_price ?? ""}
                onChange={(event) =>
                  setDraft({ ...draft, sale_price: event.target.value === "" ? null : event.target.value })
                }
              />
            </Field>
            <div className="flex items-end gap-6 pb-3 sm:col-span-2">
              <CheckboxField
                label={t("isActive")}
                checked={draft.is_active}
                onChange={(value) => setDraft({ ...draft, is_active: value })}
              />
              <CheckboxField
                label={t("inInventoryBlank")}
                checked={draft.in_inventory_blank}
                onChange={(value) => setDraft({ ...draft, in_inventory_blank: value })}
              />
            </div>
          </div>
        </EditorDialog>
      ) : null}
    </div>
  );
}
