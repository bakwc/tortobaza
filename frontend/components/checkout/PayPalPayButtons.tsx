"use client";

import { useEffect, useRef } from "react";
import { PayPalButtons, PayPalScriptProvider } from "@paypal/react-paypal-js";
import { useRouter } from "@/i18n/navigation";
import { api } from "@/lib/api";
import { track } from "@/lib/umami";

export function PayPalPayButtons({
  orderNumber,
  lookupToken,
  clientId,
  total,
  onPaid,
  onError,
  onCancel,
}: {
  orderNumber: string;
  lookupToken: string;
  clientId: string;
  total: string;
  onPaid: () => void;
  onError: () => void;
  onCancel: () => void;
}) {
  const router = useRouter();
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    track("payment-start", {
      order_number: orderNumber,
      payment_method: "paypal",
      total,
    });
  }, [orderNumber, total]);

  return (
    <PayPalScriptProvider
      options={{
        clientId,
        currency: "USD",
        intent: "capture",
        components: "buttons",
        enableFunding: "card",
      }}
    >
      <PayPalButtons
        style={{ layout: "vertical" }}
        createOrder={async () => {
          const created = await api.createPayPalOrder({
            number: orderNumber,
            token: lookupToken,
          });
          return created.paypal_order_id;
        }}
        onApprove={async (data) => {
          await api.capturePayPalOrder({
            number: orderNumber,
            token: lookupToken,
            paypal_order_id: data.orderID,
          });
          router.refresh();
          onPaid();
        }}
        onError={() => {
          onError();
        }}
        onCancel={() => {
          onCancel();
        }}
      />
    </PayPalScriptProvider>
  );
}
