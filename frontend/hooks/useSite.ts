"use client";

import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { usePathname, useRouter } from "@/i18n/navigation";
import { api } from "@/lib/api";
import type {
  SiteCategoryBody,
  SiteCategoryLandingBody,
  SiteFlowwowSettings,
  SiteOptionGroupBody,
  SiteProductBody,
  SiteTranslationBody,
} from "@/lib/api/site-schemas";

export type SiteVisibility = "active" | "hidden" | "all";

export function useVisibility(): SiteVisibility {
  const searchParams = useSearchParams();
  const value = searchParams.get("visibility");
  if (value === "hidden" || value === "all") return value;
  return "active";
}

export function useSetVisibility(): (value: SiteVisibility) => void {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  return (value: SiteVisibility) => {
    const params = new URLSearchParams(searchParams.toString());
    if (value === "active") params.delete("visibility");
    else params.set("visibility", value);
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  };
}

export function matchesVisibility(isActive: boolean, visibility: SiteVisibility): boolean {
  if (visibility === "all") return true;
  if (visibility === "hidden") return !isActive;
  return isActive;
}

function useInvalidateSite() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["site"] });
}

function useSiteResource<T, B>(
  key: readonly string[],
  resource: {
    list: () => Promise<T[]>;
    get: (id: number) => Promise<T>;
    create: (body: B) => Promise<T>;
    update: (id: number, body: B) => Promise<T>;
    remove: (id: number) => Promise<void>;
  },
) {
  const invalidate = useInvalidateSite();
  const list = useQuery({ queryKey: key, queryFn: () => resource.list() });
  const save = useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: B }) =>
      id === null ? resource.create(body) : resource.update(id, body),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: number) => resource.remove(id),
    onSuccess: invalidate,
  });
  return { list, save, remove };
}

export function useSiteCategories() {
  return useSiteResource(["site", "categories"], api.siteCategories);
}

export function useSiteCategoryLandings() {
  return useSiteResource(["site", "category-landings"], api.siteCategoryLandings);
}

export function useSiteOptionGroups() {
  return useSiteResource(["site", "option-groups"], api.siteOptionGroups);
}

export function useSiteProducts(filters: { category?: number; search?: string }) {
  const invalidate = useInvalidateSite();
  const list = useQuery({
    queryKey: ["site", "products", filters.category ?? null, filters.search ?? ""],
    queryFn: () => api.listSiteProducts(filters),
  });
  const save = useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: SiteProductBody }) =>
      id === null ? api.createSiteProduct(body) : api.updateSiteProduct(id, body),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: ({ id, confirm }: { id: number; confirm: boolean }) =>
      api.deleteSiteProduct(id, confirm),
    onSuccess: invalidate,
  });
  return { list, save, remove };
}

export function useSiteProductDetail(id: number | null) {
  return useQuery({
    queryKey: ["site", "products", "detail", id],
    queryFn: () => api.getSiteProduct(id as number),
    enabled: id !== null,
  });
}

export function useSiteModifiers() {
  return useQuery({
    queryKey: ["site", "modifiers"],
    queryFn: () => api.listSiteModifiers(),
  });
}

export function useSiteTechCards() {
  return useQuery({
    queryKey: ["site", "tech-cards"],
    queryFn: () => api.listSiteTechCards(),
  });
}

export function useSiteFlowwowSettings() {
  const invalidate = useInvalidateSite();
  const query = useQuery({
    queryKey: ["site", "flowwow-settings"],
    queryFn: () => api.getSiteFlowwowSettings(),
  });
  const save = useMutation({
    mutationFn: (body: SiteFlowwowSettings) => api.updateSiteFlowwowSettings(body),
    onSuccess: invalidate,
  });
  return { query, save };
}

export function useSiteFlowwowSubcategories() {
  return useQuery({
    queryKey: ["site", "flowwow-subcategories"],
    queryFn: () => api.listSiteFlowwowSubcategories(),
  });
}

export function useSiteTranslation() {
  return useMutation({
    mutationFn: (body: SiteTranslationBody) => api.translateSite(body),
  });
}

export function useSiteCategoryImageUpload() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => api.uploadSiteCategoryImage(id, file),
    onSuccess: invalidate,
  });
}

export function useSiteCategoryImageDelete() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: (id: number) => api.deleteSiteCategoryImage(id),
    onSuccess: invalidate,
  });
}

export function useSiteCategoryLandingImageUpload() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => api.uploadSiteCategoryLandingImage(id, file),
    onSuccess: invalidate,
  });
}

export function useSiteCategoryLandingImageDelete() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: (id: number) => api.deleteSiteCategoryLandingImage(id),
    onSuccess: invalidate,
  });
}

export function useSiteOptionImageUpload() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => api.uploadSiteOptionImage(id, file),
    onSuccess: invalidate,
  });
}

export function useSiteOptionImageDelete() {
  const invalidate = useInvalidateSite();
  return useMutation({
    mutationFn: (id: number) => api.deleteSiteOptionImage(id),
    onSuccess: invalidate,
  });
}

export function useSiteProductImages(productId: number | null) {
  const invalidate = useInvalidateSite();
  const upload = useMutation({
    mutationFn: ({
      targetId,
      file,
      fields,
    }: {
      targetId: number;
      file: File;
      fields: {
        alt_en?: string;
        alt_ka?: string;
        alt_ru?: string;
        crop_left?: number | null;
        crop_top?: number | null;
        crop_size?: number | null;
      };
    }) => api.uploadSiteProductImage(targetId, file, fields),
    onSuccess: invalidate,
  });
  const patch = useMutation({
    mutationFn: ({
      imageId,
      body,
    }: {
      imageId: number;
      body: {
        position?: number;
        alt_en?: string;
        alt_ka?: string;
        alt_ru?: string;
        crop_left?: number | null;
        crop_top?: number | null;
        crop_size?: number | null;
      };
    }) => api.patchSiteProductImage(productId as number, imageId, body),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (imageId: number) => api.deleteSiteProductImage(productId as number, imageId),
    onSuccess: invalidate,
  });
  const reorder = useMutation({
    mutationFn: (ids: number[]) => api.reorderSiteProductImages(productId as number, ids),
    onSuccess: invalidate,
  });
  return { upload, patch, remove, reorder };
}
