import { ApiError } from "./client";
import {
  SiteCategoryLandingSchema,
  SiteCategorySchema,
  SiteFlowwowSettingsSchema,
  SiteFlowwowSubcategorySchema,
  SiteModifierChoiceSchema,
  SiteOptionGroupSchema,
  SiteProductImageSchema,
  SiteProductListItemSchema,
  SiteProductSchema,
  SiteTechCardChoiceSchema,
  SiteTranslationSchema,
  type SiteCategoryBody,
  type SiteCategoryLandingBody,
  type SiteOptionGroupBody,
  type SiteModifierChoice,
  type SiteProductBody,
  type SiteTranslation,
  type SiteTranslationBody,
} from "./site-schemas";
import {
  AttendanceEventSchema,
  AttendanceSummarySchema,
  ScheduleGridSchema,
  ScheduleTodaySchema,
  TimesheetGridSchema,
  CartSchema,
  CategoryDetailSchema,
  CategoryLandingSchema,
  CategorySchema,
  CrmClientOrderSchema,
  CrmClientOrdersResponseSchema,
  CrmExpensesDaySchema,
  CrmExpensesMonthSchema,
  AnalyticsCashflowSchema,
  AnalyticsPnlSchema,
  AnalyticsClientsSchema,
  AnalyticsCogsSchema,
  AnalyticsEmployeesSchema,
  AnalyticsLoadSchema,
  AnalyticsOverviewSchema,
  AnalyticsPaceSchema,
  AnalyticsProductsSchema,
  CrmSalariesSchema,
  CrmSalaryDetailSchema,
  CrmSalaryPayoutSchema,
  AccessGroupSchema,
  EmployeeSchema,
  SectionPermissionSchema,
  ExchangeRatesSchema,
  FinanceAccountSchema,
  FinanceOrderLinkCandidatesResponseSchema,
  FinanceOrderLinksResponseSchema,
  FinanceOrderSearchResultSchema,
  FinanceTransactionSchema,
  FinanceTransactionSearchResultSchema,
  FinanceTransactionsResponseSchema,
  CrmMapOrdersResponseSchema,
  CrmMonthlyOrdersResponseSchema,
  CrmUnconfirmedOrdersResponseSchema,
  AuditActorSchema,
  AuditEventsResponseSchema,
  CrmGalleryResponseSchema,
  CrmClientDetailSchema,
  CrmClientsResponseSchema,
  CrmClientReviewsResponseSchema,
  CrmClientReviewSmsResponseSchema,
  CrmOrderEventSchema,
  CrmOrderReviewSchema,
  CrmOrderSchema,
  CrmOrderNotifyClientSchema,
  DeliveryCouriersResponseSchema,
  DeliveryTaskSchema,
  DeliveryTasksResponseSchema,
  CrmOrdersResponseSchema,
  ResolveGoogleAddressResponseSchema,
  ResolveYandexAddressResponseSchema,
  RsInvoiceSchema,
  RsgePendingCountSchema,
  RsWaybillSchema,
  WaybillSupplyDraftSchema,
  FulfillmentOptionsSchema,
  OrderPreviewSchema,
  OrderSchema,
  PickupLocationSchema,
  ProductDetailSchema,
  ProductsPageSchema,
  PromoValidationSchema,
  SessionUserSchema,
  SocialMessagesResponseSchema,
  SocialChannelSchema,
  SocialKeywordSchema,
  LeadVerticalSchema,
  SocialSearchQuerySchema,
  SocialMessageKindSchema,
  StartPaymentResponseSchema,
  LibertyPaymentEnabledSchema,
  PayPalCaptureResponseSchema,
  PayPalConfigSchema,
  PayPalCreateResponseSchema,
  type AddCartItemBody,
  type AttendanceEvent,
  type AttendanceEventType,
  type AttendanceSummary,
  type ScheduleCellBody,
  type ScheduleFillBody,
  type ScheduleGrid,
  type ScheduleToday,
  type TimesheetGrid,
  type Cart,
  type Category,
  type CategoryDetail,
  type CategoryLanding,
  type CrmClientOrder,
  type CrmClientDetail,
  type CrmClientWriteBody,
  type CrmClientsResponse,
  type CrmClientReviewsResponse,
  type CrmClientReviewSmsResponse,
  type CrmGalleryResponse,
  type CrmExpensesDay,
  type CrmExpensesMonth,
  type AnalyticsCashflow,
  type AnalyticsClients,
  type AnalyticsCogs,
  type AnalyticsEmployees,
  type AnalyticsLoad,
  type AnalyticsOverview,
  type AnalyticsPace,
  type AnalyticsPnl,
  type AnalyticsProducts,
  type CrmSalaries,
  type CrmSalaryDetail,
  type CrmSalaryPayout,
  type SalaryPayoutWriteBody,
  type AccessGroup,
  type AccessGroupBody,
  type Employee,
  type EmployeeBody,
  type SectionPermissionOption,
  type ExchangeRates,
  type FinanceAccount,
  type FinanceOrderLinkCandidatesResponse,
  type FinanceOrderLinksResponse,
  type FinanceOrderSearchResult,
  type FinanceTransaction,
  type FinanceTransactionSearchResult,
  type FinanceTransactionWriteBody,
  type FinanceTransactionsResponse,
  type CrmMapOrderRange,
  type CrmMapOrdersResponse,
  type CrmMonthlyOrdersResponse,
  type CrmUnconfirmedOrdersResponse,
  type CrmClientOrdersResponse,
  type CrmOrder,
  type CrmOrderNotifyClient,
  type DeliveryCouriersResponse,
  type DeliveryTask,
  type DeliveryTasksResponse,
  type CrmOrderReview,
  type AuditActor,
  type AuditEventsResponse,
  type CrmOrderEvent,
  type CrmOrderItemCostBody,
  type CrmOrdersResponse,
  type ResolveGoogleAddressResponse,
  type ResolveYandexAddressResponse,
  type FulfillmentOptions,
  type FulfillmentType,
  type LoginBody,
  type Order,
  type OrderPreview,
  type PickupLocation,
  type PlaceOrderBody,
  type PreviewOrderBody,
  type ProductDetail,
  type ProductsPage,
  type PromoValidation,
  type RsInvoice,
  type RsgePendingCount,
  type RsWaybill,
  type SessionUser,
  type SocialChannel,
  type SocialChannelBody,
  type SocialMessagesResponse,
  type SocialKeyword,
  type SocialKeywordBody,
  type LeadVertical,
  type LeadVerticalBody,
  type SocialSearchQuery,
  type SocialSearchQueryBody,
  type SocialMessageKind,
  type StartPaymentBody,
  type StartPaymentResponse,
  type PayPalCaptureBody,
  type PayPalCaptureResponse,
  type PayPalConfig,
  type PayPalCreateBody,
  type PayPalCreateResponse,
  type UpdateCartItemBody,
  type UpdateCrmOrderBody,
  IngredientCategorySchema,
  IngredientSchema,
  InventoryCountSchema,
  RecognizedCountSchema,
  MenuImageSchema,
  MissingModifierLineSchema,
  FinishedGoodSchema,
  FinishedProductionSchema,
  ProducerSchema,
  ModifierGroupSchema,
  ProductionSchema,
  SemiProductCategorySchema,
  SemiProductSchema,
  StockMovementSchema,
  StockRowSchema,
  SupplierSchema,
  SupplyReceiptSchema,
  SupplySchema,
  SupplyTransactionSchema,
  TechCardCategorySchema,
  TechCardCostSchema,
  TechCardDraftRecordSchema,
  TechCardListItemSchema,
  TechCardImportSchema,
  TechCardSchema,
  WriteOffReasonSchema,
  WriteOffSchema,
  IdeaSchema,
  TaskAssigneeSchema,
  TaskCommentSchema,
  TaskSchema,
  WishlistItemSchema,
  type ComponentRefBody,
  type Ingredient,
  type IngredientBody,
  type IngredientCategory,
  type IngredientCategoryBody,
  type InventoryCount,
  type RecognizedCount,
  type InventoryCountBody,
  type MenuImage,
  type MissingModifierLine,
  type ModifierGroup,
  type ModifierGroupBody,
  type FinishedGood,
  type FinishedProduction,
  type FinishedProductionBody,
  type Producer,
  type Production,
  type ProductionBody,
  type SemiProduct,
  type SemiProductBody,
  type SemiProductCategory,
  type SemiProductCategoryBody,
  type StockMovement,
  type StockRow,
  type Supplier,
  type SupplierBody,
  type Supply,
  type SupplyBody,
  type WaybillSupplyBody,
  type WaybillSupplyDraft,
  type SupplyReceipt,
  type SupplyTransaction,
  type TechCard,
  type TechCardBody,
  type TechCardDraftRecord,
  type TechCardDraftWriteBody,
  type TechCardImport,
  type TechCardListItem,
  type TechCardCategory,
  type TechCardCategoryBody,
  type WriteOff,
  type WriteOffBody,
  type WriteOffReason,
  type WriteOffReasonBody,
  type Idea,
  type IdeaBody,
  type Task,
  type TaskAssignee,
  type TaskBody,
  type TaskComment,
  type TaskCommentBody,
  type WishlistItem,
  type WishlistItemBody,
} from "./types";
import { z } from "zod";

export type Fetcher = <T>(
  path: string,
  options?: {
    method?: string;
    body?: string | FormData;
    searchParams?: Record<string, string | number | undefined | null>;
    headers?: HeadersInit;
    signal?: AbortSignal;
    cache?: RequestCache;
    next?: { revalidate?: number; tags?: string[] };
  },
) => Promise<T>;

function parse<T>(schema: z.ZodType<T>, raw: unknown): T {
  return schema.parse(raw);
}

function resource<T, B>(fetcher: Fetcher, path: string, schema: z.ZodType<T>) {
  return {
    async list(): Promise<T[]> {
      const raw = await fetcher<unknown>(path);
      return parse(z.array(schema), raw);
    },
    async get(id: number): Promise<T> {
      const raw = await fetcher<unknown>(`${path}${id}/`);
      return parse(schema, raw);
    },
    async create(body: B): Promise<T> {
      const raw = await fetcher<unknown>(path, { method: "POST", body: JSON.stringify(body) });
      return parse(schema, raw);
    },
    async update(id: number, body: B): Promise<T> {
      const raw = await fetcher<unknown>(`${path}${id}/`, { method: "PUT", body: JSON.stringify(body) });
      return parse(schema, raw);
    },
    async remove(id: number): Promise<void> {
      await fetcher<void>(`${path}${id}/`, { method: "DELETE" });
    },
  };
}

export type Resource<T, B> = ReturnType<typeof resource<T, B>>;

export type FinanceScope = "business" | "personal";

export function endpoints(fetcher: Fetcher) {
  return {
    menuIngredientCategories: resource<IngredientCategory, IngredientCategoryBody>(
      fetcher,
      "/api/menu/ingredient-categories/",
      IngredientCategorySchema,
    ),
    menuIngredients: resource<Ingredient, IngredientBody>(fetcher, "/api/menu/ingredients/", IngredientSchema),
    assignIngredientCategory(ids: number[], category: number | null): Promise<void> {
      return fetcher<void>("/api/menu/ingredients/assign-category/", {
        method: "POST",
        body: JSON.stringify({ ids, category }),
      });
    },
    async recomputeIngredientCost(id: number): Promise<Ingredient> {
      const raw = await fetcher<unknown>(`/api/menu/ingredients/${id}/recompute-cost/`, { method: "POST" });
      return parse(IngredientSchema, raw);
    },
    setIngredientInventoryBlank(ids: number[], inInventoryBlank: boolean): Promise<void> {
      return fetcher<void>("/api/menu/ingredients/set-inventory-blank/", {
        method: "POST",
        body: JSON.stringify({ ids, in_inventory_blank: inInventoryBlank }),
      });
    },
    menuSemiProductCategories: resource<SemiProductCategory, SemiProductCategoryBody>(
      fetcher,
      "/api/menu/semi-product-categories/",
      SemiProductCategorySchema,
    ),
    menuSemiProducts: resource<SemiProduct, SemiProductBody>(
      fetcher,
      "/api/menu/semi-products/",
      SemiProductSchema,
    ),
    async cloneSemiProduct(id: number, name: string): Promise<SemiProduct> {
      const raw = await fetcher<unknown>(`/api/menu/semi-products/${id}/clone/`, {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      return parse(SemiProductSchema, raw);
    },
    assignSemiProductCategory(ids: number[], category: number | null): Promise<void> {
      return fetcher<void>("/api/menu/semi-products/assign-category/", {
        method: "POST",
        body: JSON.stringify({ ids, category }),
      });
    },
    menuModifierGroups: resource<ModifierGroup, ModifierGroupBody>(
      fetcher,
      "/api/menu/modifier-groups/",
      ModifierGroupSchema,
    ),
    menuTechCardCategories: resource<TechCardCategory, TechCardCategoryBody>(
      fetcher,
      "/api/menu/tech-card-categories/",
      TechCardCategorySchema,
    ),
    menuTechCards: resource<TechCard, TechCardBody>(fetcher, "/api/menu/tech-cards/", TechCardSchema),
    async menuTechCardDrafts(): Promise<TechCardDraftRecord[]> {
      const raw = await fetcher<unknown>("/api/menu/tech-card-drafts/");
      return parse(z.array(TechCardDraftRecordSchema), raw);
    },
    async saveTechCardDraft(body: TechCardDraftWriteBody): Promise<TechCardDraftRecord> {
      const raw = await fetcher<unknown>("/api/menu/tech-card-drafts/", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      return parse(TechCardDraftRecordSchema, raw);
    },
    deleteTechCardDraft(clientId: string): Promise<void> {
      return fetcher<void>(`/api/menu/tech-card-drafts/${clientId}/`, { method: "DELETE" });
    },
    async cloneTechCard(id: number, name: string): Promise<TechCard> {
      const raw = await fetcher<unknown>(`/api/menu/tech-cards/${id}/clone/`, {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      return parse(TechCardSchema, raw);
    },
    async importTechCard(file: File): Promise<TechCardImport> {
      const body = new FormData();
      body.append("file", file);
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 200_000);
      try {
        const raw = await fetcher<unknown>("/api/menu/tech-cards/import/", {
          method: "POST",
          body,
          signal: controller.signal,
        });
        return parse(TechCardImportSchema, raw);
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          throw new ApiError(0, JSON.stringify({ detail: "Tech card recognition timed out." }));
        }
        throw error;
      } finally {
        clearTimeout(timer);
      }
    },
    async menuTechCardsLite(): Promise<TechCardListItem[]> {
      const raw = await fetcher<unknown>("/api/menu/tech-cards/lite/");
      return parse(z.array(TechCardListItemSchema), raw);
    },
    assignTechCardCategory(ids: number[], category: number | null): Promise<void> {
      return fetcher<void>("/api/menu/tech-cards/assign-category/", {
        method: "POST",
        body: JSON.stringify({ ids, category }),
      });
    },
    inventorySuppliers: resource<Supplier, SupplierBody>(fetcher, "/api/inventory/suppliers/", SupplierSchema),
    inventorySupplies: resource<Supply, SupplyBody>(fetcher, "/api/inventory/supplies/", SupplySchema),
    inventoryProductions: resource<Production, ProductionBody>(
      fetcher,
      "/api/inventory/productions/",
      ProductionSchema,
    ),
    inventoryFinishedProductions: resource<FinishedProduction, FinishedProductionBody>(
      fetcher,
      "/api/inventory/finished-productions/",
      FinishedProductionSchema,
    ),
    async inventoryProducers(): Promise<Producer[]> {
      const raw = await fetcher<unknown>("/api/inventory/producers/");
      return parse(z.array(ProducerSchema), raw);
    },
    inventoryFinishedGoods: resource<FinishedGood, never>(
      fetcher,
      "/api/inventory/finished-goods/",
      FinishedGoodSchema,
    ),
    inventoryWriteOffReasons: resource<WriteOffReason, WriteOffReasonBody>(
      fetcher,
      "/api/inventory/write-off-reasons/",
      WriteOffReasonSchema,
    ),
    wishlistItems: resource<WishlistItem, WishlistItemBody>(fetcher, "/api/wishlist/", WishlistItemSchema),
    ideas: resource<Idea, IdeaBody>(fetcher, "/api/wishlist/ideas/", IdeaSchema),
    tasks: {
      ...resource<Task, TaskBody>(fetcher, "/api/wishlist/tasks/", TaskSchema),
      async list(hideOldDone: boolean): Promise<Task[]> {
        const raw = await fetcher<unknown>(`/api/wishlist/tasks/?hide_old_done=${hideOldDone}`);
        return parse(z.array(TaskSchema), raw);
      },
      async createComment(taskId: number, body: TaskCommentBody): Promise<TaskComment> {
        const raw = await fetcher<unknown>(`/api/wishlist/tasks/${taskId}/comments/`, {
          method: "POST",
          body: JSON.stringify(body),
        });
        return parse(TaskCommentSchema, raw);
      },
      async updateComment(taskId: number, commentId: number, body: TaskCommentBody): Promise<TaskComment> {
        const raw = await fetcher<unknown>(`/api/wishlist/tasks/${taskId}/comments/${commentId}/`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
        return parse(TaskCommentSchema, raw);
      },
      async removeComment(taskId: number, commentId: number): Promise<void> {
        await fetcher<void>(`/api/wishlist/tasks/${taskId}/comments/${commentId}/`, { method: "DELETE" });
      },
    },
    taskAssignees: {
      async list(): Promise<TaskAssignee[]> {
        const raw = await fetcher<unknown>("/api/wishlist/tasks/assignees/");
        return parse(z.array(TaskAssigneeSchema), raw);
      },
    },
    inventoryWriteOffs: resource<WriteOff, WriteOffBody>(fetcher, "/api/inventory/write-offs/", WriteOffSchema),
    inventoryCounts: resource<InventoryCount, InventoryCountBody>(
      fetcher,
      "/api/inventory/inventory-counts/",
      InventoryCountSchema,
    ),
    async getRsgeWaybills(month: string): Promise<RsWaybill[]> {
      const raw = await fetcher<unknown>("/api/rsge/waybills/", { searchParams: { month } });
      return parse(z.array(RsWaybillSchema), raw);
    },

    async confirmRsgeWaybill(id: number): Promise<RsWaybill> {
      const raw = await fetcher<unknown>(`/api/rsge/waybills/${id}/confirm/`, { method: "POST" });
      return parse(RsWaybillSchema, raw);
    },

    async rejectRsgeWaybill(id: number): Promise<RsWaybill> {
      const raw = await fetcher<unknown>(`/api/rsge/waybills/${id}/reject/`, { method: "POST" });
      return parse(RsWaybillSchema, raw);
    },

    async waybillSupplyDraft(id: number): Promise<WaybillSupplyDraft> {
      const raw = await fetcher<unknown>(`/api/rsge/waybills/${id}/supply-draft/`, { method: "POST" });
      return parse(WaybillSupplyDraftSchema, raw);
    },

    async createWaybillSupply(id: number, body: WaybillSupplyBody): Promise<Supply> {
      const raw = await fetcher<unknown>(`/api/rsge/waybills/${id}/supply/`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(SupplySchema, raw);
    },

    async getRsgeInvoices(month: string): Promise<RsInvoice[]> {
      const raw = await fetcher<unknown>("/api/rsge/invoices/", { searchParams: { month } });
      return parse(z.array(RsInvoiceSchema), raw);
    },

    async confirmRsgeInvoice(id: number): Promise<RsInvoice> {
      const raw = await fetcher<unknown>(`/api/rsge/invoices/${id}/confirm/`, { method: "POST" });
      return parse(RsInvoiceSchema, raw);
    },

    async rejectRsgeInvoice(id: number, refText: string): Promise<RsInvoice> {
      const raw = await fetcher<unknown>(`/api/rsge/invoices/${id}/reject/`, {
        method: "POST",
        body: JSON.stringify({ ref_text: refText }),
      });
      return parse(RsInvoiceSchema, raw);
    },

    async getRsgePendingCount(): Promise<RsgePendingCount> {
      const raw = await fetcher<unknown>("/api/rsge/pending-count/");
      return parse(RsgePendingCountSchema, raw);
    },

    async getTechCardCost(
      id: number,
      weightKg: string | null,
      modifiers: { modifier: number; quantity: number }[],
    ): Promise<string> {
      const raw = await fetcher<unknown>(`/api/menu/tech-cards/${id}/cost/`, {
        searchParams: {
          weight_kg: weightKg,
          modifiers: modifiers.map((row) => `${row.modifier}:${row.quantity}`).join(","),
        },
      });
      return parse(TechCardCostSchema, raw).cost;
    },

    async uploadTechCardImage(id: number, file: File): Promise<MenuImage> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/menu/tech-cards/${id}/images/`, { method: "POST", body });
      return parse(MenuImageSchema, raw);
    },

    async deleteTechCardImage(id: number, imageId: number): Promise<void> {
      await fetcher<void>(`/api/menu/tech-cards/${id}/images/${imageId}/`, { method: "DELETE" });
    },

    async uploadSemiProductImage(id: number, file: File): Promise<MenuImage> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/menu/semi-products/${id}/images/`, { method: "POST", body });
      return parse(MenuImageSchema, raw);
    },

    async deleteSemiProductImage(id: number, imageId: number): Promise<void> {
      await fetcher<void>(`/api/menu/semi-products/${id}/images/${imageId}/`, { method: "DELETE" });
    },

    async getMissingModifierLines(): Promise<MissingModifierLine[]> {
      const raw = await fetcher<unknown>("/api/menu/missing-modifier-lines/");
      return parse(z.array(MissingModifierLineSchema), raw);
    },

    async uploadSupplyReceipt(file: File): Promise<SupplyReceipt> {
      const body = new FormData();
      body.append("image", file);
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 100_000);
      try {
        const raw = await fetcher<unknown>("/api/inventory/receipts/", {
          method: "POST",
          body,
          signal: controller.signal,
        });
        return parse(SupplyReceiptSchema, raw);
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          throw new ApiError(0, JSON.stringify({ detail: "Receipt recognition timed out." }));
        }
        throw error;
      } finally {
        clearTimeout(timer);
      }
    },

    async getStock(date: string | null): Promise<StockRow[]> {
      const raw = await fetcher<unknown>("/api/inventory/stock/", { searchParams: { date } });
      return parse(z.array(StockRowSchema), raw);
    },

    async getStockMovements(
      component: ComponentRefBody & { finished_good: number | null },
    ): Promise<StockMovement[]> {
      const raw = await fetcher<unknown>("/api/inventory/movements/", { searchParams: component });
      return parse(z.array(StockMovementSchema), raw);
    },

    async getSupplyTransactions(supplyId: number | null): Promise<SupplyTransaction[]> {
      const raw = await fetcher<unknown>("/api/inventory/supply-transactions/", {
        searchParams: { supply: supplyId },
      });
      return parse(z.array(SupplyTransactionSchema), raw);
    },

    async recognizeInventoryCountBlank(file: File): Promise<RecognizedCount> {
      const body = new FormData();
      body.append("image", file);
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 100_000);
      try {
        const raw = await fetcher<unknown>("/api/inventory/inventory-counts/recognize/", {
          method: "POST",
          body,
          signal: controller.signal,
        });
        return parse(RecognizedCountSchema, raw);
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          throw new ApiError(0, JSON.stringify({ detail: "Inventory blank recognition timed out." }));
        }
        throw error;
      } finally {
        clearTimeout(timer);
      }
    },

    async closeInventoryCount(id: number): Promise<InventoryCount> {
      const raw = await fetcher<unknown>(`/api/inventory/inventory-counts/${id}/close/`, { method: "POST" });
      return parse(InventoryCountSchema, raw);
    },

    async recountInventoryCount(id: number): Promise<InventoryCount> {
      const raw = await fetcher<unknown>(`/api/inventory/inventory-counts/${id}/recount/`, { method: "POST" });
      return parse(InventoryCountSchema, raw);
    },

    async getCategories(): Promise<Category[]> {
      const raw = await fetcher<unknown>("/api/categories/");
      return parse(z.array(CategorySchema), raw);
    },

    async getCategoryLandings(locale?: string): Promise<CategoryLanding[]> {
      const raw = await fetcher<unknown>("/api/category-landings/", {
        headers: locale ? { "Accept-Language": locale } : undefined,
      });
      return parse(z.array(CategoryLandingSchema), raw);
    },

    async getCategory(pageSlug: string, locale: string): Promise<CategoryDetail> {
      const raw = await fetcher<unknown>(`/api/categories/${pageSlug}/`, {
        headers: { "Accept-Language": locale },
      });
      return parse(CategoryDetailSchema, raw);
    },

    async getProducts(params: {
      category?: string;
      search?: string;
      page?: number;
      page_size?: number;
    } = {}): Promise<ProductsPage> {
      const raw = await fetcher<unknown>("/api/products/", { searchParams: params });
      return parse(ProductsPageSchema, raw);
    },

    async getProduct(slug: string): Promise<ProductDetail> {
      const raw = await fetcher<unknown>(`/api/products/${slug}/`);
      return parse(ProductDetailSchema, raw);
    },

    async getCart(): Promise<Cart> {
      const raw = await fetcher<unknown>("/api/cart/");
      return parse(CartSchema, raw);
    },

    async addCartItem(body: AddCartItemBody): Promise<Cart> {
      const raw = await fetcher<unknown>("/api/cart/items/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(CartSchema, raw);
    },

    async updateCartItem(id: number, body: UpdateCartItemBody): Promise<Cart> {
      const raw = await fetcher<unknown>(`/api/cart/items/${id}/`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      return parse(CartSchema, raw);
    },

    async removeCartItem(id: number): Promise<void> {
      await fetcher<void>(`/api/cart/items/${id}/`, { method: "DELETE" });
    },

    async clearCart(): Promise<void> {
      await fetcher<void>("/api/cart/", { method: "DELETE" });
    },

    async getPickupLocations(): Promise<PickupLocation[]> {
      const raw = await fetcher<unknown>("/api/pickup-locations/");
      return parse(z.array(PickupLocationSchema), raw);
    },

    async getFulfillmentOptions(type: FulfillmentType): Promise<FulfillmentOptions> {
      const raw = await fetcher<unknown>("/api/fulfillment-options/", {
        searchParams: { type },
      });
      return parse(FulfillmentOptionsSchema, raw);
    },

    async validatePromoCode(code: string): Promise<PromoValidation> {
      const raw = await fetcher<unknown>("/api/promo-codes/validate/", {
        method: "POST",
        body: JSON.stringify({ code }),
      });
      return parse(PromoValidationSchema, raw);
    },

    async previewOrder(body: PreviewOrderBody): Promise<OrderPreview> {
      const raw = await fetcher<unknown>("/api/orders/preview/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(OrderPreviewSchema, raw);
    },

    async placeOrder(body: PlaceOrderBody): Promise<Order> {
      const raw = await fetcher<unknown>("/api/orders/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(OrderSchema, raw);
    },

    async getOrder(number: string, token: string): Promise<Order> {
      const raw = await fetcher<unknown>(`/api/orders/${number}/`, {
        searchParams: { token },
      });
      return parse(OrderSchema, raw);
    },

    async startLibertyPayment(body: StartPaymentBody): Promise<StartPaymentResponse> {
      const raw = await fetcher<unknown>("/api/payments/liberty/start/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(StartPaymentResponseSchema, raw);
    },

    async getLibertyPaymentEnabled(): Promise<{ enabled: boolean }> {
      return { enabled: true };
      const raw = await fetcher<unknown>("/api/payments/liberty/enabled/");
      return parse(LibertyPaymentEnabledSchema, raw);
    },

    async getPayPalConfig(): Promise<PayPalConfig> {
      const raw = await fetcher<unknown>("/api/payments/paypal/config/");
      return parse(PayPalConfigSchema, raw);
    },

    async createPayPalOrder(body: PayPalCreateBody): Promise<PayPalCreateResponse> {
      const raw = await fetcher<unknown>("/api/payments/paypal/create/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(PayPalCreateResponseSchema, raw);
    },

    async capturePayPalOrder(body: PayPalCaptureBody): Promise<PayPalCaptureResponse> {
      const raw = await fetcher<unknown>("/api/payments/paypal/capture/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(PayPalCaptureResponseSchema, raw);
    },

    async ensureCsrf(): Promise<void> {
      await fetcher<unknown>("/api/auth/csrf/");
    },

    async login(body: LoginBody): Promise<SessionUser> {
      const raw = await fetcher<unknown>("/api/auth/login/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(SessionUserSchema, raw);
    },

    async logout(): Promise<void> {
      await fetcher<void>("/api/auth/logout/", { method: "POST" });
    },

    async getCurrentUser(): Promise<SessionUser> {
      const raw = await fetcher<unknown>("/api/auth/me/");
      return parse(SessionUserSchema, raw);
    },

    employees: resource<Employee, EmployeeBody>(fetcher, "/api/accounts/employees/", EmployeeSchema),

    groups: resource<AccessGroup, AccessGroupBody>(fetcher, "/api/accounts/groups/", AccessGroupSchema),

    async permissions(): Promise<SectionPermissionOption[]> {
      const raw = await fetcher<unknown>("/api/accounts/permissions/");
      return parse(z.array(SectionPermissionSchema), raw);
    },

    async markAttendance(eventType: AttendanceEventType): Promise<AttendanceEvent> {
      const raw = await fetcher<unknown>("/api/attendance/mark/", {
        method: "POST",
        body: JSON.stringify({ event_type: eventType }),
      });
      return parse(AttendanceEventSchema, raw);
    },

    async getAttendanceSummary(): Promise<AttendanceSummary> {
      const raw = await fetcher<unknown>("/api/attendance/summary/");
      return parse(AttendanceSummarySchema, raw);
    },

    async getSchedule(month: string): Promise<ScheduleGrid> {
      const raw = await fetcher<unknown>("/api/attendance/schedule/", {
        searchParams: { month },
      });
      return parse(ScheduleGridSchema, raw);
    },

    async saveSchedule(cells: ScheduleCellBody[]): Promise<void> {
      await fetcher<void>("/api/attendance/schedule/", {
        method: "PUT",
        body: JSON.stringify({ cells }),
      });
    },

    async fillSchedule(body: ScheduleFillBody): Promise<void> {
      await fetcher<void>("/api/attendance/schedule/fill/", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },

    async getTimesheet(month: string): Promise<TimesheetGrid> {
      const raw = await fetcher<unknown>("/api/attendance/timesheet/", {
        searchParams: { month },
      });
      return parse(TimesheetGridSchema, raw);
    },

    async getScheduleToday(): Promise<ScheduleToday> {
      const raw = await fetcher<unknown>("/api/attendance/today/");
      return parse(ScheduleTodaySchema, raw);
    },

    async getCrmExpenses(date?: string): Promise<CrmExpensesDay> {
      const raw = await fetcher<unknown>("/api/crm/expenses/", {
        searchParams: date ? { date } : undefined,
      });
      return parse(CrmExpensesDaySchema, raw);
    },

    async getCrmExpensesByMonth(month: string): Promise<CrmExpensesMonth> {
      const raw = await fetcher<unknown>("/api/crm/expenses/", {
        searchParams: { month },
      });
      return parse(CrmExpensesMonthSchema, raw);
    },

    async getCrmSalaries(month: string): Promise<CrmSalaries> {
      const raw = await fetcher<unknown>("/api/crm/salaries/", {
        searchParams: { month },
      });
      return parse(CrmSalariesSchema, raw);
    },

    async getCrmSalaryDetail(userId: number, start: string, end: string): Promise<CrmSalaryDetail> {
      const raw = await fetcher<unknown>(`/api/crm/salaries/${userId}/`, {
        searchParams: { start, end },
      });
      return parse(CrmSalaryDetailSchema, raw);
    },

    async createSalaryPayout(userId: number, body: SalaryPayoutWriteBody): Promise<CrmSalaryPayout> {
      const raw = await fetcher<unknown>(`/api/crm/salaries/${userId}/payout/`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(CrmSalaryPayoutSchema, raw);
    },

    async getAnalyticsOverview(): Promise<AnalyticsOverview> {
      const raw = await fetcher<unknown>("/api/crm/analytics/overview/");
      return parse(AnalyticsOverviewSchema, raw);
    },

    async getAnalyticsPace(month: string): Promise<AnalyticsPace> {
      const raw = await fetcher<unknown>("/api/crm/analytics/pace/", {
        searchParams: { month },
      });
      return parse(AnalyticsPaceSchema, raw);
    },

    async getAnalyticsLoad(month: string): Promise<AnalyticsLoad> {
      const raw = await fetcher<unknown>("/api/crm/analytics/load/", {
        searchParams: { month },
      });
      return parse(AnalyticsLoadSchema, raw);
    },

    async getAnalyticsClients(): Promise<AnalyticsClients> {
      const raw = await fetcher<unknown>("/api/crm/analytics/clients/");
      return parse(AnalyticsClientsSchema, raw);
    },

    async getAnalyticsProducts(month: string): Promise<AnalyticsProducts> {
      const raw = await fetcher<unknown>("/api/crm/analytics/products/", {
        searchParams: { month },
      });
      return parse(AnalyticsProductsSchema, raw);
    },

    async getAnalyticsCashflow(month: string): Promise<AnalyticsCashflow> {
      const raw = await fetcher<unknown>("/api/crm/analytics/cashflow/", {
        searchParams: { month },
      });
      return parse(AnalyticsCashflowSchema, raw);
    },

    async getAnalyticsPnl(month: string): Promise<AnalyticsPnl> {
      const raw = await fetcher<unknown>("/api/crm/analytics/pnl/", {
        searchParams: { month },
      });
      return parse(AnalyticsPnlSchema, raw);
    },

    async getAnalyticsCogs(month: string): Promise<AnalyticsCogs> {
      const raw = await fetcher<unknown>("/api/crm/analytics/cogs/", {
        searchParams: { month },
      });
      return parse(AnalyticsCogsSchema, raw);
    },

    async getAnalyticsEmployees(month: string): Promise<AnalyticsEmployees> {
      const raw = await fetcher<unknown>("/api/crm/analytics/employees/", {
        searchParams: { month },
      });
      return parse(AnalyticsEmployeesSchema, raw);
    },

    async getFinanceTransactions(
      date: string,
      scope: FinanceScope,
    ): Promise<FinanceTransactionsResponse> {
      const raw = await fetcher<unknown>("/api/crm/finance/transactions/", {
        searchParams: { date, scope },
      });
      return parse(FinanceTransactionsResponseSchema, raw);
    },

    async getFinanceTransactionsByMonth(
      month: string,
      scope: FinanceScope,
    ): Promise<FinanceTransactionsResponse> {
      const raw = await fetcher<unknown>("/api/crm/finance/transactions/", {
        searchParams: { month, scope },
      });
      return parse(FinanceTransactionsResponseSchema, raw);
    },

    async getFinanceTransactionsByRange(
      start: string,
      end: string,
      scope: FinanceScope,
    ): Promise<FinanceTransactionsResponse> {
      const raw = await fetcher<unknown>("/api/crm/finance/transactions/", {
        searchParams: { start, end, scope },
      });
      return parse(FinanceTransactionsResponseSchema, raw);
    },

    async getFinanceOrderLinks(
      month: string,
      scope: FinanceScope,
    ): Promise<FinanceOrderLinksResponse> {
      const raw = await fetcher<unknown>("/api/crm/finance/order-links/", {
        searchParams: { month, scope },
      });
      return parse(FinanceOrderLinksResponseSchema, raw);
    },

    async getFinanceOrderLinkCandidates(
      orderId: number,
      scope: FinanceScope,
    ): Promise<FinanceOrderLinkCandidatesResponse> {
      const raw = await fetcher<unknown>(`/api/crm/finance/order-links/${orderId}/candidates/`, {
        searchParams: { scope },
      });
      return parse(FinanceOrderLinkCandidatesResponseSchema, raw);
    },

    async linkFinanceOrder(
      orderId: number,
      transactionIds: number[],
      scope: FinanceScope,
    ): Promise<void> {
      await fetcher<void>(`/api/crm/finance/order-links/${orderId}/`, {
        method: "POST",
        searchParams: { scope },
        body: JSON.stringify({ transaction_ids: transactionIds }),
      });
    },

    async getFinanceAccounts(scope: FinanceScope): Promise<FinanceAccount[]> {
      const raw = await fetcher<unknown>("/api/crm/finance/accounts/", {
        searchParams: { scope },
      });
      return parse(z.array(FinanceAccountSchema), raw);
    },

    async searchFinanceOrders(q: string, scope: FinanceScope): Promise<FinanceOrderSearchResult[]> {
      const raw = await fetcher<unknown>("/api/crm/finance/orders/search/", {
        searchParams: { q, scope },
      });
      return parse(z.array(FinanceOrderSearchResultSchema), raw);
    },

    async searchFinanceTransactions(
      q: string,
      scope: FinanceScope,
    ): Promise<FinanceTransactionSearchResult[]> {
      const raw = await fetcher<unknown>("/api/crm/finance/transactions/search/", {
        searchParams: { q, scope },
      });
      return parse(z.array(FinanceTransactionSearchResultSchema), raw);
    },

    async createFinanceTransaction(
      body: FinanceTransactionWriteBody,
      scope: FinanceScope,
    ): Promise<FinanceTransaction> {
      const raw = await fetcher<unknown>("/api/crm/finance/transactions/", {
        method: "POST",
        searchParams: { scope },
        body: JSON.stringify(body),
      });
      return parse(FinanceTransactionSchema, raw);
    },

    async updateFinanceTransaction(
      id: number,
      body: FinanceTransactionWriteBody,
      scope: FinanceScope,
    ): Promise<FinanceTransaction> {
      const raw = await fetcher<unknown>(`/api/crm/finance/transactions/${id}/`, {
        method: "PUT",
        searchParams: { scope },
        body: JSON.stringify(body),
      });
      return parse(FinanceTransactionSchema, raw);
    },

    async deleteFinanceTransaction(id: number, scope: FinanceScope): Promise<void> {
      await fetcher<void>(`/api/crm/finance/transactions/${id}/`, {
        method: "DELETE",
        searchParams: { scope },
      });
    },

    async getExchangeRates(): Promise<ExchangeRates> {
      const raw = await fetcher<unknown>("/api/crm/finance/exchange-rates/");
      return parse(ExchangeRatesSchema, raw);
    },

    async getCrmOrderItemCost(body: CrmOrderItemCostBody): Promise<string> {
      const raw = await fetcher<unknown>("/api/crm/order-item-cost/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(TechCardCostSchema, raw).cost;
    },

    async socialMessages(
      kind: SocialMessageKind,
      network: string,
      channel: number | null,
      vertical: string,
      q: string,
      page: number,
      signal: AbortSignal,
    ): Promise<SocialMessagesResponse> {
      const raw = await fetcher<unknown>("/api/crm/social/messages/", {
        searchParams: {
          kind,
          network: network || undefined,
          channel: channel ?? undefined,
          vertical: vertical || undefined,
          q: q.trim() || undefined,
          page: page > 1 ? page : undefined,
        },
        signal,
      });
      return parse(SocialMessagesResponseSchema, raw);
    },
    socialChannels: resource<SocialChannel, SocialChannelBody>(
      fetcher,
      "/api/crm/social/channels/",
      SocialChannelSchema,
    ),
    socialVerticals: resource<LeadVertical, LeadVerticalBody>(
      fetcher,
      "/api/crm/social/verticals/",
      LeadVerticalSchema,
    ),
    socialSearchQueries: resource<SocialSearchQuery, SocialSearchQueryBody>(
      fetcher,
      "/api/crm/social/search-queries/",
      SocialSearchQuerySchema,
    ),
    socialKeywords: {
      async list(vertical: number): Promise<SocialKeyword[]> {
        const raw = await fetcher<unknown>("/api/crm/social/keywords/", {
          searchParams: { vertical },
        });
        return parse(z.array(SocialKeywordSchema), raw);
      },
      async create(body: SocialKeywordBody): Promise<SocialKeyword> {
        const raw = await fetcher<unknown>("/api/crm/social/keywords/", {
          method: "POST",
          body: JSON.stringify(body),
        });
        return parse(SocialKeywordSchema, raw);
      },
      async update(id: number, body: SocialKeywordBody): Promise<SocialKeyword> {
        const raw = await fetcher<unknown>(`/api/crm/social/keywords/${id}/`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
        return parse(SocialKeywordSchema, raw);
      },
      async remove(id: number): Promise<void> {
        await fetcher<void>(`/api/crm/social/keywords/${id}/`, { method: "DELETE" });
      },
    },

    async getCrmOrders(date?: string): Promise<CrmOrdersResponse> {
      const raw = await fetcher<unknown>("/api/crm/orders/", {
        searchParams: date ? { date } : undefined,
      });
      return parse(CrmOrdersResponseSchema, raw);
    },

    async getCrmOrdersByMonth(month: string): Promise<CrmMonthlyOrdersResponse> {
      const raw = await fetcher<unknown>("/api/crm/orders/", {
        searchParams: { month },
      });
      return parse(CrmMonthlyOrdersResponseSchema, raw);
    },

    async getCrmUnconfirmedOrders(): Promise<CrmUnconfirmedOrdersResponse> {
      const raw = await fetcher<unknown>("/api/crm/orders/", {
        searchParams: { status: "unconfirmed" },
      });
      return parse(CrmUnconfirmedOrdersResponseSchema, raw);
    },

    async getCrmMapOrders(
      range: CrmMapOrderRange | null,
      date: string | null,
    ): Promise<CrmMapOrdersResponse> {
      const raw = await fetcher<unknown>("/api/crm/orders/map/", {
        searchParams: date !== null ? { date } : { range },
      });
      return parse(CrmMapOrdersResponseSchema, raw);
    },

    async getDeliveryCouriers(date: string): Promise<DeliveryCouriersResponse> {
      const raw = await fetcher<unknown>("/api/delivery/couriers/", {
        searchParams: { date },
      });
      return parse(DeliveryCouriersResponseSchema, raw);
    },

    async getDeliveryTasks(date: string): Promise<DeliveryTasksResponse> {
      const raw = await fetcher<unknown>("/api/delivery/tasks/", {
        searchParams: { date },
      });
      return parse(DeliveryTasksResponseSchema, raw);
    },

    async assignDeliveryOrder(orderId: number, courierId: number): Promise<DeliveryTask> {
      const raw = await fetcher<unknown>(`/api/delivery/orders/${orderId}/assign/`, {
        method: "POST",
        body: JSON.stringify({ courier_id: courierId }),
      });
      return parse(DeliveryTaskSchema, raw);
    },

    async patchDeliveryTask(id: number, courierId: number | null): Promise<DeliveryTask | void> {
      const raw = await fetcher<unknown>(`/api/delivery/tasks/${id}/`, {
        method: "PATCH",
        body: JSON.stringify({ courier_id: courierId }),
      });
      if (courierId === null) {
        return;
      }
      return parse(DeliveryTaskSchema, raw);
    },

    async patchCrmOrder(id: number, body: UpdateCrmOrderBody | FormData): Promise<CrmOrder> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/`, {
        method: "PATCH",
        body: body instanceof FormData ? body : JSON.stringify(body),
      });
      return parse(CrmOrderSchema, raw);
    },

    async createCrmPaymentLink(id: number): Promise<CrmOrder> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/payment-link/`, {
        method: "POST",
      });
      return parse(CrmOrderSchema, raw);
    },

    async notifyCrmOrderClient(id: number, body: { lat: number; lng: number }): Promise<CrmOrderNotifyClient> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/notify-client/`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(CrmOrderNotifyClientSchema, raw);
    },

    async getCrmOrder(id: number): Promise<CrmOrder> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/`);
      return parse(CrmOrderSchema, raw);
    },

    async getCrmGallery(page: number): Promise<CrmGalleryResponse> {
      const raw = await fetcher<unknown>("/api/crm/gallery/", {
        searchParams: { page },
      });
      return parse(CrmGalleryResponseSchema, raw);
    },

    async getCrmClients(params: {
      page: number;
      name: string;
      nickname: string;
      phone: string;
      ordersMin: string;
      ordersMax: string;
      lastFrom: string;
      lastTo: string;
      ordering: string;
    }): Promise<CrmClientsResponse> {
      const raw = await fetcher<unknown>("/api/crm/clients/", {
        searchParams: {
          page: params.page > 1 ? params.page : undefined,
          name: params.name || undefined,
          nickname: params.nickname || undefined,
          phone: params.phone || undefined,
          orders_min: params.ordersMin || undefined,
          orders_max: params.ordersMax || undefined,
          last_from: params.lastFrom || undefined,
          last_to: params.lastTo || undefined,
          ordering: params.ordering || undefined,
        },
      });
      return parse(CrmClientsResponseSchema, raw);
    },

    async getCrmClient(id: number): Promise<CrmClientDetail> {
      const raw = await fetcher<unknown>(`/api/crm/clients/${id}/`);
      return parse(CrmClientDetailSchema, raw);
    },

    async getCrmClientReviews(page: number): Promise<CrmClientReviewsResponse> {
      const raw = await fetcher<unknown>("/api/crm/clients/reviews/", {
        searchParams: { page: page > 1 ? page : undefined },
      });
      return parse(CrmClientReviewsResponseSchema, raw);
    },

    async getCrmClientReviewSms(page: number): Promise<CrmClientReviewSmsResponse> {
      const raw = await fetcher<unknown>("/api/crm/clients/review-sms/", {
        searchParams: { page: page > 1 ? page : undefined },
      });
      return parse(CrmClientReviewSmsResponseSchema, raw);
    },

    async patchCrmClient(id: number, body: CrmClientWriteBody): Promise<CrmClientDetail> {
      const raw = await fetcher<unknown>(`/api/crm/clients/${id}/`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      return parse(CrmClientDetailSchema, raw);
    },

    async getAuditEvents(params: {
      page: number;
      start: string;
      end: string;
      app: string;
      q: string;
      actor: string;
      model: string | null;
      objectId: string | null;
    }): Promise<AuditEventsResponse> {
      const raw = await fetcher<unknown>("/api/audit/events/", {
        searchParams: {
          page: params.page,
          start: params.start || undefined,
          end: params.end || undefined,
          app: params.app || undefined,
          q: params.q || undefined,
          actor: params.actor || undefined,
          model: params.model || undefined,
          object_id: params.objectId || undefined,
        },
      });
      return parse(AuditEventsResponseSchema, raw);
    },

    async getAuditActors(): Promise<AuditActor[]> {
      const raw = await fetcher<unknown>("/api/audit/actors/");
      return parse(z.array(AuditActorSchema), raw);
    },

    async getCrmClientOrders(id: number): Promise<CrmClientOrdersResponse> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/client-orders/`);
      return parse(CrmClientOrdersResponseSchema, raw);
    },

    async getCrmOrderEvents(id: number): Promise<CrmOrderEvent[]> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/events/`);
      return parse(z.array(CrmOrderEventSchema), raw);
    },

    async getCrmOrderReview(token: string): Promise<CrmOrderReview> {
      const raw = await fetcher<unknown>(`/api/crm/reviews/${token}/`);
      return parse(CrmOrderReviewSchema, raw);
    },

    async saveCrmOrderReview(
      token: string,
      body: { rating: number; text: string },
    ): Promise<CrmOrderReview> {
      const raw = await fetcher<unknown>(`/api/crm/reviews/${token}/`, {
        method: "PUT",
        body: JSON.stringify(body),
      });
      return parse(CrmOrderReviewSchema, raw);
    },

    async getCrmClientOrder(token: string): Promise<CrmClientOrder> {
      const raw = await fetcher<unknown>(`/api/crm/orders/client/${token}/`);
      return parse(CrmClientOrderSchema, raw);
    },

    async getCrmClientOrderMap(token: string): Promise<ResolveGoogleAddressResponse> {
      const raw = await fetcher<unknown>(`/api/crm/orders/client/${token}/map/`);
      return parse(ResolveGoogleAddressResponseSchema, raw);
    },

    async createCrmOrder(body: FormData): Promise<CrmOrder> {
      const raw = await fetcher<unknown>("/api/crm/orders/", {
        method: "POST",
        body,
      });
      return parse(CrmOrderSchema, raw);
    },

    async updateCrmOrder(id: number, body: FormData): Promise<CrmOrder> {
      const raw = await fetcher<unknown>(`/api/crm/orders/${id}/`, {
        method: "PUT",
        body,
      });
      return parse(CrmOrderSchema, raw);
    },

    async deleteCrmOrder(id: number): Promise<void> {
      await fetcher<void>(`/api/crm/orders/${id}/`, { method: "DELETE" });
    },

    async resolveYandexAddress(address: string): Promise<ResolveYandexAddressResponse> {
      const raw = await fetcher<unknown>("/api/crm/resolve-yandex-address/", {
        method: "POST",
        body: JSON.stringify({ address }),
      });
      return parse(ResolveYandexAddressResponseSchema, raw);
    },

    async resolveGoogleAddress(address: string): Promise<ResolveGoogleAddressResponse> {
      const raw = await fetcher<unknown>("/api/crm/resolve-google-address/", {
        method: "POST",
        body: JSON.stringify({ address }),
      });
      return parse(ResolveGoogleAddressResponseSchema, raw);
    },

    siteCategories: resource<import("./site-schemas").SiteCategory, SiteCategoryBody>(
      fetcher,
      "/api/site/categories/",
      SiteCategorySchema,
    ),
    siteCategoryLandings: resource<
      import("./site-schemas").SiteCategoryLanding,
      SiteCategoryLandingBody
    >(fetcher, "/api/site/category-landings/", SiteCategoryLandingSchema),
    siteOptionGroups: resource<import("./site-schemas").SiteOptionGroup, SiteOptionGroupBody>(
      fetcher,
      "/api/site/option-groups/",
      SiteOptionGroupSchema,
    ),
    siteProducts: resource<import("./site-schemas").SiteProduct, SiteProductBody>(
      fetcher,
      "/api/site/products/",
      SiteProductSchema,
    ),
    async listSiteProducts(params: {
      category?: number;
      search?: string;
    }): Promise<import("./site-schemas").SiteProductListItem[]> {
      const raw = await fetcher<unknown>("/api/site/products/", {
        searchParams: {
          category: params.category,
          search: params.search?.trim() || undefined,
        },
      });
      return parse(z.array(SiteProductListItemSchema), raw);
    },
    async getSiteProduct(id: number): Promise<import("./site-schemas").SiteProduct> {
      const raw = await fetcher<unknown>(`/api/site/products/${id}/`);
      return parse(SiteProductSchema, raw);
    },
    async createSiteProduct(body: SiteProductBody): Promise<import("./site-schemas").SiteProduct> {
      const raw = await fetcher<unknown>("/api/site/products/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(SiteProductSchema, raw);
    },
    async updateSiteProduct(
      id: number,
      body: SiteProductBody,
    ): Promise<import("./site-schemas").SiteProduct> {
      const raw = await fetcher<unknown>(`/api/site/products/${id}/`, {
        method: "PUT",
        body: JSON.stringify(body),
      });
      return parse(SiteProductSchema, raw);
    },
    async deleteSiteProduct(id: number, confirm: boolean): Promise<void> {
      await fetcher<void>(`/api/site/products/${id}/`, {
        method: "DELETE",
        searchParams: confirm ? { confirm: 1 } : undefined,
      });
    },
    async uploadSiteCategoryImage(id: number, file: File): Promise<import("./site-schemas").SiteCategory> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/site/categories/${id}/image/`, { method: "POST", body });
      return parse(SiteCategorySchema, raw);
    },
    async deleteSiteCategoryImage(id: number): Promise<void> {
      await fetcher<void>(`/api/site/categories/${id}/image/`, { method: "DELETE" });
    },
    async uploadSiteCategoryLandingImage(
      id: number,
      file: File,
    ): Promise<import("./site-schemas").SiteCategoryLanding> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/site/category-landings/${id}/image/`, { method: "POST", body });
      return parse(SiteCategoryLandingSchema, raw);
    },
    async deleteSiteCategoryLandingImage(id: number): Promise<void> {
      await fetcher<void>(`/api/site/category-landings/${id}/image/`, { method: "DELETE" });
    },
    async uploadSiteOptionImage(id: number, file: File): Promise<import("./site-schemas").SiteOptionGroup> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/site/options/${id}/image/`, { method: "POST", body });
      return parse(SiteOptionGroupSchema, raw);
    },
    async deleteSiteOptionImage(id: number): Promise<import("./site-schemas").SiteOptionGroup> {
      const raw = await fetcher<unknown>(`/api/site/options/${id}/image/`, { method: "DELETE" });
      return parse(SiteOptionGroupSchema, raw);
    },
    async uploadSiteProductImage(
      productId: number,
      file: File,
      fields: {
        alt_en?: string;
        alt_ka?: string;
        alt_ru?: string;
        crop_left?: number | null;
        crop_top?: number | null;
        crop_size?: number | null;
      },
    ): Promise<import("./site-schemas").SiteProductImage> {
      const body = new FormData();
      body.append("image", file);
      if (fields.alt_en !== undefined) body.append("alt_en", fields.alt_en);
      if (fields.alt_ka !== undefined) body.append("alt_ka", fields.alt_ka);
      if (fields.alt_ru !== undefined) body.append("alt_ru", fields.alt_ru);
      if (fields.crop_left !== undefined && fields.crop_left !== null) {
        body.append("crop_left", String(fields.crop_left));
      }
      if (fields.crop_top !== undefined && fields.crop_top !== null) {
        body.append("crop_top", String(fields.crop_top));
      }
      if (fields.crop_size !== undefined && fields.crop_size !== null) {
        body.append("crop_size", String(fields.crop_size));
      }
      const raw = await fetcher<unknown>(`/api/site/products/${productId}/images/`, { method: "POST", body });
      return parse(SiteProductImageSchema, raw);
    },
    async patchSiteProductImage(
      productId: number,
      imageId: number,
      body: {
        position?: number;
        alt_en?: string;
        alt_ka?: string;
        alt_ru?: string;
        crop_left?: number | null;
        crop_top?: number | null;
        crop_size?: number | null;
      },
    ): Promise<import("./site-schemas").SiteProductImage> {
      const raw = await fetcher<unknown>(`/api/site/products/${productId}/images/${imageId}/`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      return parse(SiteProductImageSchema, raw);
    },
    async deleteSiteProductImage(productId: number, imageId: number): Promise<void> {
      await fetcher<void>(`/api/site/products/${productId}/images/${imageId}/`, { method: "DELETE" });
    },
    async reorderSiteProductImages(productId: number, ids: number[]): Promise<import("./site-schemas").SiteProductImage[]> {
      const raw = await fetcher<unknown>(`/api/site/products/${productId}/images/reorder/`, {
        method: "POST",
        body: JSON.stringify({ ids }),
      });
      return parse(z.array(SiteProductImageSchema), raw);
    },
    async listSiteModifiers(): Promise<SiteModifierChoice[]> {
      const raw = await fetcher<unknown>("/api/site/modifiers/");
      return parse(z.array(SiteModifierChoiceSchema), raw);
    },
    async listSiteTechCards(): Promise<import("./site-schemas").SiteTechCardChoice[]> {
      const raw = await fetcher<unknown>("/api/site/tech-cards/");
      return parse(z.array(SiteTechCardChoiceSchema), raw);
    },
    async getSiteFlowwowSettings(): Promise<import("./site-schemas").SiteFlowwowSettings> {
      const raw = await fetcher<unknown>("/api/site/flowwow/settings/");
      return parse(SiteFlowwowSettingsSchema, raw);
    },
    async updateSiteFlowwowSettings(
      body: import("./site-schemas").SiteFlowwowSettings,
    ): Promise<import("./site-schemas").SiteFlowwowSettings> {
      const raw = await fetcher<unknown>("/api/site/flowwow/settings/", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      return parse(SiteFlowwowSettingsSchema, raw);
    },
    async listSiteFlowwowSubcategories(): Promise<import("./site-schemas").SiteFlowwowSubcategory[]> {
      const raw = await fetcher<unknown>("/api/site/flowwow/subcategories/");
      return parse(z.array(SiteFlowwowSubcategorySchema), raw);
    },
    async uploadSiteProductFlowwowImage(
      id: number,
      file: File,
    ): Promise<import("./site-schemas").SiteProduct> {
      const body = new FormData();
      body.append("image", file);
      const raw = await fetcher<unknown>(`/api/site/products/${id}/flowwow-image/`, {
        method: "POST",
        body,
      });
      return parse(SiteProductSchema, raw);
    },
    async deleteSiteProductFlowwowImage(id: number): Promise<void> {
      await fetcher<void>(`/api/site/products/${id}/flowwow-image/`, { method: "DELETE" });
    },
    async syncSiteProductFlowwow(id: number): Promise<import("./site-schemas").SiteProduct> {
      const raw = await fetcher<unknown>(`/api/site/products/${id}/flowwow-sync/`, { method: "POST" });
      return parse(SiteProductSchema, raw);
    },
    async translateSite(body: SiteTranslationBody): Promise<SiteTranslation> {
      const raw = await fetcher<unknown>("/api/site/translate/", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return parse(SiteTranslationSchema, raw);
    },
  };
}
