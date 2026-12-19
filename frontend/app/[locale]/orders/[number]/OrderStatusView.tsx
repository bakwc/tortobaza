"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check } from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { PayPalPayButtons } from "@/components/checkout/PayPalPayButtons";
import { submitLibertyPaymentForm } from "@/lib/liberty-pay";
import { rememberOrder } from "@/lib/order-history";
import { formatAed, formatOrderTimeslot } from "@/lib/format";
import { track } from "@/lib/umami";
import type { Order } from "@/lib/api/types";

const STATUS_TONE: Record<string, string> = {
  pending: "bg-amber-100 text-amber-900",
  confirmed: "bg-emerald-100 text-emerald-900",
  preparing: "bg-sky-100 text-sky-900",
  ready: "bg-emerald-100 text-emerald-900",
  delivered: "bg-emerald-100 text-emerald-900",
  cancelled: "bg-rose-100 text-rose-900",
};

export function OrderStatusView({
  order,
  paymentResult,
}: {
  order: Order;
  paymentResult?: "success" | "error" | "cancel" | null;
}) {
  const locale = useLocale();
  const t = useTranslations("orders");
  const [payError, setPayError] = useState<string | null>(null);
  const [paypalResult, setPaypalResult] = useState<"success" | "error" | "cancel" | null>(null);
  const trackedPaymentResult = useRef(false);
  const cardPayment = useQuery({
    queryKey: ["liberty-payment-enabled"],
    queryFn: () => api.getLibertyPaymentEnabled(),
  });
  const paypalConfig = useQuery({
    queryKey: ["paypal-config"],
    queryFn: () => api.getPayPalConfig(),
    enabled: order.payment_method === "paypal" && order.payment_status !== "paid",
  });
  const cardPaymentEnabled = cardPayment.data?.enabled ?? false;

  const statusLabelMap = useMemo(
    () => ({
      pending: t("statusPending"),
      confirmed: t("statusConfirmed"),
      preparing: t("statusPreparing"),
      ready: t("statusReady"),
      delivered: t("statusDelivered"),
      cancelled: t("statusCancelled"),
    }),
    [t],
  );

  const paymentLabelMap = useMemo(
    () => ({
      paypal: t("paymentPayPal"),
      card: t("paymentCard"),
      cash: t("paymentCash"),
      bank_transfer: t("paymentBank"),
    }),
    [t],
  );

  useEffect(() => {
    rememberOrder(order.number, order.lookup_token);
  }, [order.number, order.lookup_token]);

  useEffect(() => {
    if (paymentResult === null || paymentResult === undefined || trackedPaymentResult.current) return;
    trackedPaymentResult.current = true;
    const payload = {
      order_number: order.number,
      payment_method: order.payment_method,
      total: order.total,
    };
    if (paymentResult === "success") {
      track("purchase", payload);
      return;
    }
    if (paymentResult === "error") {
      track("payment-error", payload);
      return;
    }
    track("payment-cancel", payload);
  }, [paymentResult, order.number, order.payment_method, order.total]);

  const startPayment = useMutation({
    mutationFn: () =>
      api.startLibertyPayment({
        number: order.number,
        token: order.lookup_token,
      }),
    onSuccess: (payment) => {
      track("payment-start", {
        order_number: order.number,
        payment_method: order.payment_method,
        total: order.total,
      });
      submitLibertyPaymentForm(payment);
    },
    onError: (e) => {
      let message = t("paymentStartFail");
      if (e instanceof ApiError) {
        const parsed = e.parsed<Record<string, unknown>>();
        if (parsed) {
          const flat = Object.values(parsed).flat();
          if (flat.length > 0) message = String(flat[0]);
        } else if (e.detail) {
          message = e.detail;
        }
      }
      setPayError(message);
    },
  });

  const shownPaymentResult = paypalResult ?? paymentResult;

  const paymentResultMessage = useMemo(() => {
    if (shownPaymentResult === "success") return t("paymentSuccess");
    if (shownPaymentResult === "error") return t("paymentError");
    if (shownPaymentResult === "cancel") return t("paymentCancel");
    return null;
  }, [shownPaymentResult, t]);

  const paymentResultTone = useMemo(() => {
    if (shownPaymentResult === "success") return "bg-emerald-100 text-emerald-900";
    if (shownPaymentResult === "error") return "bg-rose-100 text-rose-900";
    if (shownPaymentResult === "cancel") return "bg-amber-100 text-amber-900";
    return "";
  }, [shownPaymentResult]);

  const showPayButton =
    cardPaymentEnabled &&
    order.payment_method === "card" &&
    order.payment_status !== "paid";
  const paypalClientId = paypalConfig.data?.enabled ? paypalConfig.data.client_id : "";
  const showPayPalButtons =
    order.payment_method === "paypal" &&
    order.payment_status !== "paid" &&
    paypalResult !== "success" &&
    paypalClientId.length > 0;

  const tone = STATUS_TONE[order.status] ?? "bg-amber-100 text-amber-900";
  const label =
    statusLabelMap[order.status as keyof typeof statusLabelMap] ?? order.status;

  const paymentMethodLabel =
    paymentLabelMap[order.payment_method as keyof typeof paymentLabelMap] ?? order.payment_method;

  return (
    <div className="mt-6 space-y-6">
      {paymentResultMessage ? (
        <div className={`rounded-3xl p-4 text-sm ring-1 ring-[var(--line)] ${paymentResultTone}`}>
          {paymentResultMessage}
        </div>
      ) : null}
      <div className="rounded-3xl bg-white p-6 ring-1 ring-[var(--line)]">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-[var(--brand)] text-[var(--brand-foreground)]">
            <Check className="h-6 w-6" />
          </span>
          <div>
            <p className="text-sm text-[var(--ink)]/60">{t("orderPlaced")}</p>
            <h1 className="font-display text-3xl">{t("headingNumber", { number: order.number })}</h1>
          </div>
        </div>
        <span className={`mt-4 inline-flex rounded-full px-3 py-1 text-xs font-medium ${tone}`}>
          {label}
        </span>

        <dl className="mt-6 grid gap-4 text-sm sm:grid-cols-2">
          <Field label={t("customerLabel")}>
            {order.customer_name}
            <br />
            {order.customer_phone}
            {order.customer_email ? (
              <>
                <br />
                {order.customer_email}
              </>
            ) : null}
            {order.customer_instagram ? (
              <>
                <br />
                {t("instagramColon")} {order.customer_instagram}
              </>
            ) : null}
            {order.customer_telegram ? (
              <>
                <br />
                {t("telegramColon")} {order.customer_telegram}
              </>
            ) : null}
          </Field>
          <Field label={t("fulfillmentLabel")}>
            {order.fulfillment_type === "delivery"
              ? t("deliveryFulfillment")
              : t("pickupFulfillment")}
            {order.timeslot_start && order.timeslot_end ? (
              <>
                <br />
                {formatOrderTimeslot(order.timeslot_start, order.timeslot_end, locale)}
              </>
            ) : null}
          </Field>
          {order.delivery_address ? (
            <Field label={t("addressLabel")}>
              {order.delivery_address.building}, {order.delivery_address.street}
              {order.delivery_address.apartment ? `, ${order.delivery_address.apartment}` : ""}
              <br />
              {order.delivery_address.city}
              {order.delivery_address.postal_code ? `, ${order.delivery_address.postal_code}` : ""}
            </Field>
          ) : null}
          {order.pickup_location ? (
            <Field label={t("pickupLocationLabel")}>
              {order.pickup_location.name}
              <br />
              {order.pickup_location.address}
            </Field>
          ) : null}
          <Field label={t("paymentLabel")}>
            {paymentMethodLabel} · <span className="text-[var(--ink)]/60">{order.payment_status}</span>
          </Field>
          {showPayPalButtons ? (
            <div className="sm:col-span-2">
              <PayPalPayButtons
                orderNumber={order.number}
                lookupToken={order.lookup_token}
                clientId={paypalClientId}
                total={order.total}
                onPaid={() => {
                  track("purchase", {
                    order_number: order.number,
                    payment_method: order.payment_method,
                    total: order.total,
                  });
                  setPaypalResult("success");
                }}
                onError={() => {
                  track("payment-error", {
                    order_number: order.number,
                    payment_method: order.payment_method,
                    total: order.total,
                  });
                  setPaypalResult("error");
                }}
                onCancel={() => {
                  track("payment-cancel", {
                    order_number: order.number,
                    payment_method: order.payment_method,
                    total: order.total,
                  });
                  setPaypalResult("cancel");
                }}
              />
            </div>
          ) : null}
          {showPayButton ? (
            <div className="sm:col-span-2">
              <button
                type="button"
                onClick={() => {
                  setPayError(null);
                  startPayment.mutate();
                }}
                disabled={startPayment.isPending}
                className="rounded-2xl bg-[var(--brand)] px-5 py-3 text-sm font-medium text-[var(--brand-foreground)] disabled:opacity-60"
              >
                {paymentResult === "error" || paymentResult === "cancel"
                  ? t("retryPayment")
                  : t("payNow")}
              </button>
              {payError ? <p className="mt-2 text-sm text-[var(--danger)]">{payError}</p> : null}
            </div>
          ) : null}
          {order.comment ? <Field label={t("commentLabel")}>{order.comment}</Field> : null}
        </dl>
      </div>

      <div className="rounded-3xl bg-white p-6 ring-1 ring-[var(--line)]">
        <h2 className="font-display text-2xl">{t("itemsHeading")}</h2>
        <ul className="mt-4 divide-y divide-[var(--line)]">
          {order.items.map((item) => (
            <li key={item.id} className="flex items-baseline justify-between py-3 text-sm">
              <span className="pr-3">
                <span className="text-[var(--ink)]/60">x{item.quantity}</span> {item.product_name}
                {item.options.length > 0 ? (
                  <span className="block text-xs text-[var(--ink)]/60">
                    {item.options.map((o) => `${o.group_name}: ${o.option_name}`).join(" · ")}
                  </span>
                ) : null}
              </span>
              <span className="font-medium tabular-nums">{formatAed(item.line_total)}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-4 space-y-1 border-t border-[var(--line)] pt-4 text-sm">
          <Row label={t("subtotalRow")} value={formatAed(order.subtotal)} />
          {Number.parseFloat(order.discount_total) > 0 ? (
            <Row
              label={t("discountRow")}
              value={`−${formatAed(order.discount_total)}`}
              tone="text-[var(--brand)]"
            />
          ) : null}
          {Number.parseFloat(order.delivery_fee) > 0 ? (
            <Row label={t("deliveryFeeRow")} value={formatAed(order.delivery_fee)} />
          ) : null}
          <Row label={t("totalRow")} value={formatAed(order.total)} bold />
        </dl>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-[var(--ink)]/50">{label}</dt>
      <dd className="mt-1 leading-relaxed text-[var(--ink)]/80">{children}</dd>
    </div>
  );
}

function Row({
  label,
  value,
  tone,
  bold,
}: {
  label: string;
  value: string;
  tone?: string;
  bold?: boolean;
}) {
  return (
    <div className={`flex justify-between ${tone ?? ""} ${bold ? "text-base" : ""}`}>
      <dt className={bold ? "font-medium" : "text-[var(--ink)]/60"}>{label}</dt>
      <dd className={bold ? "font-semibold tabular-nums" : "tabular-nums"}>{value}</dd>
    </div>
  );
}
