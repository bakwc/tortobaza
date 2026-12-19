"use client";

import { useEffect, useRef, useState } from "react";
import { CheckoutBasket } from "@/components/checkout/CheckoutBasket";
import { CheckoutStepOne } from "./CheckoutStepOne";
import { emptyDraft, loadDraft, saveDraft, type CheckoutDraft } from "@/lib/checkout-draft";
import { useCart } from "@/hooks/useCart";
import { track } from "@/lib/umami";

export function CheckoutPageClient() {
  const [draft, setDraft] = useState(emptyDraft);
  const [hydrated, setHydrated] = useState(false);
  const viewed = useRef(false);
  const { data: cart } = useCart();

  useEffect(() => {
    setDraft(loadDraft());
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (!hydrated || cart === undefined || viewed.current) return;
    viewed.current = true;
    track("view-checkout", {
      item_count: cart.items.reduce((sum, item) => sum + item.quantity, 0),
      value: cart.subtotal,
    });
  }, [hydrated, cart]);

  const updateDraft = (updater: (prev: CheckoutDraft) => CheckoutDraft) => {
    setDraft((prev) => {
      const next = updater(prev);
      saveDraft(next);
      return next;
    });
  };

  if (!hydrated) {
    return <div className="h-64 animate-pulse rounded-3xl bg-white/40" />;
  }

  return (
    <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_360px]">
      <CheckoutStepOne draft={draft} onDraftChange={updateDraft} />
      <CheckoutBasket
        fulfillmentType={draft.fulfillment_type}
        promoCode={draft.promo_code}
      />
    </div>
  );
}
