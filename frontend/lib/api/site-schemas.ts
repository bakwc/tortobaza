import { z } from "zod";

import { ResponsiveImageSchema } from "./types";

const blankString = z
  .string()
  .nullable()
  .transform((value) => value ?? "");

export const DeliveryScheduleTierSchema = z.enum([
  "all_day",
  "express",
  "same_day",
  "next_day",
  "plus_2",
  "plus_3",
]);

export const SiteCategoryImageSchema = z.object({
  preview: ResponsiveImageSchema.nullable(),
});

export const SiteCategorySchema = z.object({
  id: z.number(),
  slug: z.string(),
  name_en: blankString,
  name_ka: blankString,
  name_ru: blankString,
  page_slug_en: blankString,
  page_slug_ka: blankString,
  page_slug_ru: blankString,
  page_heading_en: blankString,
  page_heading_ka: blankString,
  page_heading_ru: blankString,
  page_description_en: blankString,
  page_description_ka: blankString,
  page_description_ru: blankString,
  seo_title_en: blankString,
  seo_title_ka: blankString,
  seo_title_ru: blankString,
  seo_description_en: blankString,
  seo_description_ka: blankString,
  seo_description_ru: blankString,
  image: SiteCategoryImageSchema.nullable(),
  position: z.number(),
  is_active: z.boolean(),
  delivery_schedule_tier: DeliveryScheduleTierSchema,
  flowwow_sub_category_id: z.number().nullable(),
  updated_at: z.string(),
});

export const SiteCategoryLandingSchema = z.object({
  id: z.number(),
  slug: z.string(),
  sources: z.array(z.number()),
  source_names: z.array(blankString),
  page_slug_en: blankString,
  page_slug_ka: blankString,
  page_slug_ru: blankString,
  page_heading_en: blankString,
  page_heading_ka: blankString,
  page_heading_ru: blankString,
  page_description_en: blankString,
  page_description_ka: blankString,
  page_description_ru: blankString,
  seo_title_en: blankString,
  seo_title_ka: blankString,
  seo_title_ru: blankString,
  seo_description_en: blankString,
  seo_description_ka: blankString,
  seo_description_ru: blankString,
  image: SiteCategoryImageSchema.nullable(),
  is_active: z.boolean(),
  updated_at: z.string(),
});

export const SiteCroppedImageSchema = z.object({
  original: ResponsiveImageSchema,
  cropped: ResponsiveImageSchema,
  width: z.number(),
  height: z.number(),
  crop_left: z.number().nullable(),
  crop_top: z.number().nullable(),
  crop_size: z.number().nullable(),
});

export const SiteOptionSchema = z.object({
  id: z.number(),
  name_en: blankString,
  name_ka: blankString,
  name_ru: blankString,
  price_delta: z.string(),
  weight_kg: z.string().nullable(),
  tech_card: z.number().nullable(),
  position: z.number(),
  is_active: z.boolean(),
  crop_left: z.number().nullable(),
  crop_top: z.number().nullable(),
  crop_size: z.number().nullable(),
  modifiers: z.array(z.number()),
  image: SiteCroppedImageSchema.nullable(),
});

export const SiteModifierChoiceSchema = z.object({
  id: z.number(),
  name: z.string(),
  group_name: z.string(),
  group_selection_type: z.enum(["single", "multi"]),
  is_active: z.boolean(),
});

export const SiteOptionGroupSchema = z.object({
  id: z.number(),
  slug: z.string(),
  name_en: blankString,
  name_ka: blankString,
  name_ru: blankString,
  selection_type: z.enum(["single", "multi"]),
  is_required_default: z.boolean(),
  affects_production: z.boolean(),
  flowwow_role: z.enum(["none", "weight", "filling"]),
  min_selections: z.number(),
  max_selections: z.number().nullable(),
  options: z.array(SiteOptionSchema),
});

export const SiteProductImageSchema = z.object({
  id: z.number(),
  position: z.number(),
  alt_en: blankString,
  alt_ka: blankString,
  alt_ru: blankString,
  crop_left: z.number().nullable(),
  crop_top: z.number().nullable(),
  crop_size: z.number().nullable(),
  image: SiteCroppedImageSchema,
});

export const SiteProductOptionGroupSchema = z.object({
  option_group: z.number(),
  option_group_name: blankString,
  position: z.number(),
  is_required: z.boolean().nullable(),
});

export const SiteFlowwowListingSchema = z.object({
  option: z.number().nullable(),
  enabled: z.boolean(),
  offer_id: z.string(),
  flowwow_product_id: z.number().nullable(),
  last_error: z.string(),
  synced_at: z.string().nullable(),
});

export const SiteFlowwowIngredientSchema = z.object({
  id: z.number(),
  name: z.string(),
});

export const SiteFlowwowSettingsSchema = z.object({
  markup_percent: z.string(),
});

export const SiteFlowwowSubcategorySchema = z.object({
  sub_category_id: z.number(),
  category_id: z.number(),
  category_name: z.string(),
  name: z.string(),
});

export const SiteProductListItemSchema = z.object({
  id: z.number(),
  slug: z.string(),
  name_en: blankString,
  name_ka: blankString,
  name_ru: blankString,
  base_price: z.string(),
  category: z.number(),
  category_name: blankString,
  position: z.number(),
  is_active: z.boolean(),
  primary_image: ResponsiveImageSchema.nullable(),
});

export const SiteProductSchema = z.object({
  id: z.number(),
  slug: z.string(),
  name_en: blankString,
  name_ka: blankString,
  name_ru: blankString,
  description_en: blankString,
  description_ka: blankString,
  description_ru: blankString,
  base_price: z.string(),
  weight_kg: z.string().nullable(),
  category: z.number(),
  category_name: blankString,
  delivery_schedule_tier: DeliveryScheduleTierSchema.nullable(),
  tech_card: z.number().nullable(),
  tech_card_name: z.string().nullable(),
  position: z.number(),
  is_active: z.boolean(),
  flowwow_publish: z.boolean(),
  flowwow_image: z.string().nullable(),
  flowwow_production_minutes: z.number().nullable(),
  flowwow_width_cm: z.number().nullable(),
  flowwow_height_cm: z.number().nullable(),
  flowwow_excluded_ingredients: z.array(z.number()),
  flowwow_ingredients: z.array(SiteFlowwowIngredientSchema),
  flowwow_stock: z.number().nullable(),
  flowwow_min_order: z.number().nullable(),
  flowwow_listings: z.array(SiteFlowwowListingSchema),
  created_at: z.string(),
  option_groups: z.array(SiteProductOptionGroupSchema),
  images: z.array(SiteProductImageSchema),
});

export const SiteTechCardChoiceSchema = z.object({
  id: z.number(),
  name: z.string(),
});

const SiteTranslatedTextSchema = z.object({
  en: z.string(),
  ka: z.string(),
  ru: z.string(),
});

export const SiteTranslationSchema = z.object({
  items: z.array(
    z.object({
      key: z.string(),
      fields: z.record(z.string(), SiteTranslatedTextSchema),
    }),
  ),
});

export type SiteTranslation = z.infer<typeof SiteTranslationSchema>;
export type SiteTranslationKind =
  | "category"
  | "categorylanding"
  | "product"
  | "optiongroup"
  | "option"
  | "productimage";
export type SiteTranslationBody = {
  language: "en" | "ka" | "ru";
  items: Array<{
    key: string;
    kind: SiteTranslationKind;
    id: number | null;
    fields: Record<string, string>;
  }>;
};
export type SiteCategory = z.infer<typeof SiteCategorySchema>;
export type SiteCategoryLanding = z.infer<typeof SiteCategoryLandingSchema>;
export type SiteOptionGroup = z.infer<typeof SiteOptionGroupSchema>;
export type SiteOption = z.infer<typeof SiteOptionSchema>;
export type SiteModifierChoice = z.infer<typeof SiteModifierChoiceSchema>;
export type SiteProductListItem = z.infer<typeof SiteProductListItemSchema>;
export type SiteProduct = z.infer<typeof SiteProductSchema>;
export type SiteFlowwowListing = z.infer<typeof SiteFlowwowListingSchema>;
export type SiteFlowwowSettings = z.infer<typeof SiteFlowwowSettingsSchema>;
export type SiteFlowwowSubcategory = z.infer<typeof SiteFlowwowSubcategorySchema>;
export type SiteProductImage = z.infer<typeof SiteProductImageSchema>;
export type SiteCroppedImage = z.infer<typeof SiteCroppedImageSchema>;
export type SiteTechCardChoice = z.infer<typeof SiteTechCardChoiceSchema>;
export type DeliveryScheduleTier = z.infer<typeof DeliveryScheduleTierSchema>;

export type SiteCategoryBody = Omit<SiteCategory, "id" | "image" | "updated_at">;
export type SiteCategoryLandingBody = Omit<
  SiteCategoryLanding,
  "id" | "source_names" | "image" | "updated_at"
>;
export type SiteOptionGroupBody = Omit<SiteOptionGroup, "id" | "options"> & {
  options: Array<
    Omit<SiteOption, "id" | "image"> & {
      id?: number | null;
    }
  >;
};
export type SiteProductBody = Omit<
  SiteProduct,
  | "id"
  | "category_name"
  | "tech_card_name"
  | "created_at"
  | "images"
  | "option_groups"
  | "flowwow_image"
  | "flowwow_ingredients"
  | "flowwow_listings"
> & {
  option_groups: Array<{
    option_group: number;
    position: number;
    is_required: boolean | null;
  }>;
  flowwow_listings: Array<{
    option: number | null;
    enabled: boolean;
  }>;
};
