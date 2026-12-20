import type { CrmOrderStatus } from "@/lib/api/types";

export const CRM_ORDER_STATUSES = [
  "unconfirmed",
  "new",
  "in_work",
  "ready",
  "client_approved",
  "in_delivery",
  "delivered",
  "eaten_by_opossums",
] as const;

export const CRM_ORDER_STATUS_MESSAGE_KEYS = {
  unconfirmed: "statusUnconfirmed",
  new: "statusNew",
  in_work: "statusInWork",
  ready: "statusReady",
  client_approved: "statusClientApproved",
  in_delivery: "statusInDelivery",
  delivered: "statusDelivered",
  eaten_by_opossums: "statusEatenByOpossums",
} as const;

export const CRM_CLIENT_ORDER_STATUS_MESSAGE_KEYS = {
  unconfirmed: "clientStatusUnconfirmed",
  new: "clientStatusNew",
  in_work: "clientStatusInWork",
  ready: "clientStatusReady",
  client_approved: "clientStatusClientApproved",
  in_delivery: "clientStatusInDelivery",
  delivered: "clientStatusDelivered",
} as const;

export const CRM_ORDER_NEXT_STATUS = {
  unconfirmed: "new",
  new: "in_work",
  in_work: "ready",
  ready: "client_approved",
  client_approved: "in_delivery",
  in_delivery: "delivered",
  delivered: null,
  eaten_by_opossums: null,
} as const satisfies Record<CrmOrderStatus, CrmOrderStatus | null>;

export const CRM_ORDER_NEXT_STEP_MESSAGE_KEYS = {
  new: "nextStepNew",
  in_work: "takeInWork",
  ready: "nextStepReady",
  client_approved: "nextStepClientApproved",
  in_delivery: "nextStepInDelivery",
  delivered: "nextStepDelivered",
} as const;

type CrmOrderStatusTone = {
  card: string;
  media: string;
  panel: string;
  panelSoft: string;
  divider: string;
  chip: string;
};

const TONES: Record<CrmOrderStatus, CrmOrderStatusTone> = {
  unconfirmed: {
    card: "border-zinc-300 bg-zinc-200",
    media: "border-zinc-200 bg-zinc-100",
    panel: "border-zinc-200/80 bg-white/70",
    panelSoft: "border border-zinc-200/80 bg-white/80",
    divider: "border-zinc-200",
    chip: "bg-zinc-500 text-white",
  },
  new: {
    card: "border-[var(--line)] bg-white",
    media: "border-[var(--line)] bg-[var(--cream)]",
    panel: "border-[var(--line)]",
    panelSoft: "bg-[var(--cream-soft)]",
    divider: "border-[var(--line)]",
    chip: "bg-[var(--cream)] text-[var(--ink)]",
  },
  in_work: {
    card: "border-orange-300 bg-orange-100",
    media: "border-orange-200 bg-white",
    panel: "border-orange-200/80 bg-white/70",
    panelSoft: "border border-orange-200/80 bg-white/80",
    divider: "border-orange-200",
    chip: "bg-orange-600 text-white",
  },
  ready: {
    card: "border-yellow-300 bg-yellow-100",
    media: "border-yellow-200 bg-white",
    panel: "border-yellow-200/80 bg-white/70",
    panelSoft: "border border-yellow-200/80 bg-white/80",
    divider: "border-yellow-200",
    chip: "bg-yellow-500 text-white",
  },
  client_approved: {
    card: "border-emerald-300 bg-emerald-100",
    media: "border-emerald-200 bg-white",
    panel: "border-emerald-200/80 bg-white/70",
    panelSoft: "border border-emerald-200/80 bg-white/80",
    divider: "border-emerald-200",
    chip: "bg-emerald-600 text-white",
  },
  in_delivery: {
    card: "border-violet-300 bg-violet-100",
    media: "border-violet-200 bg-white",
    panel: "border-violet-200/80 bg-white/70",
    panelSoft: "border border-violet-200/80 bg-white/80",
    divider: "border-violet-200",
    chip: "bg-violet-600 text-white",
  },
  delivered: {
    card: "border-sky-300 bg-sky-100",
    media: "border-sky-200 bg-white",
    panel: "border-sky-200/80 bg-white/70",
    panelSoft: "border border-sky-200/80 bg-white/80",
    divider: "border-sky-200",
    chip: "bg-sky-600 text-white",
  },
  eaten_by_opossums: {
    card: "border-pink-300 bg-pink-100",
    media: "border-pink-200 bg-white",
    panel: "border-pink-200/80 bg-white/70",
    panelSoft: "border border-pink-200/80 bg-white/80",
    divider: "border-pink-200",
    chip: "bg-pink-600 text-white",
  },
};

export function crmOrderIsDeliveredLike(status: CrmOrderStatus): boolean {
  return status === "delivered" || status === "eaten_by_opossums";
}

export function canSetCrmOrderStatus(
  permissions: readonly string[],
  canEditOrders: boolean,
  fulfillmentType: "delivery" | "pickup",
  status: CrmOrderStatus,
  username: string,
): boolean {
  if (status === "eaten_by_opossums") return username === "fippo";
  if (canEditOrders) return true;
  const party = fulfillmentType === "pickup" ? "pickup" : "delivery";
  return permissions.includes(`set_order_${party}_status_${status}`);
}

export function crmOrderSelectableStatuses(
  status: CrmOrderStatus,
  username: string,
): readonly CrmOrderStatus[] {
  const statuses = status === "unconfirmed" ? (["unconfirmed", "new"] as const) : CRM_ORDER_STATUSES;
  if (username === "fippo") return statuses;
  return statuses.filter((value) => value !== "eaten_by_opossums" || value === status);
}

export function crmOrderNeedsConfirmedItems(
  items: readonly { needs_review: boolean }[],
): boolean {
  return items.length === 0 || items.some((item) => item.needs_review);
}

export function crmOrderCookingIsPast(status: CrmOrderStatus): boolean {
  return (
    status === "ready" ||
    status === "client_approved" ||
    status === "in_delivery" ||
    crmOrderIsDeliveredLike(status)
  );
}

export function crmOrderDeliveryIsPast(status: CrmOrderStatus): boolean {
  return crmOrderIsDeliveredLike(status);
}

export function crmOrderStatusTone(status: CrmOrderStatus): CrmOrderStatusTone {
  return TONES[status];
}
