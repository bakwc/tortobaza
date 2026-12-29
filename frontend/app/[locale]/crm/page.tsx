"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import * as VisuallyHidden from "@radix-ui/react-visually-hidden";
import {
  AtSign,
  Cake,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  FileText,
  Gift,
  Lock,
  MapPin,
  MessageSquare,
  Package,
  PackageCheck,
  Pencil,
  Plus,
  Store,
  ThumbsUp,
  Truck,
  TriangleAlert,
  User,
  Utensils,
  ZoomIn,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { CrmAuthGate } from "@/components/crm/CrmAuthGate";
import { CrmClientOrdersDialog } from "@/components/crm/CrmClientOrdersDialog";
import { CrmUnconfirmedOrdersLink } from "@/components/crm/CrmUnconfirmedOrdersLink";
import { CrmPhoneList } from "@/components/crm/CrmContactLinks";
import { CrmCourierAssignDialog } from "@/components/crm/CrmCourierAssignDialog";
import { CrmDeleteOrderDialog } from "@/components/crm/CrmDeleteOrderDialog";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { CrmExpenseStats } from "@/components/crm/CrmExpenseStats";
import { CrmIncomeStats } from "@/components/crm/CrmIncomeStats";
import { CrmProfitStats } from "@/components/crm/CrmProfitStats";
import { CrmOrderActionsMenu } from "@/components/crm/CrmOrderActionsMenu";
import { CrmProblemBadge } from "@/components/crm/CrmProblemBadge";
import { CrmOrderTimeSlot } from "@/components/crm/CrmOrderTimeSlot";
import { CrmOverflowMenu } from "@/components/crm/CrmOverflowMenu";
import { CrmPaymentLinkField } from "@/components/crm/CrmPaymentLinkField";
import { CrmPaymentTypeDialog } from "@/components/crm/CrmPaymentTypeDialog";
import { CrmReadyPhotosDialog } from "@/components/crm/CrmReadyPhotosDialog";
import { MondayDatePicker } from "@/components/crm/MondayDatePicker";
import { Link, useRouter } from "@/i18n/navigation";
import { useCan, useCanSeeOrderAddress, useCanSeeOrderContacts, useCurrentUser } from "@/hooks/useAuth";
import {
  useAssignDeliveryOrder,
  useCrmExpenses,
  useCrmOrders,
  useDeleteCrmOrder,
  useDeliveryCouriers,
  useDeliveryTasks,
  useNotifyCrmOrderClient,
  usePatchCrmOrder,
  usePatchDeliveryTask,
  useResolveGoogleAddress,
  useResolveYandexAddress,
} from "@/hooks/useCrmOrders";
import { GoogleMapsIcon, YandexMapsIcon } from "@/content/contacts/icons";
import type { CrmDayOrder, CrmOrder, CrmOrderItem, CrmOrderPaymentType, CrmOrderStatus } from "@/lib/api/types";
import {
  CRM_ORDER_NEXT_STATUS,
  CRM_ORDER_NEXT_STEP_MESSAGE_KEYS,
  CRM_ORDER_STATUS_MESSAGE_KEYS,
  canSetCrmOrderStatus,
  crmOrderCookingIsPast,
  crmOrderIsDeliveredLike,
  crmOrderNeedsConfirmedItems,
  crmOrderSelectableStatuses,
  crmOrderStatusTone,
} from "@/lib/crmStatus";
import { formatAed, formatAmount, getTbilisiTodayIsoDate, sortCrmBoardOrders } from "@/lib/format";
import { resizeImageForUpload } from "@/lib/resizeImage";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";

function formatItemWeight(value: string): string {
  return String(Number(value.replace(",", "."))).replace(".", ",");
}

function crmCardItems(items: CrmOrderItem[]): CrmOrderItem[] {
  return [...items].sort((left, right) => left.position - right.position);
}

function formatRouteMinutes(seconds: number): number {
  if (seconds < 30) {
    return 1;
  }
  return Math.round(seconds / 60);
}

function formatRouteDistance(meters: number): { key: "routeDistanceKm" | "routeDistanceM"; value: string | number } {
  if (meters >= 1000) {
    const km = meters / 1000;
    const value = Number.isInteger(km) ? String(km) : km.toFixed(1);
    return { key: "routeDistanceKm", value };
  }
  return { key: "routeDistanceM", value: meters };
}

function extractAddressUrl(address: string): string | null {
  const match = address.match(/https?:\/\/[^\s]+/i);
  if (!match) return null;
  return match[0].replace(/[.,;:!?)]+$/, "");
}

function shiftDate(isoDate: string, days: number): string {
  const [yearStr, monthStr, dayStr] = isoDate.split("-");
  const year = Number(yearStr);
  const month = Number(monthStr);
  const day = Number(dayStr);
  const date = new Date(Date.UTC(year, month - 1, day));
  date.setUTCDate(date.getUTCDate() + days);
  const nextYear = date.getUTCFullYear();
  const nextMonth = String(date.getUTCMonth() + 1).padStart(2, "0");
  const nextDay = String(date.getUTCDate()).padStart(2, "0");
  return `${nextYear}-${nextMonth}-${nextDay}`;
}

export default function CrmPage() {
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:py-12">
      <CrmAuthGate>
        <Suspense
          fallback={
            <div className="flex min-h-[40vh] items-center justify-center">
              <Spinner className="h-6 w-6 text-[var(--brand)]" />
            </div>
          }
        >
          <CrmBoard />
        </Suspense>
      </CrmAuthGate>
    </div>
  );
}

function CrmBoard() {
  const t = useTranslations("crm");
  const canEditOrders = useCan("edit_orders");
  const canViewFinance = useCan("view_finance");
  const router = useRouter();
  const searchParams = useSearchParams();
  const todayStr = getTbilisiTodayIsoDate();
  const selectedDate = searchParams.get("date") ?? todayStr;
  const focusedOrderId = searchParams.get("order");

  const setSelectedDate = (next: string) => {
    router.replace(`/crm?date=${next}`);
  };

  const ordersQuery = useCrmOrders(selectedDate);
  const expensesQuery = useCrmExpenses(selectedDate, canViewFinance);
  const patchMutation = usePatchCrmOrder();

  const orders = sortCrmBoardOrders(ordersQuery.data?.orders ?? []);
  const isToday = selectedDate === todayStr;

  useEffect(() => {
    if (!focusedOrderId || ordersQuery.isLoading) {
      return;
    }
    const el = document.getElementById(`crm-order-${focusedOrderId}`);
    if (!el) {
      return;
    }
    el.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [focusedOrderId, ordersQuery.isLoading, orders.length]);

  const deliveredCount = orders.filter((o) => crmOrderIsDeliveredLike(o.status)).length;
  const paidCount = orders.filter((o) => o.is_paid).length;

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap justify-end gap-2">
        <CrmUnconfirmedOrdersLink />
        <Button asChild variant="outline">
          <Link href={`/crm/map?date=${selectedDate}`}>{t("ordersMap")}</Link>
        </Button>
        <Button asChild variant="outline">
          <Link href="/crm/month">{t("monthlyOrders")}</Link>
        </Button>
        {canEditOrders ? (
          <Button asChild>
            <Link href={`/crm/new?date=${selectedDate}`}>
              <Plus className="mr-1.5 h-4 w-4" />
              {t("createOrder")}
            </Link>
          </Button>
        ) : null}
        <CrmOverflowMenu />
      </div>
      <div className="rounded-3xl border border-[var(--line)] bg-white p-6 shadow-sm">
        <div className="flex flex-col items-center justify-between gap-4 sm:flex-row">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setSelectedDate(shiftDate(selectedDate, -1))}
            className="flex items-center gap-1.5"
          >
            <ChevronLeft className="h-4 w-4" />
            <span>{t("previousDay")}</span>
          </Button>

          <div className="flex w-full max-w-md flex-col items-center gap-1 text-center">
            <MondayDatePicker value={selectedDate} onChange={setSelectedDate} />
            <div className="flex items-center gap-2">
              {isToday ? (
                <span className="rounded-full bg-[var(--brand)]/15 px-2.5 py-0.5 text-xs font-semibold text-[var(--brand)]">
                  {t("today")}
                </span>
              ) : (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setSelectedDate(todayStr)}
                  className="h-7 text-xs font-medium text-[var(--brand)] hover:text-[var(--brand)]"
                >
                  {t("jumpToToday")}
                </Button>
              )}
            </div>
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={() => setSelectedDate(shiftDate(selectedDate, 1))}
            className="flex items-center gap-1.5"
          >
            <span>{t("nextDay")}</span>
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-center gap-3 border-t border-[var(--line)] pt-4 text-xs sm:gap-6 sm:text-sm">
          <div className="flex items-center gap-1.5 text-[var(--ink)]">
            <Package className="h-4 w-4 text-[var(--muted-2)]" />
            <span>{t("total")}</span>
            <span className="font-bold">{orders.length}</span>
          </div>
          <div className="flex items-center gap-1.5 text-emerald-700">
            <Check className="h-4 w-4" />
            <span>{t("deliveredCount")}</span>
            <span className="font-bold">
              {deliveredCount} / {orders.length}
            </span>
          </div>
          <div className="flex items-center gap-1.5 text-[var(--brand)]">
            <CreditCard className="h-4 w-4" />
            <span>{t("paidCount")}</span>
            <span className="font-bold">
              {paidCount} / {orders.length}
            </span>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
          <CrmProfitStats
            orders={orders}
            salary={expensesQuery.data?.salary}
            rent={expensesQuery.data?.rent}
            foodCost={expensesQuery.data?.food_cost}
            commissions={expensesQuery.data?.commissions}
            compact={false}
          />
          <CrmIncomeStats orders={orders} compact={false} detailed={true} />
          <CrmExpenseStats
            salary={expensesQuery.data?.salary}
            rent={expensesQuery.data?.rent}
            foodCost={expensesQuery.data?.food_cost}
            commissions={expensesQuery.data?.commissions}
            employees={expensesQuery.data?.employees}
            compact={false}
            detailed={true}
          />
        </div>
      </div>

      {ordersQuery.isLoading ? (
        <div className="flex min-h-[300px] items-center justify-center rounded-3xl border border-[var(--line)] bg-white p-12">
          <Spinner className="h-8 w-8 text-[var(--brand)]" />
        </div>
      ) : ordersQuery.isError ? (
        <div className="rounded-3xl border border-[var(--line)] bg-white p-12 text-center text-sm text-[var(--danger)]">
          {t("loadError")}
        </div>
      ) : orders.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-3xl border border-[var(--line)] bg-white p-12 text-center">
          <Package className="h-12 w-12 text-[var(--muted)]" />
          <p className="mt-4 text-base font-semibold text-[var(--ink)]">
            {t("emptyTitle")}
          </p>
          <p className="mt-1 text-sm text-[var(--muted-2)]">
            {t("emptyHint")}
          </p>
        </div>
      ) : (
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3 md:gap-6">
          {orders.map((order) => (
            <CrmOrderCard
              key={order.id}
              order={order}
              focused={focusedOrderId === String(order.id)}
              isPatching={patchMutation.isPending && patchMutation.variables?.id === order.id}
              date={selectedDate}
              onSetStatus={(status, courierId) =>
                patchMutation.mutate({
                  id: order.id,
                  body: courierId === undefined ? { status } : { status, courier_id: courierId },
                })
              }
              onUploadReadyPhotos={(files) => {
                void (async () => {
                  const resized = await Promise.all(
                    files.map((file) => resizeImageForUpload(file, 2560)),
                  );
                  const body = new FormData();
                  body.append("status", "ready");
                  for (const file of resized) {
                    body.append("ready_images", file);
                  }
                  patchMutation.mutate({ id: order.id, body });
                })();
              }}
              onSetPaid={(isPaid, paymentType) =>
                patchMutation.mutate({
                  id: order.id,
                  body: { is_paid: isPaid, payment_type: paymentType },
                })
              }
              onTakeInWork={() =>
                patchMutation.mutate({
                  id: order.id,
                  body: { take_in_work: true },
                })
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}

function paymentTypeLabel(type: string, t: (key: string) => string): string {
  if (type === "unknown") return t("paymentUnknown");
  if (type === "cash") return t("paymentCash");
  if (type === "terminal") return t("paymentTerminal");
  if (type === "tbc") return t("paymentTbc");
  if (type === "bog") return t("paymentBog");
  if (type === "tbank") return t("paymentTbank");
  if (type === "flowwow") return t("paymentFlowwow");
  if (type === "wolt") return t("paymentWolt");
  if (type === "crypto") return t("paymentCrypto");
  if (type === "paypal") return t("paymentPaypal");
  if (type === "online") return t("paymentOnline");
  return type;
}

const NEXT_STEP_ICONS = {
  new: Check,
  in_work: Utensils,
  ready: Cake,
  client_approved: ThumbsUp,
  in_delivery: Truck,
  delivered: PackageCheck,
} as const;

function CrmOrderStatusMenu({
  order,
  isPatching,
  onSetStatus,
  onTogglePaid,
  canSetStatus,
}: {
  order: CrmOrder;
  isPatching: boolean;
  onSetStatus: (status: CrmOrderStatus) => void;
  onTogglePaid: () => void;
  canSetStatus: (status: CrmOrderStatus) => boolean;
}) {
  const t = useTranslations("crm");
  const canEditOrders = useCan("edit_orders");
  const [open, setOpen] = useState(false);
  const selectable = crmOrderSelectableStatuses(
    order.status,
    useCurrentUser().data?.username ?? "",
  ).filter((status) => status === order.status || canSetStatus(status));
  const confirmBlocked =
    order.status === "unconfirmed" && crmOrderNeedsConfirmedItems(order.items);
  if (!canEditOrders && !selectable.some((status) => status !== order.status)) {
    return null;
  }

  return (
    <div className="relative">
      <Button
        type="button"
        variant="outline"
        size="lg"
        onClick={() => setOpen((prev) => !prev)}
        disabled={isPatching}
        aria-label={t("statusMenu")}
        aria-expanded={open}
        className="h-11 w-11 shrink-0 px-0 lg:h-14 lg:w-14"
      >
        <ChevronDown className="h-4 w-4 lg:h-5 lg:w-5" />
      </Button>
      {open ? (
        <div className="absolute bottom-full right-0 z-20 mb-2 min-w-[220px] rounded-2xl border border-[var(--line)] bg-white py-1 shadow-lg">
          {confirmBlocked ? (
            <p className="px-4 py-2 text-xs text-amber-800">{t("itemsRequiredToConfirm")}</p>
          ) : null}
          {selectable.map((status) => (
            <button
              key={status}
              type="button"
              disabled={status === order.status || (confirmBlocked && status === "new")}
              onClick={() => {
                setOpen(false);
                onSetStatus(status);
              }}
              className={cn(
                "flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left text-sm font-medium hover:bg-[var(--cream)] disabled:pointer-events-none",
                status === order.status
                  ? crmOrderStatusTone(status).chip
                  : "text-[var(--ink)]",
              )}
            >
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    "h-2.5 w-2.5 rounded-full border border-[var(--line)]",
                    crmOrderStatusTone(status).chip,
                  )}
                />
                {t(CRM_ORDER_STATUS_MESSAGE_KEYS[status])}
              </span>
              {status === order.status ? (
                <Check className="h-4 w-4" />
              ) : null}
            </button>
          ))}
          {canEditOrders ? (
          <div className="my-1 border-t border-[var(--line)]" />
          ) : null}
          {canEditOrders ? (
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onTogglePaid();
            }}
            className={cn(
              "flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm font-medium hover:bg-[var(--cream)]",
              order.is_paid ? "bg-emerald-600 text-white hover:bg-emerald-700" : "text-[var(--ink)]",
            )}
          >
            {order.is_paid ? (
              <Check className="h-4 w-4" />
            ) : (
              <CreditCard className="h-4 w-4" />
            )}
            {t("markPaid")}
          </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function CrmOrderCard({
  order,
  focused,
  isPatching,
  date,
  onSetStatus,
  onUploadReadyPhotos,
  onSetPaid,
  onTakeInWork,
}: {
  order: CrmDayOrder;
  focused: boolean;
  isPatching: boolean;
  date: string;
  onSetStatus: (status: CrmOrderStatus, courierId?: number) => void;
  onUploadReadyPhotos: (files: File[]) => void;
  onSetPaid: (isPaid: boolean, paymentType: CrmOrderPaymentType) => void;
  onTakeInWork: () => void;
}) {
  const t = useTranslations("crm");
  const canEditOrders = useCan("edit_orders");
  const canEditDelivery = useCan("edit_delivery");
  const couriersQuery = useDeliveryCouriers(date, canEditDelivery && order.fulfillment_type === "delivery");
  const tasksQuery = useDeliveryTasks(date, canEditDelivery && order.fulfillment_type === "delivery");
  const assignMutation = useAssignDeliveryOrder();
  const patchTaskMutation = usePatchDeliveryTask();
  const task = (tasksQuery.data?.tasks ?? []).find((row) => row.order_id === order.id);
  const couriers = couriersQuery.data?.couriers ?? [];
  const requiresReadyPhoto = useCan("require_ready_photo");
  const currentUser = useCurrentUser();
  const hidePriceBreakdown = currentUser.data?.is_active_courier === true && !canEditOrders;
  const permissions = currentUser.data?.permissions ?? [];
  const canSetStatus = (status: CrmOrderStatus) =>
    canSetCrmOrderStatus(
      permissions,
      canEditOrders,
      order.fulfillment_type,
      status,
      currentUser.data?.username ?? "",
    );
  const canViewDeliveryTime = useCan(
    order.fulfillment_type === "pickup" ? "view_order_pickup_time" : "view_order_delivery_time",
  );
  const canViewCookingTime = useCan(
    order.fulfillment_type === "pickup"
      ? "view_order_pickup_cooking_time"
      : "view_order_delivery_cooking_time",
  );
  const canSeeOrderAddress = useCanSeeOrderAddress(order.fulfillment_type);
  const canSeeOrderContacts = useCanSeeOrderContacts(order.fulfillment_type);
  const tone = crmOrderStatusTone(order.status);
  const [activeImageIndex, setActiveImageIndex] = useState<number>(0);
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState<boolean>(false);
  const [isPaymentOpen, setIsPaymentOpen] = useState<boolean>(false);
  const [readyUploadOpen, setReadyUploadOpen] = useState(false);
  const [readyPreviewOpen, setReadyPreviewOpen] = useState(false);
  const [readyPreviewIndex, setReadyPreviewIndex] = useState(0);
  const [isClientOrdersOpen, setIsClientOrdersOpen] = useState(false);
  const [courierDialogStatus, setCourierDialogStatus] = useState<CrmOrderStatus | null>(null);
  const notifyMutation = useNotifyCrmOrderClient();
  const problemMutation = usePatchCrmOrder();
  const [notifyNotice, setNotifyNotice] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);
  const [locating, setLocating] = useState(false);
  const deleteMutation = useDeleteCrmOrder();
  const resolveYandex = useResolveYandexAddress();
  const resolveGoogle = useResolveGoogleAddress();
  const [resolvingTarget, setResolvingTarget] = useState<"address" | "yandex" | "google" | null>(
    null,
  );
  const [collapsed, setCollapsed] = useState(crmOrderIsDeliveredLike(order.status) && !focused);
  const expandedByUser = useRef(false);
  const previousStatus = useRef(order.status);

  useEffect(() => {
    if (!focused) {
      return;
    }
    setCollapsed(false);
    if (crmOrderIsDeliveredLike(order.status)) {
      expandedByUser.current = true;
    }
  }, [focused, order.status]);

  useEffect(() => {
    const previous = previousStatus.current;
    previousStatus.current = order.status;
    if (!crmOrderIsDeliveredLike(order.status)) {
      expandedByUser.current = false;
      return;
    }
    if (!crmOrderIsDeliveredLike(previous) && !expandedByUser.current) {
      setCollapsed(true);
    }
  }, [order.status]);

  useEffect(() => {
    if (order.status === "ready") {
      setReadyUploadOpen(false);
    }
  }, [order.status]);

  const images = order.images;
  const readyImages = order.ready_images;
  const readyPreview = readyImages[readyPreviewIndex] ?? readyImages[0];

  const requestStatus = (status: CrmOrderStatus) => {
    if (status === "ready") {
      setReadyUploadOpen(true);
      return;
    }
    if (
      status === "in_delivery" &&
      order.fulfillment_type === "delivery" &&
      order.delivered_by_name === null &&
      currentUser.data?.is_active_courier !== true
    ) {
      setCourierDialogStatus(status);
      return;
    }
    onSetStatus(status);
  };
  const notifyClient = () => {
    setNotifyNotice(null);
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocating(false);
        notifyMutation.mutate(
          {
            id: order.id,
            lat: position.coords.latitude,
            lng: position.coords.longitude,
          },
          {
            onSuccess: () => {
              setNotifyNotice({ tone: "ok", text: t("notifyClientSent") });
            },
            onError: (error) => {
              if (error instanceof ApiError) {
                const parsed = error.parsed<{ detail: string; retry_after: number }>();
                if (parsed === null) {
                  throw error;
                }
                if (error.status === 429) {
                  setNotifyNotice({
                    tone: "warn",
                    text: t("notifyClientCooldown", { seconds: parsed.retry_after }),
                  });
                  return;
                }
                setNotifyNotice({ tone: "warn", text: parsed.detail });
                return;
              }
              throw error;
            },
          },
        );
      },
      (error) => {
        setLocating(false);
        setNotifyNotice({
          tone: "warn",
          text: t(error.code === error.PERMISSION_DENIED ? "notifyClientGeoDenied" : "notifyClientGeoFailed"),
        });
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  };
  const activeImage = images[activeImageIndex] ?? images[0];
  const addressUrl = extractAddressUrl(order.delivery_address);
  const routeDistance =
    order.delivery_distance_meters === null
      ? null
      : formatRouteDistance(order.delivery_distance_meters);
  const routeMinutes =
    order.delivery_duration_seconds === null
      ? null
      : formatRouteMinutes(order.delivery_duration_seconds);

  const cakeNum = order.cake_price === null ? null : Number.parseFloat(order.cake_price);
  const deliveryNum = order.delivery_price === null ? null : Number.parseFloat(order.delivery_price);
  const prepayNum = order.prepayment === null ? null : Number.parseFloat(order.prepayment);
  const priceNum = cakeNum === null || deliveryNum === null ? null : cakeNum + deliveryNum;
  const remainingNum = priceNum === null || prepayNum === null ? null : Math.max(0, priceNum - prepayNum);

  const nextStatus = CRM_ORDER_NEXT_STATUS[order.status];
  const NextStepIcon = nextStatus ? NEXT_STEP_ICONS[nextStatus] : null;
  const confirmBlocked =
    order.status === "unconfirmed" &&
    nextStatus === "new" &&
    crmOrderNeedsConfirmedItems(order.items);

  const handlePaidClick = () => {
    if (!canEditOrders) return;
    if (order.is_paid) {
      if (order.payment_type === null) {
        throw new Error("Order payment type is missing.");
      }
      onSetPaid(false, order.payment_type);
      return;
    }
    setIsPaymentOpen(true);
  };

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current;
      if (crmOrderIsDeliveredLike(order.status)) {
        expandedByUser.current = !next;
      }
      return next;
    });
  };

  const collapseButton = (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={toggleCollapsed}
      aria-label={collapsed ? t("expandOrder") : t("collapseOrder")}
      aria-expanded={!collapsed}
      className="absolute right-3 top-3 z-10 h-8 w-8 shrink-0 px-0"
    >
      <ChevronDown className={cn("h-4 w-4 transition-transform", !collapsed && "rotate-180")} />
    </Button>
  );

  return (
    <div
      id={`crm-order-${order.id}`}
      className={cn(
        "relative min-w-0 rounded-2xl border shadow-sm transition-colors md:rounded-3xl",
        collapsed ? "p-3" : "p-3 sm:p-4 md:p-8",
        tone.card,
        focused && "ring-2 ring-[var(--brand)] ring-offset-2",
      )}
    >
      {collapseButton}
      {collapsed ? (
        <div className="flex min-w-0 items-center gap-2 pr-10">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            <CrmOrderTimeSlot
              timeStart={order.time_start}
              timeEnd={order.time_end}
              whenReady={order.when_ready}
              deliveryDurationSeconds={order.delivery_duration_seconds}
              layout="day"
              showDeliveryTime={canViewDeliveryTime}
              showCookingTime={canViewCookingTime}
            />
            <span
              className={cn(
                "flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold",
                order.fulfillment_type === "delivery"
                  ? "bg-amber-100 text-amber-900"
                  : "bg-blue-100 text-blue-900",
              )}
            >
              {order.fulfillment_type === "delivery" ? (
                <>
                  <Truck className="h-3.5 w-3.5" />
                  <span>{t("delivery")}</span>
                </>
              ) : (
                <>
                  <Store className="h-3.5 w-3.5" />
                  <span>{t("pickup")}</span>
                </>
              )}
            </span>
            <Link
              href={`/crm?date=${order.date}&order=${order.id}`}
              className={cn(
                "rounded-full px-2.5 py-1 text-xs font-medium text-[var(--ink)] underline-offset-2 hover:underline",
                tone.media,
              )}
            >
              #{order.id}
            </Link>
            <p className="flex min-w-0 max-w-full flex-1 items-center gap-1.5 text-sm font-medium text-[var(--ink)]">
              {order.is_problem ? <CrmProblemBadge /> : null}
              {order.is_gift ? <Gift className="h-3.5 w-3.5 shrink-0 text-[var(--brand)]" /> : null}
              {canSeeOrderContacts ? (
                <span
                  className={cn(
                    "min-w-0 flex-1 truncate",
                    order.is_gift && "rounded-md bg-red-100 px-1.5",
                  )}
                >
                  {order.contact}
                </span>
              ) : null}
            </p>
            <span
              className={cn(
                "flex items-center rounded-full px-3 py-1 text-xs font-semibold",
                tone.chip,
              )}
            >
              {t(CRM_ORDER_STATUS_MESSAGE_KEYS[order.status])}
            </span>
            {readyImages[0] ? (
              <button
                type="button"
                onClick={() => {
                  setReadyPreviewIndex(0);
                  setReadyPreviewOpen(true);
                }}
                className="relative h-8 w-8 shrink-0 overflow-hidden rounded-md border-2 border-white shadow-sm"
              >
                <img
                  src={readyImages[0].image.src}
                  srcSet={readyImages[0].image.srcset}
                  sizes="32px"
                  alt={t("readyPhotosAlt", { id: order.id })}
                  className="h-full w-full object-cover"
                />
                {readyImages.length > 1 ? (
                  <span className="absolute bottom-0 right-0 rounded-tl bg-black/70 px-1 text-[9px] font-semibold leading-tight text-white">
                    {readyImages.length}
                  </span>
                ) : null}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
      {collapsed ? null : (
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12 lg:gap-8">
        <div className="flex flex-col gap-2 lg:col-span-5 lg:gap-3">
          <div
            className={cn(
              "relative mx-auto aspect-square w-full max-w-44 overflow-hidden rounded-xl border sm:max-w-56 lg:max-w-none lg:rounded-2xl",
              tone.media,
            )}
          >
            {activeImage ? (
              <button
                type="button"
                onClick={() => setIsModalOpen(true)}
                className="group relative h-full w-full cursor-pointer focus:outline-none"
                title={t("enlargeTitle")}
              >
                <img
                  src={activeImage.image.src}
                  srcSet={activeImage.image.srcset}
                  sizes="(max-width: 1024px) 224px, 40vw"
                  alt={t("orderAlt", { id: order.id })}
                  className="h-full w-full object-contain transition-transform duration-200 group-hover:scale-[1.02]"
                  loading="lazy"
                />
                <span className="absolute bottom-3 right-3 flex h-8 w-8 items-center justify-center rounded-full bg-black/60 text-white opacity-0 transition-opacity duration-200 group-hover:opacity-100">
                  <ZoomIn className="h-4 w-4" />
                </span>
              </button>
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center gap-2 text-[var(--muted-2)]">
                <Package className="h-7 w-7 text-[var(--muted)] lg:h-10 lg:w-10" />
                <span className="text-xs lg:text-sm">{t("noImage")}</span>
              </div>
            )}
            {readyImages[0] ? (
              <button
                type="button"
                onClick={() => {
                  setReadyPreviewIndex(0);
                  setReadyPreviewOpen(true);
                }}
                className="absolute bottom-2 left-2 z-10 h-14 w-14 overflow-hidden rounded-lg border-2 border-white shadow-md"
              >
                <img
                  src={readyImages[0].image.src}
                  srcSet={readyImages[0].image.srcset}
                  sizes="56px"
                  alt={t("readyPhotosAlt", { id: order.id })}
                  className="h-full w-full object-cover"
                />
                {readyImages.length > 1 ? (
                  <span className="absolute bottom-0 right-0 rounded-tl bg-black/70 px-1 text-[10px] font-semibold leading-tight text-white">
                    {readyImages.length}
                  </span>
                ) : null}
              </button>
            ) : null}
          </div>

          {images.length > 1 ? (
            <div className="flex flex-wrap justify-center gap-1.5 lg:justify-start lg:gap-2">
              {images.map((img, idx) => (
                <button
                  type="button"
                  key={img.id}
                  onClick={() => setActiveImageIndex(idx)}
                  className={cn(
                    "relative h-11 w-11 overflow-hidden rounded-lg border-2 transition-all lg:h-16 lg:w-16 lg:rounded-xl",
                    tone.media,
                    activeImageIndex === idx
                      ? "border-[var(--brand)] ring-2 ring-[var(--brand)]/30"
                      : "border-[var(--line)] opacity-70 hover:opacity-100",
                  )}
                >
                  <img
                    src={img.image.src}
                    srcSet={img.image.srcset}
                    sizes="64px"
                    alt={t("thumbAlt", { n: idx + 1 })}
                    className="h-full w-full object-contain"
                  />
                </button>
              ))}
            </div>
          ) : null}

          {activeImage ? (
            <Dialog open={isModalOpen} onOpenChange={setIsModalOpen}>
              <DialogContent className="max-w-4xl p-4 md:p-6">
                <VisuallyHidden.Root asChild>
                  <DialogTitle>{t("orderImageTitle", { id: order.id })}</DialogTitle>
                </VisuallyHidden.Root>
                <div className="flex flex-col items-center gap-4">
                  <div className="relative flex max-h-[75vh] w-full items-center justify-center overflow-hidden rounded-2xl bg-[var(--cream)] p-2">
                    <img
                      src={activeImage.image.src}
                      srcSet={activeImage.image.srcset}
                      sizes="(max-width: 1024px) 95vw, 80vw"
                      alt={t("orderAlt", { id: order.id })}
                      className="max-h-[72vh] w-auto max-w-full object-contain"
                    />
                  </div>
                  {images.length > 1 ? (
                    <div className="flex flex-wrap justify-center gap-2">
                      {images.map((img, idx) => (
                        <button
                          type="button"
                          key={img.id}
                          onClick={() => setActiveImageIndex(idx)}
                          className={cn(
                            "relative h-16 w-16 overflow-hidden rounded-xl border-2 bg-[var(--cream)] transition-all",
                            activeImageIndex === idx
                              ? "border-[var(--brand)] ring-2 ring-[var(--brand)]/30"
                              : "border-[var(--line)] opacity-70 hover:opacity-100",
                          )}
                        >
                          <img
                            src={img.image.src}
                            srcSet={img.image.srcset}
                            sizes="64px"
                            alt={t("thumbAlt", { n: idx + 1 })}
                            className="h-full w-full object-contain"
                          />
                        </button>
                      ))}
                    </div>
                  ) : null}
                </div>
              </DialogContent>
            </Dialog>
          ) : null}
        </div>

        <div className="flex flex-col justify-between gap-3 lg:col-span-7 lg:gap-6">
          <div className="flex flex-col gap-2.5 lg:gap-4">
            <div
              className={cn(
                "flex flex-wrap items-center justify-between gap-2 border-b pb-2.5 pr-10 sm:pr-9 md:pr-5 lg:pb-4",
                tone.divider,
              )}
            >
              <div className="flex items-center gap-1.5 lg:gap-2">
                <CrmOrderTimeSlot
                  timeStart={order.time_start}
                  timeEnd={order.time_end}
                  whenReady={order.when_ready}
                  deliveryDurationSeconds={order.delivery_duration_seconds}
                  layout="day"
                  showDeliveryTime={canViewDeliveryTime}
                  showCookingTime={canViewCookingTime}
                />
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={cn(
                    "flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold",
                    order.fulfillment_type === "delivery"
                      ? "bg-amber-100 text-amber-900"
                      : "bg-blue-100 text-blue-900",
                  )}
                >
                  {order.fulfillment_type === "delivery" ? (
                    <>
                      <Truck className="h-3.5 w-3.5" />
                      <span>{t("delivery")}</span>
                    </>
                  ) : (
                    <>
                      <Store className="h-3.5 w-3.5" />
                      <span>{t("pickup")}</span>
                    </>
                  )}
                </span>
                <Link
                  href={`/crm?date=${order.date}&order=${order.id}`}
                  className={cn(
                    "rounded-full px-2.5 py-1 text-xs font-medium text-[var(--ink)] underline-offset-2 hover:underline",
                    tone.media,
                  )}
                >
                  #{order.id}
                </Link>
                {canEditOrders ? (
                  <Button asChild variant="outline" size="sm">
                    <Link href={`/crm/${order.id}/edit`}>
                      <Pencil className="mr-1.5 h-3.5 w-3.5" />
                      {t("editOrder")}
                    </Link>
                  </Button>
                ) : null}
                {order.is_problem ? <CrmProblemBadge /> : null}
                <CrmOrderActionsMenu
                  orderId={order.id}
                  clientToken={order.client_token}
                  reviewToken={order.review_token}
                  isProblem={order.is_problem}
                  onToggleProblem={
                    canEditOrders
                      ? () => {
                          problemMutation.mutate({
                            id: order.id,
                            body: { is_problem: !order.is_problem },
                          });
                        }
                      : null
                  }
                  onDelete={
                    canEditOrders
                      ? () => {
                          deleteMutation.reset();
                          setIsDeleteOpen(true);
                        }
                      : null
                  }
                />
              </div>
            </div>

            {order.client_order_count !== null && order.client_order_count >= 2 ? (
              <>
                <button
                  type="button"
                  onClick={() => setIsClientOrdersOpen(true)}
                  className="w-fit cursor-pointer rounded-full bg-orange-500 px-3 py-1 text-xs font-bold text-white hover:bg-orange-600"
                >
                  {t("repeatClient", { count: order.client_order_count })}
                </button>
                <CrmClientOrdersDialog
                  orderId={order.id}
                  count={order.client_order_count}
                  open={isClientOrdersOpen}
                  onOpenChange={setIsClientOrdersOpen}
                />
              </>
            ) : null}

            {canSeeOrderContacts ? (
            <div className="flex flex-col gap-2.5 lg:gap-4">
              <div
                className={cn(
                  "rounded-xl p-2.5 text-sm text-[var(--ink)] lg:rounded-2xl lg:p-4",
                  order.is_gift ? "bg-red-100" : tone.panelSoft,
                )}
              >
                <div className="flex items-start gap-2">
                  {order.is_gift ? (
                    <Gift className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand)]" />
                  ) : (
                    <User className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand)]" />
                  )}
                  <div className="min-w-0 flex-1">
                    <span className="font-semibold text-[10px] uppercase tracking-wider text-[var(--ink)]/60 lg:text-xs">
                      {t("contact")}
                    </span>
                    <p className="mt-0.5 break-all whitespace-pre-wrap font-medium lg:mt-1">{order.contact}</p>
                    <CrmPhoneList
                      phones={order.phones.filter((phone) => phone.party === "recipient")}
                    />
                  </div>
                </div>
              </div>

              {order.nickname ? (
                <div
                  className={cn(
                    "rounded-xl p-2.5 text-sm text-[var(--ink)] lg:rounded-2xl lg:p-4",
                    tone.panelSoft,
                  )}
                >
                  <div className="flex items-start gap-2">
                    <AtSign className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand)]" />
                    <div className="min-w-0 flex-1">
                      <span className="font-semibold text-[10px] uppercase tracking-wider text-[var(--ink)]/60 lg:text-xs">
                        {t("nickname")}
                      </span>
                      <p className="mt-0.5 break-all whitespace-pre-wrap font-medium lg:mt-1">{order.nickname}</p>
                      <CrmPhoneList
                        phones={order.phones.filter((phone) => phone.party === "sender")}
                      />
                    </div>
                  </div>
                </div>
              ) : null}
            </div>
            ) : null}

            {canSeeOrderAddress ? (
            order.fulfillment_type === "pickup" && order.delivery_address.length < 5 ? (
              <div
                className={cn(
                  "rounded-xl p-2.5 text-sm text-[var(--ink)] lg:rounded-2xl lg:p-4",
                  tone.panelSoft,
                )}
              >
                <div className="flex items-start gap-2">
                  <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand)]" />
                  <div>
                    <span className="font-semibold text-[10px] uppercase tracking-wider text-[var(--ink)]/60 lg:text-xs">
                      {t("deliveryAddress")}
                    </span>
                    <div className="mt-0.5 lg:mt-1">
                      <span className="flex w-fit items-center gap-1 rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-900">
                        <Store className="h-3.5 w-3.5" />
                        <span>{t("pickup")}</span>
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            ) : order.delivery_address ? (
              <div
                className={cn(
                  "w-full rounded-xl p-2.5 text-sm text-[var(--ink)] lg:rounded-2xl lg:p-4",
                  tone.panelSoft,
                )}
              >
                <div className="flex items-start gap-2">
                  <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand)]" />
                  <div className="min-w-0 flex-1">
                    <span className="font-semibold text-[10px] uppercase tracking-wider text-[var(--ink)]/60 lg:text-xs">
                      {t("deliveryAddress")}
                    </span>
                    {resolvingTarget === "address" && resolveYandex.isPending ? (
                      <p className="mt-0.5 flex items-center gap-2 font-medium lg:mt-1">
                        <Spinner className="h-4 w-4 text-[var(--brand)]" />
                        {t("resolvingAddress")}
                      </p>
                    ) : addressUrl !== null ? (
                      <a
                        href={addressUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-0.5 block cursor-pointer break-all whitespace-pre-wrap text-left font-medium lg:mt-1"
                      >
                        {order.delivery_address}
                      </a>
                    ) : (
                      <button
                        type="button"
                        disabled={resolveYandex.isPending || resolveGoogle.isPending}
                        onClick={() => {
                          if (resolveYandex.isPending || resolveGoogle.isPending) return;
                          setResolvingTarget("address");
                          resolveYandex.mutate(order.delivery_address, {
                            onSuccess: (data) => {
                              window.open(data.url, "_blank", "noopener,noreferrer");
                            },
                            onSettled: () => setResolvingTarget(null),
                          });
                        }}
                        className="mt-0.5 block w-full cursor-pointer break-all whitespace-pre-wrap text-left font-medium lg:mt-1"
                      >
                        {order.delivery_address}
                      </button>
                    )}
                  </div>
                  <span className="flex shrink-0 flex-col items-center gap-0.5 self-start">
                    <span className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={resolveYandex.isPending || resolveGoogle.isPending}
                        aria-label={t("openYandexMaps")}
                        onClick={() => {
                          if (resolveYandex.isPending || resolveGoogle.isPending) return;
                          setResolvingTarget("yandex");
                          resolveYandex.mutate(order.delivery_address, {
                            onSuccess: (data) => {
                              window.open(data.url, "_blank", "noopener,noreferrer");
                            },
                            onSettled: () => setResolvingTarget(null),
                          });
                        }}
                        className="text-[var(--brand)] hover:opacity-80 disabled:opacity-50"
                      >
                        {resolvingTarget === "yandex" && resolveYandex.isPending ? (
                          <Spinner className="h-6 w-6 text-[var(--brand)]" />
                        ) : (
                          <YandexMapsIcon className="h-6 w-6" />
                        )}
                      </button>
                      <button
                        type="button"
                        disabled={resolveYandex.isPending || resolveGoogle.isPending}
                        aria-label={t("openGoogleMaps")}
                        onClick={() => {
                          if (resolveYandex.isPending || resolveGoogle.isPending) return;
                          setResolvingTarget("google");
                          resolveGoogle.mutate(order.delivery_address, {
                            onSuccess: (data) => {
                              window.open(data.url, "_blank", "noopener,noreferrer");
                            },
                            onSettled: () => setResolvingTarget(null),
                          });
                        }}
                        className="text-[var(--brand)] hover:opacity-80 disabled:opacity-50"
                      >
                        {resolvingTarget === "google" && resolveGoogle.isPending ? (
                          <Spinner className="h-6 w-6 text-[var(--brand)]" />
                        ) : (
                          <GoogleMapsIcon className="h-6 w-6" />
                        )}
                      </button>
                    </span>
                    {routeDistance !== null && routeMinutes !== null ? (
                      <>
                        <span className="whitespace-nowrap text-[10px] leading-none text-[var(--muted-2)]">
                          {t("routeValue", {
                            distance: t(routeDistance.key, { value: routeDistance.value }),
                            duration: t("routeMinutes", {
                              value: routeMinutes,
                            }),
                          })}
                        </span>
                        <span
                          className={cn(
                            "h-1.5 w-full rounded-full",
                            routeMinutes < 10
                              ? "bg-emerald-500"
                              : routeMinutes < 20
                                ? "bg-orange-500"
                                : "bg-red-500",
                          )}
                        />
                      </>
                    ) : null}
                  </span>
                </div>
              </div>
            ) : null
            ) : null}

            {order.weight.trim() !== "" || order.filling.trim() !== "" ? (
              <div className="grid grid-cols-2 gap-2 lg:gap-3">
                {order.weight.trim() !== "" ? (
                  <div
                    className={cn(
                      "rounded-xl border p-2.5 lg:rounded-2xl lg:p-3.5",
                      tone.panel,
                    )}
                  >
                    <span className="text-[10px] font-medium uppercase tracking-wider text-[var(--muted-2)] lg:text-xs">
                      {t("weight")}
                    </span>
                    <p className="mt-0.5 font-semibold text-[var(--ink)] lg:mt-1">{order.weight}</p>
                  </div>
                ) : null}
                {order.filling.trim() !== "" ? (
                  <div
                    className={cn(
                      "rounded-xl border p-2.5 lg:rounded-2xl lg:p-3.5",
                      tone.panel,
                    )}
                  >
                    <span className="text-[10px] font-medium uppercase tracking-wider text-[var(--muted-2)] lg:text-xs">
                      {t("filling")}
                    </span>
                    <p className="mt-0.5 font-semibold text-[var(--ink)] lg:mt-1">{order.filling}</p>
                  </div>
                ) : null}
              </div>
            ) : null}

            {order.items.length > 0 ? (
              <div
                className={cn(
                  "rounded-xl border p-2.5 lg:rounded-2xl lg:p-3.5",
                  tone.panel,
                )}
              >
                <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-wider text-[var(--muted-2)] lg:text-xs">
                  <Cake className="h-3.5 w-3.5" />
                  <span>{t("items.section")}</span>
                </div>
                <ul className="mt-0.5 grid gap-1.5 lg:mt-1">
                  {crmCardItems(order.items).map((item) => {
                    const title = item.tech_card_name ?? "";
                    const prefix = item.quantity > 1 ? `${item.quantity} × ` : "";
                    const weight =
                      item.weight_kg === null ? "" : ` · ${formatItemWeight(item.weight_kg)} ${t("items.kg")}`;
                    const hasSurcharge =
                      item.modifiers.some((row) => row.price !== null) || item.lines.some((line) => line.price !== null);
                    const headerPrice = hasSurcharge ? item.base_price : item.price;
                    return (
                      <li key={item.id} className="text-sm text-[var(--ink)]">
                        <p className="flex items-start gap-1.5 font-medium">
                          {item.needs_review ? (
                            <TriangleAlert
                              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600"
                              aria-label={t("items.needsReview")}
                            />
                          ) : null}
                          <span className="min-w-0 flex-1">
                            {prefix}
                            {title}
                            {weight}
                          </span>
                          {!hidePriceBreakdown && headerPrice !== null ? (
                            <span className="shrink-0 tabular-nums">{formatAed(headerPrice)}</span>
                          ) : null}
                        </p>
                        {item.modifiers.map((row) => (
                          <p key={row.id} className="flex items-start gap-1.5 text-xs text-[var(--muted-2)]">
                            <span className="min-w-0 flex-1">
                              {row.quantity > 1 ? `${row.modifier_name} × ${row.quantity}` : row.modifier_name}
                            </span>
                            {!hidePriceBreakdown && row.price !== null ? (
                              <span className="shrink-0 tabular-nums text-[var(--ink)]">{formatAed(row.price)}</span>
                            ) : null}
                          </p>
                        ))}
                        {item.lines.map((line) =>
                          line.price === null ? null : (
                            <p key={line.id} className="flex items-start gap-1.5 text-xs text-[var(--muted-2)]">
                              <span className="min-w-0 flex-1">{line.name}</span>
                              {!hidePriceBreakdown ? (
                                <span className="shrink-0 tabular-nums text-[var(--ink)]">{formatAed(line.price)}</span>
                              ) : null}
                            </p>
                          ),
                        )}
                        {item.comment !== "" ? (
                          <p className="break-all whitespace-pre-wrap text-xs text-[var(--muted-2)]">{item.comment}</p>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}

            {order.description ? (
              <div
                className={cn(
                  "rounded-xl border p-2.5 lg:rounded-2xl lg:p-3.5",
                  tone.panel,
                )}
              >
                <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-wider text-[var(--muted-2)] lg:text-xs">
                  <FileText className="h-3.5 w-3.5" />
                  <span>{t("notes")}</span>
                </div>
                <p className="mt-0.5 break-all whitespace-pre-wrap text-sm text-[var(--ink)] lg:mt-1">
                  {order.description}
                </p>
              </div>
            ) : null}

            {order.internal_description ? (
              <div
                className={cn(
                  "rounded-xl border p-2.5 lg:rounded-2xl lg:p-3.5",
                  tone.panel,
                )}
              >
                <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-wider text-[var(--muted-2)] lg:text-xs">
                  <Lock className="h-3.5 w-3.5" />
                  <span>{t("internalNotes")}</span>
                </div>
                <p className="mt-0.5 break-all whitespace-pre-wrap text-sm text-[var(--ink)] lg:mt-1">
                  {order.internal_description}
                </p>
              </div>
            ) : null}

            {priceNum !== null && cakeNum !== null && deliveryNum !== null && prepayNum !== null && remainingNum !== null && order.payment_type !== null ? (
            <div
              className={cn(
                "grid grid-cols-2 gap-2 rounded-xl p-2.5 sm:grid-cols-4 lg:gap-3 lg:rounded-2xl lg:p-4",
                tone.panelSoft,
              )}
            >
                  <div>
                    <span className="text-xs text-[var(--muted-2)]">{t("price")}</span>
                    <p className="mt-0.5 text-base font-bold text-[var(--ink)]">
                      {formatAed(priceNum)}
                    </p>
                    {hidePriceBreakdown ? null : (
                    <p className="text-[10px] leading-tight text-[var(--muted-2)]">
                      {t("priceSplit", {
                        cake: formatAmount(cakeNum),
                        delivery: formatAmount(deliveryNum),
                      })}
                    </p>
                    )}
                  </div>
                  <div>
                    <span className="text-xs text-[var(--muted-2)]">{t("prepaid")}</span>
                    <p className="mt-0.5 text-base font-semibold text-[var(--ink)]">
                      {formatAed(prepayNum)}
                    </p>
                  </div>
                  <div>
                    <span className="text-xs text-[var(--muted-2)]">{t("remaining")}</span>
                    <p
                      className={cn(
                        "mt-0.5 text-base font-bold",
                        remainingNum > 0 ? "text-[var(--danger)]" : "text-emerald-700",
                      )}
                    >
                      {formatAed(remainingNum)}
                    </p>
                  </div>
                  <div>
                    <span className="text-xs text-[var(--muted-2)]">{t("paymentMethod")}</span>
                    <p className="mt-0.5 text-sm font-semibold text-[var(--ink)]">
                      {paymentTypeLabel(order.payment_type, t)}
                    </p>
                  </div>
            </div>
            ) : null}
            <CrmPaymentLinkField
              orderId={order.id}
              paymentUrl={order.payment_url}
              remaining={remainingNum}
            />
          </div>

          <div className="flex flex-col gap-2 pt-1 sm:gap-3 lg:pt-2">
            <div className="flex flex-wrap items-center gap-1.5 lg:gap-2">
              <span
                className={cn(
                  "flex items-center rounded-full px-3 py-1 text-xs font-semibold",
                  tone.chip,
                )}
              >
                {t(CRM_ORDER_STATUS_MESSAGE_KEYS[order.status])}
              </span>
              {order.created_by_name ? (
                <span className="flex items-center gap-1 rounded-full bg-sky-100 px-3 py-1 text-xs font-semibold text-sky-900">
                  <User className="h-3.5 w-3.5" />
                  <span>
                    {order.created_by_gender === "male" ? t("placedBy") : t("placedByFemale")}
                  </span>
                  {order.created_by_telegram_url ? (
                    <a
                      href={order.created_by_telegram_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2"
                    >
                      {order.created_by_name}
                    </a>
                  ) : (
                    <span>{order.created_by_name}</span>
                  )}
                </span>
              ) : null}
              {order.taken_by_name ? (
                <span className="flex items-center gap-1 rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-900">
                  <Utensils className="h-3.5 w-3.5" />
                  {order.taken_by_telegram_url ? (
                    <a
                      href={order.taken_by_telegram_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2"
                    >
                      {order.taken_by_name}
                    </a>
                  ) : (
                    <span>{order.taken_by_name}</span>
                  )}
                  <span>
                    {crmOrderCookingIsPast(order.status)
                      ? order.taken_by_gender === "male"
                        ? t("cookedPaws")
                        : t("cookedPawsFemale")
                      : t("cookingPaws")}
                  </span>
                </span>
              ) : null}
              {order.delivered_by_name ? (
                <span className="flex items-center gap-1 rounded-full bg-violet-100 px-3 py-1 text-xs font-semibold text-violet-900">
                  <Truck className="h-3.5 w-3.5" />
                  {order.delivered_by_telegram_url ? (
                    <a
                      href={order.delivered_by_telegram_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2"
                    >
                      {order.delivered_by_name}
                    </a>
                  ) : (
                    <span>{order.delivered_by_name}</span>
                  )}
                  <span>
                    {crmOrderIsDeliveredLike(order.status)
                      ? order.delivered_by_gender === "male"
                        ? t("deliveredBy")
                        : t("deliveredByFemale")
                      : order.status === "in_delivery"
                        ? t("delivering")
                        : t("assignedCourier")}
                  </span>
                </span>
              ) : null}
              {canEditDelivery && order.fulfillment_type === "delivery" ? (
                <div className="flex min-w-[180px] items-center gap-2">
                  <SearchSelect
                    options={couriers.map((courier) => ({
                      value: String(courier.id),
                      label: courier.work_day
                        ? `${courier.name} · ${t("courierWorkDay")}`
                        : courier.name,
                    }))}
                    value={task === undefined ? "" : String(task.courier_id)}
                    onChange={(value) => {
                      if (value === "") {
                        return;
                      }
                      const courierId = Number(value);
                      if (task === undefined) {
                        assignMutation.mutate({ orderId: order.id, courierId });
                        return;
                      }
                      patchTaskMutation.mutate({ id: task.id, courierId });
                    }}
                    placeholder={order.delivered_by_name === null ? t("assignCourier") : t("replaceCourier")}
                    required={false}
                    name={null}
                    className="min-w-[180px]"
                    onCreate={null}
                    createPending={false}
                    keepSelectedOnDigit={false}
                  />
                  {task !== undefined ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => patchTaskMutation.mutate({ id: task.id, courierId: null })}
                    >
                      {t("unassignCourier")}
                    </Button>
                  ) : null}
                </div>
              ) : null}
              <button
                type="button"
                onClick={handlePaidClick}
                disabled={isPatching || !canEditOrders}
                className={cn(
                  "flex cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold transition-colors disabled:pointer-events-none disabled:opacity-60",
                  order.is_paid
                    ? "bg-emerald-600 text-white hover:bg-emerald-700"
                    : "border border-[var(--line)] bg-white text-[var(--muted-2)] hover:bg-[var(--cream-soft)]",
                )}
              >
                {order.is_paid ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  <CreditCard className="h-3.5 w-3.5" />
                )}
                {order.is_paid ? t("paid") : t("notPaid")}
              </button>
              {isPatching ? <Spinner className="h-4 w-4 text-[var(--brand)]" /> : null}
            </div>
            <div className="flex items-stretch justify-end gap-2 sm:gap-3">
              {confirmBlocked ? (
                <p className="text-xs text-amber-800">{t("itemsRequiredToConfirm")}</p>
              ) : null}
              {notifyNotice ? (
                <p className={cn("text-xs", notifyNotice.tone === "ok" ? "text-emerald-800" : "text-amber-800")}>
                  {notifyNotice.text}
                </p>
              ) : null}
              {order.status === "in_delivery" ? (
                <Button
                  type="button"
                  size="lg"
                  variant="outline"
                  onClick={notifyClient}
                  disabled={locating || notifyMutation.isPending}
                  className="h-11 flex-1 px-2 font-semibold whitespace-normal leading-tight lg:h-14 lg:px-8 lg:whitespace-nowrap"
                >
                  {locating || notifyMutation.isPending ? (
                    <Spinner className="h-5 w-5" />
                  ) : (
                    <span className="flex items-center gap-1 text-xs lg:gap-2 lg:text-sm">
                      <MessageSquare className="h-4 w-4 lg:h-5 lg:w-5" />
                      {t("notifyClient")}
                    </span>
                  )}
                </Button>
              ) : null}
              {nextStatus && NextStepIcon && canSetStatus(nextStatus) ? (
                <Button
                  type="button"
                  size="lg"
                  onClick={() => {
                    if (nextStatus === "in_work") {
                      onTakeInWork();
                    } else {
                      requestStatus(nextStatus);
                    }
                  }}
                  disabled={isPatching || confirmBlocked}
                  className="h-11 flex-1 px-2 font-semibold whitespace-normal leading-tight lg:h-14 lg:px-8 lg:whitespace-nowrap"
                >
                  {isPatching ? (
                    <Spinner className="h-5 w-5" />
                  ) : (
                    <span className="flex items-center gap-1 text-xs lg:gap-2 lg:text-sm">
                      <NextStepIcon className="h-4 w-4 lg:h-5 lg:w-5" />
                      {t(CRM_ORDER_NEXT_STEP_MESSAGE_KEYS[nextStatus])}
                    </span>
                  )}
                </Button>
              ) : null}
              <CrmOrderStatusMenu
                order={order}
                isPatching={isPatching}
                onSetStatus={requestStatus}
                onTogglePaid={handlePaidClick}
                canSetStatus={canSetStatus}
              />
            </div>
          </div>
        </div>
      </div>
      )}
      <CrmReadyPhotosDialog
        open={readyUploadOpen}
        onOpenChange={setReadyUploadOpen}
        existing={readyImages.map((img) => ({
          id: img.id,
          src: img.image.src,
          srcset: img.image.srcset,
        }))}
        required={requiresReadyPhoto}
        isPending={isPatching}
        onConfirm={onUploadReadyPhotos}
      />
      {readyPreview ? (
        <Dialog open={readyPreviewOpen} onOpenChange={setReadyPreviewOpen}>
          <DialogContent className="max-w-4xl p-4 md:p-6">
            <VisuallyHidden.Root asChild>
              <DialogTitle>{t("readyPhotosAlt", { id: order.id })}</DialogTitle>
            </VisuallyHidden.Root>
            <div className="flex flex-col items-center gap-4">
              <div className="relative flex max-h-[75vh] w-full items-center justify-center overflow-hidden rounded-2xl bg-[var(--cream)] p-2">
                <img
                  src={readyPreview.image.src}
                  srcSet={readyPreview.image.srcset}
                  sizes="(max-width: 1024px) 95vw, 80vw"
                  alt={t("readyPhotosAlt", { id: order.id })}
                  className="max-h-[72vh] w-auto max-w-full object-contain"
                />
              </div>
              {readyImages.length > 1 ? (
                <div className="flex flex-wrap justify-center gap-2">
                  {readyImages.map((img, idx) => (
                    <button
                      type="button"
                      key={img.id}
                      onClick={() => setReadyPreviewIndex(idx)}
                      className={cn(
                        "relative h-16 w-16 overflow-hidden rounded-xl border-2 bg-[var(--cream)] transition-all",
                        readyPreviewIndex === idx
                          ? "border-[var(--brand)] ring-2 ring-[var(--brand)]/30"
                          : "border-[var(--line)] opacity-70 hover:opacity-100",
                      )}
                    >
                      <img
                        src={img.image.src}
                        srcSet={img.image.srcset}
                        sizes="64px"
                        alt={t("readyPhotosAlt", { id: order.id })}
                        className="h-full w-full object-cover"
                      />
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
          </DialogContent>
        </Dialog>
      ) : null}
      {isPaymentOpen && order.payment_type !== null ? (
        <CrmPaymentTypeDialog
          open={isPaymentOpen}
          onOpenChange={setIsPaymentOpen}
          paymentType={order.payment_type}
          isPending={isPatching}
          onConfirm={(paymentType) => {
            onSetPaid(true, paymentType);
            setIsPaymentOpen(false);
          }}
        />
      ) : null}
      <CrmCourierAssignDialog
        open={courierDialogStatus !== null}
        onOpenChange={(open) => {
          if (!open) {
            setCourierDialogStatus(null);
          }
        }}
        couriers={couriers}
        isPending={isPatching}
        onConfirm={(courierId) => {
          if (courierDialogStatus === null) {
            return;
          }
          onSetStatus(courierDialogStatus, courierId);
          setCourierDialogStatus(null);
        }}
      />
      {canEditOrders ? (
        <CrmDeleteOrderDialog
          open={isDeleteOpen}
          onOpenChange={setIsDeleteOpen}
          isPending={deleteMutation.isPending}
          isError={deleteMutation.isError}
          onConfirm={() =>
            deleteMutation.mutate(order.id, {
              onSuccess: () => setIsDeleteOpen(false),
            })
          }
        />
      ) : null}
    </div>
  );
}
