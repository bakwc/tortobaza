"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Resource } from "@/lib/api/endpoints";
import type { StockComponentBody, TechCardBody } from "@/lib/api/types";

const STOCK_KEYS = [["menu"], ["inventory"]] as const;

function useInvalidateStock() {
  const qc = useQueryClient();
  return () => {
    for (const key of STOCK_KEYS) {
      qc.invalidateQueries({ queryKey: key });
    }
  };
}

function useResource<T, B>(key: readonly string[], resource: Resource<T, B>) {
  const invalidate = useInvalidateStock();
  const list = useQuery<T[]>({ queryKey: key, queryFn: () => resource.list() });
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

export function useIngredientCategories() {
  return useResource(["menu", "ingredient-categories"], api.menuIngredientCategories);
}

export function useIngredients() {
  const invalidate = useInvalidateStock();
  const ingredients = useResource(["menu", "ingredients"], api.menuIngredients);
  const assignCategory = useMutation({
    mutationFn: ({ ids, category }: { ids: number[]; category: number | null }) =>
      api.assignIngredientCategory(ids, category),
    onSuccess: invalidate,
  });
  const setInventoryBlank = useMutation({
    mutationFn: ({ ids, inInventoryBlank }: { ids: number[]; inInventoryBlank: boolean }) =>
      api.setIngredientInventoryBlank(ids, inInventoryBlank),
    onSuccess: invalidate,
  });
  const recomputeCost = useMutation({
    mutationFn: (id: number) => api.recomputeIngredientCost(id),
    onSuccess: invalidate,
  });
  return { ...ingredients, assignCategory, setInventoryBlank, recomputeCost };
}

export function useSemiProductCategories() {
  return useResource(["menu", "semi-product-categories"], api.menuSemiProductCategories);
}

export function useSemiProducts() {
  const invalidate = useInvalidateStock();
  const semiProducts = useResource(["menu", "semi-products"], api.menuSemiProducts);
  const assignCategory = useMutation({
    mutationFn: ({ ids, category }: { ids: number[]; category: number | null }) =>
      api.assignSemiProductCategory(ids, category),
    onSuccess: invalidate,
  });
  const clone = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => api.cloneSemiProduct(id, name),
    onSuccess: invalidate,
  });
  return { ...semiProducts, assignCategory, clone };
}

export function useModifierGroups() {
  return useResource(["menu", "modifier-groups"], api.menuModifierGroups);
}

export function useTechCardCategories() {
  return useResource(["menu", "tech-card-categories"], api.menuTechCardCategories);
}

export function useTechCardImport() {
  return useMutation({
    mutationFn: (file: File) => api.importTechCard(file),
  });
}

export function useTechCardDrafts() {
  return useQuery({
    queryKey: ["menu", "tech-card-drafts"],
    queryFn: () => api.menuTechCardDrafts(),
  });
}

export function useTechCardList() {
  const invalidate = useInvalidateStock();
  const list = useQuery({
    queryKey: ["menu", "tech-cards-lite"],
    queryFn: () => api.menuTechCardsLite(),
  });
  const save = useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: TechCardBody }) =>
      id === null ? api.menuTechCards.create(body) : api.menuTechCards.update(id, body),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.menuTechCards.remove(id),
    onSuccess: invalidate,
  });
  const assignCategory = useMutation({
    mutationFn: ({ ids, category }: { ids: number[]; category: number | null }) =>
      api.assignTechCardCategory(ids, category),
    onSuccess: invalidate,
  });
  const clone = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => api.cloneTechCard(id, name),
    onSuccess: invalidate,
  });
  return { list, save, remove, assignCategory, clone };
}

export function useTechCard(id: number | null) {
  return useQuery({
    queryKey: ["menu", "tech-card", id],
    queryFn: () => api.menuTechCards.get(id as number),
    enabled: id !== null,
  });
}

export function useTechCards() {
  const invalidate = useInvalidateStock();
  const techCards = useResource(["menu", "tech-cards"], api.menuTechCards);
  const assignCategory = useMutation({
    mutationFn: ({ ids, category }: { ids: number[]; category: number | null }) =>
      api.assignTechCardCategory(ids, category),
    onSuccess: invalidate,
  });
  return { ...techCards, assignCategory };
}

export function useTechCardImages() {
  const invalidate = useInvalidateStock();
  const upload = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => api.uploadTechCardImage(id, file),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: ({ id, imageId }: { id: number; imageId: number }) => api.deleteTechCardImage(id, imageId),
    onSuccess: invalidate,
  });
  return { upload, remove };
}

export function useSemiProductImages() {
  const invalidate = useInvalidateStock();
  const upload = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => api.uploadSemiProductImage(id, file),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: ({ id, imageId }: { id: number; imageId: number }) => api.deleteSemiProductImage(id, imageId),
    onSuccess: invalidate,
  });
  return { upload, remove };
}

export function useSuppliers() {
  return useResource(["inventory", "suppliers"], api.inventorySuppliers);
}

export function useSupplies() {
  return useResource(["inventory", "supplies"], api.inventorySupplies);
}

export function useSupplyReceiptUpload() {
  return useMutation({
    mutationFn: (file: File) => api.uploadSupplyReceipt(file),
  });
}

export function useProductions() {
  return useResource(["inventory", "productions"], api.inventoryProductions);
}

export function useFinishedProductions() {
  return useResource(["inventory", "finished-productions"], api.inventoryFinishedProductions);
}

export function useProducers(enabled: boolean) {
  return useQuery({
    queryKey: ["inventory", "producers"],
    queryFn: () => api.inventoryProducers(),
    enabled,
  });
}

export function useFinishedGoods() {
  return useQuery({
    queryKey: ["inventory", "finished-goods"],
    queryFn: () => api.inventoryFinishedGoods.list(),
  });
}

export function useWriteOffReasons() {
  return useResource(["inventory", "write-off-reasons"], api.inventoryWriteOffReasons);
}

export function useWriteOffs() {
  return useResource(["inventory", "write-offs"], api.inventoryWriteOffs);
}

export function useInventoryCounts() {
  return useResource(["inventory", "inventory-counts"], api.inventoryCounts);
}

export function useInventoryCountBlankRecognize() {
  return useMutation({
    mutationFn: (file: File) => api.recognizeInventoryCountBlank(file),
  });
}

export function useCloseInventoryCount() {
  const invalidate = useInvalidateStock();
  return useMutation({
    mutationFn: (id: number) => api.closeInventoryCount(id),
    onSuccess: invalidate,
  });
}

export function useRecountInventoryCount() {
  const invalidate = useInvalidateStock();
  return useMutation({
    mutationFn: (id: number) => api.recountInventoryCount(id),
    onSuccess: invalidate,
  });
}

export function useStockLevels(date: string | null) {
  return useQuery({
    queryKey: ["inventory", "stock", date],
    queryFn: () => api.getStock(date),
  });
}

export function useStockMovements(component: StockComponentBody | null) {
  return useQuery({
    queryKey: [
      "inventory",
      "movements",
      component?.ingredient ?? null,
      component?.semi_product ?? null,
      component?.finished_good ?? null,
    ],
    queryFn: () => api.getStockMovements(component as StockComponentBody),
    enabled: component !== null,
  });
}

export function useSupplyTransactions(supplyId: number | null) {
  return useQuery({
    queryKey: ["inventory", "supply-transactions", supplyId],
    queryFn: () => api.getSupplyTransactions(supplyId),
  });
}

export function useMissingModifierLines() {
  return useQuery({
    queryKey: ["menu", "missing-modifier-lines"],
    queryFn: () => api.getMissingModifierLines(),
  });
}

export function useTechCardCost(
  techCardId: number | null,
  weightKg: string | null,
  modifiers: { modifier: number; quantity: number }[],
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["menu", "tech-card-cost", techCardId, weightKg, modifiers],
    queryFn: () => api.getTechCardCost(techCardId as number, weightKg, modifiers),
    enabled: enabled && techCardId !== null,
  });
}
