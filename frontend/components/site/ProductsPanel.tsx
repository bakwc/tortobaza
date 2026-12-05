"use client";

import { useMemo, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ExternalLink, Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { EditorDialog } from "@/components/menu/EditorDialog";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { Card, CardTitle, CheckboxField, Field, QueryState } from "@/components/menu/ui";
import { DeliveryTierSelect } from "@/components/site/DeliveryTierSelect";
import {
  LocaleTabs,
  TranslateFieldsButton,
  applyTranslatedFields,
  filledFields,
  hasAnyValue,
  type SiteLocale,
} from "@/components/site/LocaleTabs";
import { ProductImagesEditor } from "@/components/site/ProductImagesEditor";
import { VisibilitySelect } from "@/components/site/VisibilitySelect";
import { useCan } from "@/hooks/useAuth";
import {
  matchesVisibility,
  useSiteCategories,
  useSiteFlowwowSettings,
  useSiteFlowwowSubcategories,
  useSiteOptionGroups,
  useSiteProductDetail,
  useSiteProducts,
  useSiteTechCards,
  useSiteTranslation,
  useVisibility,
} from "@/hooks/useSite";
import { Link } from "@/i18n/navigation";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import type {
  SiteFlowwowListing,
  SiteOptionGroup,
  SiteProduct,
  SiteProductBody,
  SiteProductListItem,
} from "@/lib/api/site-schemas";
import { isWeightOptionGroup } from "@/lib/weightGroup";

const PRODUCT_FIELDS = ["name", "description"] as const;

type ProductDraft = Omit<SiteProductBody, "flowwow_listings"> & {
  id: number | null;
  flowwow_listings: SiteFlowwowListing[];
};

function emptyFlowwowListing(option: number | null): SiteFlowwowListing {
  return {
    option,
    enabled: false,
    offer_id: "",
    flowwow_product_id: null,
    last_error: "",
    synced_at: null,
  };
}

function flowwowCards(draft: ProductDraft, groups: SiteOptionGroup[]) {
  const linked = new Set(draft.option_groups.map((row) => row.option_group));
  const options = groups
    .filter((group) => linked.has(group.id) && group.flowwow_role === "weight")
    .flatMap((group) => group.options.filter((option) => option.is_active));
  const byOption = new Map(draft.flowwow_listings.map((row) => [row.option, row]));
  if (options.length === 0) {
    return [
      {
        option: null,
        label: "",
        priceDelta: "0",
        listing: byOption.get(null) ?? emptyFlowwowListing(null),
      },
    ];
  }
  return options.map((option) => ({
    option: option.id,
    label: option.name_ru || option.name_en,
    priceDelta: option.price_delta,
    listing: byOption.get(option.id) ?? emptyFlowwowListing(option.id),
  }));
}

function flowwowPrice(basePrice: string, priceDelta: string, markupPercent: string): number {
  const price = Number(basePrice) + Number(priceDelta);
  return Math.ceil((price * (100 + Number(markupPercent))) / 100);
}

function optionalNumber(value: string): number | null {
  if (value.trim() === "") return null;
  return Number(value);
}

function slugify(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9\s-]/g, "")
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-");
}

function draftFrom(row: SiteProduct | null, categories: { id: number }[]): ProductDraft {
  if (row === null) {
    return {
      id: null,
      slug: "",
      name_en: "",
      name_ka: "",
      name_ru: "",
      description_en: "",
      description_ka: "",
      description_ru: "",
      base_price: "0",
      weight_kg: null,
      category: categories[0]?.id ?? 0,
      delivery_schedule_tier: null,
      tech_card: null,
      position: 0,
      is_active: true,
      flowwow_publish: false,
      flowwow_sub_category_id: null,
      flowwow_production_minutes: null,
      flowwow_width_cm: null,
      flowwow_height_cm: null,
      flowwow_excluded_ingredients: [],
      flowwow_stock: null,
      flowwow_min_order: null,
      flowwow_listings: [],
      option_groups: [],
    };
  }
  return {
    id: row.id,
    slug: row.slug,
    name_en: row.name_en,
    name_ka: row.name_ka,
    name_ru: row.name_ru,
    description_en: row.description_en,
    description_ka: row.description_ka,
    description_ru: row.description_ru,
    base_price: row.base_price,
    weight_kg: row.weight_kg,
    category: row.category,
    delivery_schedule_tier: row.delivery_schedule_tier,
    tech_card: row.tech_card,
    position: row.position,
    is_active: row.is_active,
    flowwow_publish: row.flowwow_publish,
    flowwow_sub_category_id: row.flowwow_sub_category_id,
    flowwow_production_minutes: row.flowwow_production_minutes,
    flowwow_width_cm: row.flowwow_width_cm,
    flowwow_height_cm: row.flowwow_height_cm,
    flowwow_excluded_ingredients: row.flowwow_excluded_ingredients,
    flowwow_stock: row.flowwow_stock,
    flowwow_min_order: row.flowwow_min_order,
    flowwow_listings: row.flowwow_listings,
    option_groups: row.option_groups.map((link) => ({
      option_group: link.option_group,
      position: link.position,
      is_required: link.is_required,
    })),
  };
}

function deletePreview(error: unknown): { labels: string[]; total: number } | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const body = error.parsed<{ related: { label: string }[]; related_total: number }>();
  if (body === null || !Array.isArray(body.related) || typeof body.related_total !== "number") return null;
  return {
    labels: body.related.map((row) => row.label),
    total: body.related_total,
  };
}

function displayName(row: SiteProductListItem, locale: SiteLocale): string {
  if (locale === "en") return row.name_en;
  if (locale === "ka") return row.name_ka;
  return row.name_ru;
}

function ProductListCard({
  row,
  locale,
  inactiveLabel,
  onOpen,
}: {
  row: SiteProductListItem;
  locale: SiteLocale;
  inactiveLabel: string;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="rounded-2xl border border-[var(--line)] bg-white p-4 text-left hover:bg-[var(--cream)]"
    >
      <div className="aspect-square w-full overflow-hidden bg-[var(--cream)]">
        {row.primary_image ? (
          <img
            src={row.primary_image.src}
            srcSet={row.primary_image.srcset}
            alt=""
            className="h-full w-full object-cover"
          />
        ) : null}
      </div>
      <div className="mt-3 flex items-start justify-between gap-2">
        <div>
          <p className="font-medium text-[var(--ink)]">{displayName(row, locale)}</p>
          <p className="text-sm text-[var(--muted-2)]">{row.category_name}</p>
        </div>
        {!row.is_active ? (
          <span className="rounded-full bg-[var(--cream)] px-2 py-0.5 text-xs text-[var(--muted-2)]">
            {inactiveLabel}
          </span>
        ) : null}
      </div>
      <p className="mt-2 text-sm text-[var(--ink)]">{row.base_price} GEL</p>
    </button>
  );
}

export function ProductsPanel() {
  const t = useTranslations("site");
  const canEdit = useCan("edit_catalog");
  const [locale, setLocale] = useState<SiteLocale>("ru");
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<number | undefined>(undefined);
  const visibility = useVisibility();
  const categories = useSiteCategories();
  const optionGroups = useSiteOptionGroups();
  const techCards = useSiteTechCards();
  const flowwowSubcategories = useSiteFlowwowSubcategories();
  const flowwowSettings = useSiteFlowwowSettings();
  const [flowwowFile, setFlowwowFile] = useState<File | null>(null);
  const [flowwowRemove, setFlowwowRemove] = useState(false);
  const [flowwowPreview, setFlowwowPreview] = useState<string | null>(null);
  const flowwowFileRef = useRef<HTMLInputElement>(null);
  const translate = useSiteTranslation();
  const products = useSiteProducts({ category: categoryFilter, search });
  const allCategories = categories.list.data ?? [];
  const visibleProducts = (products.list.data ?? []).filter((row) =>
    matchesVisibility(row.is_active, visibility),
  );
  const productGroups = allCategories.flatMap((category) => {
    const rows = visibleProducts.filter((row) => row.category === category.id);
    if (rows.length === 0) return [];
    return [{ id: category.id, label: category.name_ru || category.name_en, rows }];
  });
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState<ProductDraft | null>(null);
  const [imageError, setImageError] = useState<unknown>(null);
  const [deletePrompt, setDeletePrompt] = useState<{
    id: number;
    labels: string[];
    total: number;
  } | null>(null);
  const detail = useSiteProductDetail(editingId);
  const flushImagesRef = useRef<((targetId: number) => Promise<void>) | null>(null);

  const open = (row: SiteProductListItem | null) => {
    products.save.reset();
    products.remove.reset();
    translate.reset();
    setDeletePrompt(null);
    setFlowwowFile(null);
    setFlowwowRemove(false);
    setFlowwowPreview(null);
    if (row === null) {
      setEditingId(null);
      setDraft(draftFrom(null, categories.list.data ?? []));
      return;
    }
    setEditingId(row.id);
    setDraft(null);
  };

  const close = () => {
    setEditingId(null);
    setDraft(null);
    setDeletePrompt(null);
    setFlowwowFile(null);
    setFlowwowRemove(false);
    setFlowwowPreview(null);
  };

  const activeDraft = useMemo(() => {
    if (draft) return draft;
    if (detail.data) return draftFrom(detail.data, categories.list.data ?? []);
    return null;
  }, [draft, detail.data, categories.list.data]);

  const weightGroupSelected =
    activeDraft !== null &&
    activeDraft.option_groups.some((link) => {
      const group = (optionGroups.list.data ?? []).find((row) => row.id === link.option_group);
      if (group === undefined) return false;
      return isWeightOptionGroup([group.slug, group.name_en, group.name_ka, group.name_ru]);
    });

  const orderedOptionGroups = useMemo(() => {
    const groups = optionGroups.list.data ?? [];
    if (!activeDraft) return groups;
    const attached = new Set(activeDraft.option_groups.map((link) => link.option_group));
    const byId = new Map(groups.map((group) => [group.id, group]));
    return [
      ...activeDraft.option_groups.flatMap((link) => {
        const group = byId.get(link.option_group);
        return group ? [group] : [];
      }),
      ...groups.filter((group) => !attached.has(group.id)),
    ];
  }, [optionGroups.list.data, activeDraft]);

  const productDetail = detail.data;
  const flowwowShown = flowwowRemove
    ? null
    : (flowwowPreview ?? productDetail?.flowwow_image ?? null);
  const flowwowSubcategoryLocked = (productDetail?.flowwow_listings ?? []).some(
    (row) => row.flowwow_product_id !== null,
  );

  return (
    <div className="grid gap-6">
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <CardTitle>{t("products")}</CardTitle>
          {canEdit ? (
            <Button type="button" size="sm" onClick={() => open(null)}>
              <Plus className="mr-1 h-4 w-4" />
              {t("newProduct")}
            </Button>
          ) : null}
        </div>
        <div className="mt-4 grid items-end gap-3 sm:grid-cols-3">
          <Field label={t("search")}>
            <Input value={search} onChange={(event) => setSearch(event.target.value)} />
          </Field>
          <Field label={t("category")}>
            <SearchSelect
              options={[
                { value: "", label: t("allCategories") },
                ...allCategories.map((row) => ({
                  value: String(row.id),
                  label: row.name_ru || row.name_en,
                })),
              ]}
              value={categoryFilter === undefined ? "" : String(categoryFilter)}
              onChange={(value) => setCategoryFilter(value === "" ? undefined : Number(value))}
              placeholder={t("allCategories")}
              required={false}
              name={null}
              className=""
              onCreate={null}
              createPending={false}
              keepSelectedOnDigit={false}
            />
          </Field>
          <VisibilitySelect />
        </div>
        <QueryState isLoading={products.list.isLoading} isError={products.list.isError}>
          {categoryFilter === undefined ? (
            <div className="mt-4 grid gap-6">
              {productGroups.map((group) => (
                <section key={group.id}>
                  <h3 className="text-lg font-semibold text-[var(--ink)]">{group.label}</h3>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {group.rows.map((row) => (
                      <ProductListCard
                        key={row.id}
                        row={row}
                        locale={locale}
                        inactiveLabel={t("inactive")}
                        onOpen={() => open(row)}
                      />
                    ))}
                  </div>
                </section>
              ))}
            </div>
          ) : (
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {visibleProducts.map((row) => (
                <ProductListCard
                  key={row.id}
                  row={row}
                  locale={locale}
                  inactiveLabel={t("inactive")}
                  onOpen={() => open(row)}
                />
              ))}
            </div>
          )}
        </QueryState>
      </Card>

      {draft !== null || editingId !== null ? (
        <EditorDialog
          open
          onOpenChange={(value) => (value ? null : close())}
          onCancel={null}
          title={
            !activeDraft
              ? t("newProduct")
              : activeDraft.id === null
                ? t("newProduct")
                : activeDraft.slug
          }
          pending={products.save.isPending || (editingId !== null && detail.isLoading)}
          error={
            imageError ??
            products.save.error ??
            translate.error ??
            (deletePreview(products.remove.error) ? null : products.remove.error) ??
            detail.error
          }
          submitLabel={canEdit && activeDraft ? t("save") : null}
          onSubmit={() => {
            if (!activeDraft) return;
            const cards = flowwowCards(activeDraft, optionGroups.list.data ?? []);
            const body: SiteProductBody = {
              slug: activeDraft.slug,
              name_en: activeDraft.name_en,
              name_ka: activeDraft.name_ka,
              name_ru: activeDraft.name_ru,
              description_en: activeDraft.description_en,
              description_ka: activeDraft.description_ka,
              description_ru: activeDraft.description_ru,
              base_price: activeDraft.base_price,
              weight_kg: activeDraft.weight_kg,
              category: activeDraft.category,
              delivery_schedule_tier: activeDraft.delivery_schedule_tier,
              tech_card: activeDraft.tech_card,
              position: activeDraft.position,
              is_active: activeDraft.is_active,
              flowwow_publish: activeDraft.flowwow_publish,
              flowwow_sub_category_id: activeDraft.flowwow_sub_category_id,
              flowwow_production_minutes: activeDraft.flowwow_production_minutes,
              flowwow_width_cm: activeDraft.flowwow_width_cm,
              flowwow_height_cm: activeDraft.flowwow_height_cm,
              flowwow_excluded_ingredients: activeDraft.flowwow_excluded_ingredients,
              flowwow_stock: activeDraft.flowwow_stock,
              flowwow_min_order: activeDraft.flowwow_min_order,
              option_groups: activeDraft.option_groups,
              flowwow_listings: cards.map((card) => ({
                option: card.option,
                enabled: card.listing.enabled,
              })),
            };
            const flowwowFileToUpload = flowwowFile;
            const removeFlowwowImage = flowwowRemove;
            setImageError(null);
            void (async () => {
              const saved = await products.save.mutateAsync({ id: activeDraft.id, body });
              await flushImagesRef.current?.(saved.id);
              if (removeFlowwowImage && saved.flowwow_image) {
                await api.deleteSiteProductFlowwowImage(saved.id);
              }
              if (flowwowFileToUpload) {
                await api.uploadSiteProductFlowwowImage(saved.id, flowwowFileToUpload);
              }
              const shouldSync =
                body.flowwow_publish ||
                saved.flowwow_listings.some((row) => row.flowwow_product_id !== null);
              if (shouldSync) {
                await api.syncSiteProductFlowwow(saved.id);
              }
              setFlowwowFile(null);
              setFlowwowRemove(false);
              setFlowwowPreview(null);
              if (activeDraft.id === null) {
                setEditingId(saved.id);
                setDraft(null);
              } else {
                close();
              }
            })().catch((error: unknown) => setImageError(error));
          }}
          onDelete={
            canEdit && activeDraft !== null && activeDraft.id !== null
              ? () => {
                  const id = activeDraft.id as number;
                  setDeletePrompt(null);
                  products.remove.mutate(
                    { id, confirm: false },
                    {
                      onError: (error) => {
                        const preview = deletePreview(error);
                        if (preview) {
                          setDeletePrompt({ id, labels: preview.labels, total: preview.total });
                        }
                      },
                    },
                  );
                }
              : null
          }
          deletePending={products.remove.isPending}
          headerAction={
            activeDraft !== null && activeDraft.id !== null ? (
              <Button type="button" size="sm" variant="outline" asChild>
                <Link href={`/order/${activeDraft.slug}`} target="_blank">
                  <ExternalLink className="mr-1 h-4 w-4" />
                  {t("openOnSite")}
                </Link>
              </Button>
            ) : null
          }
          below={null}
        >
          {!activeDraft ? (
            <p className="text-sm text-[var(--muted-2)]">{t("loading")}</p>
          ) : (
          <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <LocaleTabs locale={locale} onChange={setLocale} labels={{ en: "EN", ka: "KA", ru: "RU" }} />
            {canEdit ? (
              <TranslateFieldsButton
                label={t("translateFields")}
                pending={translate.isPending}
                disabled={Object.keys(filledFields(activeDraft, locale, PRODUCT_FIELDS)).length === 0}
                onClick={() => {
                  const source = locale;
                  translate.mutate(
                    {
                      language: source,
                      items: [
                        {
                          key: "product",
                          kind: "product",
                          id: activeDraft.id,
                          fields: filledFields(activeDraft, source, PRODUCT_FIELDS),
                        },
                      ],
                    },
                    {
                      onSuccess: (result) => {
                        const item = result.items.find((row) => row.key === "product");
                        if (!item) return;
                        const patch = applyTranslatedFields(item.fields, source);
                        setDraft((row) => ({ ...(row ?? activeDraft), ...patch }));
                      },
                    },
                  );
                }}
              />
            ) : null}
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label={t("name")}>
              <Input
                required={!hasAnyValue(activeDraft, "name")}
                name={`name_${locale}`}
                value={activeDraft[`name_${locale}`]}
                onChange={(event) => {
                  const value = event.target.value;
                  setDraft((row) => {
                    const base = row ?? activeDraft;
                    const next = { ...base, [`name_${locale}`]: value };
                    if (locale === "en" && base.id === null && base.slug === slugify(base.name_en)) {
                      next.slug = slugify(value);
                    }
                    return next;
                  });
                }}
              />
            </Field>
            <Field label={t("slug")}>
              <Input
                name="slug"
                required
                value={activeDraft.slug}
                onChange={(event) =>
                  setDraft((row) => ({ ...(row ?? activeDraft), slug: event.target.value }))
                }
              />
            </Field>
            <Field label={t("category")} className="sm:col-span-2">
              <SearchSelect
                options={(categories.list.data ?? []).map((row) => ({
                  value: String(row.id),
                  label: row.name_ru || row.name_en,
                }))}
                value={activeDraft.category === 0 ? "" : String(activeDraft.category)}
                onChange={(value) =>
                  setDraft((row) => ({
                    ...(row ?? activeDraft),
                    category: Number(value),
                  }))
                }
                placeholder={t("category")}
                required={true}
                name="category"
                className=""
                onCreate={null}
                createPending={false}
                keepSelectedOnDigit={false}
              />
            </Field>
            <Field label={t("description")} className="sm:col-span-2">
              <Textarea
                rows={4}
                value={activeDraft[`description_${locale}`]}
                onChange={(event) =>
                  setDraft((row) => ({
                    ...(row ?? activeDraft),
                    [`description_${locale}`]: event.target.value,
                  }))
                }
              />
            </Field>
            <Field label={t("price")}>
              <Input
                name="base_price"
                required
                inputMode="decimal"
                value={activeDraft.base_price}
                onChange={(event) =>
                  setDraft((row) => ({ ...(row ?? activeDraft), base_price: event.target.value }))
                }
              />
            </Field>
            {weightGroupSelected ? null : (
              <Field label={t("weightKg")}>
                <Input
                  name="weight_kg"
                  inputMode="decimal"
                  value={activeDraft.weight_kg ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      weight_kg: event.target.value === "" ? null : event.target.value,
                    }))
                  }
                />
              </Field>
            )}
            <Field label={t("position")}>
              <Input
                type="number"
                value={activeDraft.position}
                onChange={(event) =>
                  setDraft((row) => ({
                    ...(row ?? activeDraft),
                    position: Number(event.target.value),
                  }))
                }
              />
            </Field>
            <Field label={t("deliveryTier")}>
              <DeliveryTierSelect
                allowEmpty
                value={activeDraft.delivery_schedule_tier}
                onChange={(value) =>
                  setDraft((row) => ({ ...(row ?? activeDraft), delivery_schedule_tier: value }))
                }
              />
            </Field>
            <Field label={t("techCard")}>
              <SearchSelect
                options={[
                  { value: "", label: t("noTechCard") },
                  ...(techCards.data ?? []).map((row) => ({ value: String(row.id), label: row.name })),
                ]}
                value={activeDraft.tech_card === null ? "" : String(activeDraft.tech_card)}
                onChange={(value) =>
                  setDraft((row) => ({
                    ...(row ?? activeDraft),
                    tech_card: value === "" ? null : Number(value),
                  }))
                }
                placeholder={t("noTechCard")}
                required={false}
                name={null}
                className=""
                onCreate={null}
                createPending={false}
                keepSelectedOnDigit={false}
              />
            </Field>
            <CheckboxField
              label={t("active")}
              checked={activeDraft.is_active}
              onChange={(checked) =>
                setDraft((row) => ({ ...(row ?? activeDraft), is_active: checked }))
              }
            />
          </div>
          <div className="mt-6 grid gap-3">
            <p className="font-medium text-[var(--ink)]">{t("optionGroups")}</p>
            {orderedOptionGroups.map((group) => {
              const link = activeDraft.option_groups.find((row) => row.option_group === group.id);
              const enabled = link !== undefined;
              return (
                <div
                  key={group.id}
                  className="flex flex-wrap items-center gap-3 rounded-2xl border border-[var(--line)] px-3 py-2"
                >
                  <CheckboxField
                    label={group.name_ru || group.name_en}
                    checked={enabled}
                    onChange={(checked) => {
                      setDraft((row) => {
                        const base = row ?? activeDraft;
                        if (!checked) {
                          return {
                            ...base,
                            option_groups: base.option_groups.filter(
                              (item) => item.option_group !== group.id,
                            ),
                          };
                        }
                        if (base.option_groups.some((item) => item.option_group === group.id)) {
                          return base;
                        }
                        return {
                          ...base,
                          option_groups: [
                            ...base.option_groups,
                            {
                              option_group: group.id,
                              position: base.option_groups.length,
                              is_required: null,
                            },
                          ],
                        };
                      });
                    }}
                  />
                  {enabled ? (
                    <CheckboxField
                      label={t("requiredOverride")}
                      checked={link?.is_required === true}
                      onChange={(checked) =>
                        setDraft((row) => {
                          const base = row ?? activeDraft;
                          return {
                            ...base,
                            option_groups: base.option_groups.map((item) =>
                              item.option_group === group.id
                                ? { ...item, is_required: checked ? true : null }
                                : item,
                            ),
                          };
                        })
                      }
                    />
                  ) : null}
                </div>
              );
            })}
          </div>
          <div className="mt-8 grid gap-4 border-t border-[var(--line)] pt-6">
            <p className="font-medium text-[var(--ink)]">{t("flowwow")}</p>
            <CheckboxField
              label={t("flowwowPublish")}
              checked={activeDraft.flowwow_publish}
              onChange={(checked) =>
                setDraft((row) => ({ ...(row ?? activeDraft), flowwow_publish: checked }))
              }
            />
            <Field label={t("flowwowImage")}>
              <p className="mb-2 text-sm text-[var(--muted-2)]">{t("flowwowImageHint")}</p>
              {flowwowShown ? (
                <img src={flowwowShown} alt="" className="mb-2 h-32 w-32 rounded-xl object-cover" />
              ) : null}
              <input
                ref={flowwowFileRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0] ?? null;
                  setFlowwowFile(file);
                  setFlowwowRemove(false);
                  setFlowwowPreview(file ? URL.createObjectURL(file) : null);
                  event.target.value = "";
                }}
              />
              <div className="flex gap-2">
                <Button type="button" size="sm" variant="outline" onClick={() => flowwowFileRef.current?.click()}>
                  {t("uploadImage")}
                </Button>
                {flowwowShown ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setFlowwowFile(null);
                      setFlowwowPreview(null);
                      setFlowwowRemove(true);
                    }}
                  >
                    {t("removeImage")}
                  </Button>
                ) : null}
              </div>
            </Field>
            <Field label={t("flowwowSubcategory")}>
              <fieldset disabled={flowwowSubcategoryLocked} className="min-w-0 border-0 p-0">
                <SearchSelect
                  options={(flowwowSubcategories.data ?? []).map((row) => ({
                    value: String(row.sub_category_id),
                    label: `${row.category_name} / ${row.name}`,
                  }))}
                  value={
                    activeDraft.flowwow_sub_category_id === null
                      ? ""
                      : String(activeDraft.flowwow_sub_category_id)
                  }
                  onChange={(value) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_sub_category_id: value === "" ? null : Number(value),
                    }))
                  }
                  placeholder={t("flowwowSubcategory")}
                  required={false}
                  name={null}
                  className=""
                  onCreate={null}
                  createPending={false}
                  keepSelectedOnDigit={false}
                />
              </fieldset>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("flowwowProductionMinutes")}>
                <Input
                  inputMode="numeric"
                  value={activeDraft.flowwow_production_minutes ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_production_minutes: optionalNumber(event.target.value),
                    }))
                  }
                />
              </Field>
              <Field label={t("flowwowStock")}>
                <Input
                  inputMode="numeric"
                  value={activeDraft.flowwow_stock ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_stock: optionalNumber(event.target.value),
                    }))
                  }
                />
              </Field>
              <Field label={t("flowwowWidth")}>
                <Input
                  inputMode="numeric"
                  value={activeDraft.flowwow_width_cm ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_width_cm: optionalNumber(event.target.value),
                    }))
                  }
                />
              </Field>
              <Field label={t("flowwowHeight")}>
                <Input
                  inputMode="numeric"
                  value={activeDraft.flowwow_height_cm ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_height_cm: optionalNumber(event.target.value),
                    }))
                  }
                />
              </Field>
              <Field label={t("flowwowMinOrder")}>
                <Input
                  inputMode="numeric"
                  value={activeDraft.flowwow_min_order ?? ""}
                  onChange={(event) =>
                    setDraft((row) => ({
                      ...(row ?? activeDraft),
                      flowwow_min_order: optionalNumber(event.target.value),
                    }))
                  }
                />
              </Field>
            </div>
            <Field label={t("flowwowComposition")}>
              <p className="mb-2 text-sm text-[var(--muted-2)]">{t("flowwowCompositionHint")}</p>
              <div className="flex flex-wrap gap-2">
                {(productDetail?.flowwow_ingredients ?? []).map((ingredient) => {
                  const excluded = activeDraft.flowwow_excluded_ingredients.includes(ingredient.id);
                  return (
                    <button
                      key={ingredient.id}
                      type="button"
                      onClick={() =>
                        setDraft((row) => {
                          const base = row ?? activeDraft;
                          const ids = base.flowwow_excluded_ingredients.includes(ingredient.id)
                            ? base.flowwow_excluded_ingredients.filter((id) => id !== ingredient.id)
                            : [...base.flowwow_excluded_ingredients, ingredient.id];
                          return { ...base, flowwow_excluded_ingredients: ids };
                        })
                      }
                      className={
                        excluded
                          ? "rounded-full bg-[var(--cream)] px-2.5 py-1 text-sm text-[var(--muted-2)] line-through"
                          : "rounded-full bg-[var(--cream)] px-2.5 py-1 text-sm text-[var(--ink)]"
                      }
                    >
                      {ingredient.name}
                    </button>
                  );
                })}
              </div>
              <p className="mt-2 text-sm text-[var(--ink)]">
                {(productDetail?.flowwow_ingredients ?? [])
                  .filter((ingredient) => !activeDraft.flowwow_excluded_ingredients.includes(ingredient.id))
                  .map((ingredient) => ingredient.name)
                  .join(", ")}
              </p>
            </Field>
            <div className="grid gap-3">
              {flowwowCards(activeDraft, optionGroups.list.data ?? []).map((card, _index, allCards) => (
                <div
                  key={card.option ?? "base"}
                  className="grid gap-1 rounded-2xl border border-[var(--line)] px-3 py-2"
                >
                  <CheckboxField
                    label={card.label || t("flowwowCard")}
                    checked={card.listing.enabled}
                    disabled={
                      card.listing.enabled &&
                      allCards.filter((item) => item.listing.enabled).length === 1
                    }
                    onChange={(checked) =>
                      setDraft((row) => {
                        const base = row ?? activeDraft;
                        const cards = flowwowCards(base, optionGroups.list.data ?? []);
                        return {
                          ...base,
                          flowwow_listings: cards.map((item) =>
                            item.option === card.option
                              ? { ...item.listing, option: item.option, enabled: checked }
                              : item.listing,
                          ),
                        };
                      })
                    }
                  />
                  <p className="text-sm text-[var(--ink)]">
                    {t("flowwowPrice", {
                      price: flowwowPrice(
                        activeDraft.base_price,
                        card.priceDelta,
                        flowwowSettings.query.data?.markup_percent ?? "0",
                      ),
                    })}
                  </p>
                  {card.listing.flowwow_product_id !== null ? (
                    <p className="text-sm text-[var(--muted-2)]">#{card.listing.flowwow_product_id}</p>
                  ) : null}
                  {card.listing.synced_at ? (
                    <p className="text-sm text-[var(--muted-2)]">{card.listing.synced_at}</p>
                  ) : null}
                  {card.listing.last_error ? (
                    <p className="text-sm text-red-700">{card.listing.last_error}</p>
                  ) : null}
                </div>
              ))}
            </div>
          </div>
          <div className="mt-8 border-t border-[var(--line)] pt-6">
            <ProductImagesEditor
              productId={activeDraft.id}
              images={productDetail?.images ?? []}
              productName={activeDraft[`name_${locale}`]}
              price={activeDraft.base_price}
              canEdit={canEdit}
              onRefresh={() => detail.refetch()}
              flushRef={flushImagesRef}
            />
          </div>
          {deletePrompt !== null ? (
            <div className="mt-6 grid gap-3 rounded-2xl border border-[var(--line)] p-4">
              {deletePrompt.total > 0 ? (
                <>
                  <p className="font-medium text-[var(--ink)]">{t("deleteRelatedTitle")}</p>
                  <ul className="grid gap-1 text-sm text-[var(--ink)]">
                    {deletePrompt.labels.map((label, index) => (
                      <li key={`${label}-${index}`}>{label}</li>
                    ))}
                  </ul>
                  {deletePrompt.total > deletePrompt.labels.length ? (
                    <p className="text-sm text-[var(--muted-2)]">
                      {t("deleteRelatedMore", {
                        count: deletePrompt.total - deletePrompt.labels.length,
                      })}
                    </p>
                  ) : null}
                  <p className="text-sm text-[var(--ink)]">{t("deleteRelatedConfirm")}</p>
                </>
              ) : (
                <p className="text-sm text-[var(--ink)]">{t("deleteConfirmQuestion")}</p>
              )}
              <div className="flex gap-2">
                <Button
                  type="button"
                  onClick={() =>
                    products.remove.mutate(
                      { id: deletePrompt.id, confirm: true },
                      { onSuccess: close },
                    )
                  }
                  disabled={products.remove.isPending}
                >
                  {products.remove.isPending ? <Spinner className="h-4 w-4" /> : t("confirmDelete")}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setDeletePrompt(null)}
                  disabled={products.remove.isPending}
                >
                  {t("cancelDelete")}
                </Button>
              </div>
            </div>
          ) : null}
          </>
          )}
        </EditorDialog>
      ) : null}
    </div>
  );
}
