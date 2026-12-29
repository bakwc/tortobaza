"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { useCan } from "@/hooks/useAuth";
import { useFinanceScope } from "@/hooks/useFinanceScope";
import { useFinanceOrderLinkCandidates, useLinkFinanceOrder } from "@/hooks/useFinanceTransactions";
import type { FinanceOrderLink, FinanceOrderLinkCandidate } from "@/lib/api/types";
import { crmOrderTotal, formatAed, formatCrmCompactDate, formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAYMENT_TYPE_MESSAGE_KEYS = {
  unknown: "paymentUnknown",
  cash: "paymentCash",
  terminal: "paymentTerminal",
  tbc: "paymentTbc",
  bog: "paymentBog",
  tbank: "paymentTbank",
  flowwow: "paymentFlowwow",
  wolt: "paymentWolt",
  crypto: "paymentCrypto",
  paypal: "paymentPaypal",
  online: "paymentOnline",
} as const;

function recipientLine(contact: string): string {
  const line = contact.split("\n")[0] ?? "";
  return line.trim();
}

export function FinanceOrderLinkDialog({
  order,
  onClose,
}: {
  order: FinanceOrderLink | null;
  onClose: () => void;
}) {
  const t = useTranslations("finance");
  const crm = useTranslations("crm");
  const locale = useLocale();
  const { scope } = useFinanceScope();
  const canEdit = useCan("edit_finance");
  const query = useFinanceOrderLinkCandidates(order === null ? null : order.id, scope);
  const mutation = useLinkFinanceOrder(scope);
  const [selected, setSelected] = useState<number[]>([]);
  const open = order !== null;

  function toggle(id: number) {
    setSelected((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  function close() {
    setSelected([]);
    mutation.reset();
    onClose();
  }

  function submit() {
    if (order === null || selected.length === 0) return;
    mutation.mutate(
      { orderId: order.id, transactionIds: selected },
      { onSuccess: close },
    );
  }

  const recipient = order === null ? "" : recipientLine(order.contact);
  const prepayment = order === null ? 0 : Number.parseFloat(order.prepayment);

  return (
    <Dialog open={open} onOpenChange={(next) => (next ? undefined : close())}>
      <DialogContent className="w-[min(560px,calc(100vw-1.5rem))] overflow-y-auto">
        <div className="grid gap-4 px-5 pb-6 pt-5">
          <div className="pr-12">
            <DialogTitle className="text-lg font-semibold text-[var(--ink)]">
              {t("orderLinksCandidatesTitle")}
            </DialogTitle>
            <DialogDescription className="sr-only">{t("orderLinksCandidatesTitle")}</DialogDescription>
          </div>
          {order !== null ? (
            <div className="grid gap-1 rounded-2xl border border-[var(--line)] bg-[var(--cream-soft)] px-3 py-2">
              <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-sm font-semibold text-[var(--ink)]">#{order.id}</span>
                <span className="text-sm font-semibold text-[var(--ink)]">
                  {formatCrmCompactDate(order.date, locale)}
                </span>
                <span className="text-sm font-bold text-[var(--ink)]">{formatAed(crmOrderTotal(order))}</span>
                {prepayment > 0 ? (
                  <span className="text-xs font-medium text-[var(--ink)]">
                    {t("orderLinksPrepayment", { amount: formatAed(order.prepayment) })}
                  </span>
                ) : null}
                <span className="rounded-full bg-white/80 px-2 py-0.5 text-[10px] font-semibold text-[var(--ink)]">
                  {crm(PAYMENT_TYPE_MESSAGE_KEYS[order.payment_type])}
                </span>
              </div>
              {recipient !== "" ? (
                <span className="truncate text-sm font-medium text-[var(--ink)]">{recipient}</span>
              ) : null}
            </div>
          ) : null}
          {query.isError ? (
            <p className="text-sm text-[var(--danger)]">{t("loadError")}</p>
          ) : query.isPending || !query.data ? (
            <div className="flex min-h-40 items-center justify-center">
              <Spinner className="h-6 w-6 text-[var(--brand)]" />
            </div>
          ) : query.data.candidates.length === 0 ? (
            <p className="text-sm text-[var(--muted-2)]">{t("orderLinksCandidatesEmpty")}</p>
          ) : (
            <div className="grid gap-2">
              {query.data.candidates.map((candidate) => (
                <CandidateRow
                  key={candidate.id}
                  candidate={candidate}
                  locale={locale}
                  selected={selected.includes(candidate.id)}
                  selectable={canEdit}
                  onToggle={() => toggle(candidate.id)}
                />
              ))}
            </div>
          )}
          {mutation.isError ? <p className="text-sm text-[var(--danger)]">{t("loadError")}</p> : null}
          {canEdit ? (
            <div className="flex justify-end">
              <Button
                type="button"
                onClick={submit}
                disabled={selected.length === 0 || mutation.isPending || query.isPending}
              >
                {mutation.isPending ? <Spinner className="h-4 w-4" /> : t("orderLinksBind")}
              </Button>
            </div>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function CandidateRow({
  candidate,
  locale,
  selected,
  selectable,
  onToggle,
}: {
  candidate: FinanceOrderLinkCandidate;
  locale: string;
  selected: boolean;
  selectable: boolean;
  onToggle: () => void;
}) {
  const t = useTranslations("finance");
  const title = candidate.counterparty_name || candidate.description || `#${candidate.id}`;
  const reasons = [
    candidate.identifier_match ? t("orderLinksReasonIdentifier") : null,
    candidate.amount_target === "identifier" ? null : t(`orderLinksReasonTarget.${candidate.amount_target}`),
    candidate.amount_precision === "identifier"
      ? null
      : t(`orderLinksReasonPrecision.${candidate.amount_precision}`),
    t("orderLinksReasonDays", { days: candidate.day_distance }),
    candidate.account_match ? t("orderLinksReasonAccountMatch") : t("orderLinksReasonAccountOther"),
  ].filter((item) => item !== null);
  const body = (
    <div className="grid min-w-0 flex-1 gap-0.5 text-sm">
      <div className="flex items-baseline justify-between gap-2">
        <span className="min-w-0 truncate font-semibold text-[var(--ink)]">{title}</span>
        <span className="shrink-0 font-bold text-[var(--ink)]">
          {formatMoney(candidate.amount, candidate.account_currency)}
        </span>
      </div>
      <span className="text-xs text-[var(--muted-2)]">
        {formatCrmCompactDate(candidate.date, locale)} · {candidate.account_name} · #{candidate.id}
      </span>
      {candidate.description !== "" && candidate.counterparty_name !== "" ? (
        <span className="whitespace-pre-wrap break-words text-xs text-[var(--muted-2)]">
          {candidate.description}
        </span>
      ) : null}
      <span className="text-xs font-medium text-[var(--ink)]">{reasons.join(" · ")}</span>
    </div>
  );
  if (!selectable) {
    return <div className="rounded-xl border border-[var(--line)] bg-white px-3 py-2">{body}</div>;
  }
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-2 rounded-xl border px-3 py-2",
        selected ? "border-[var(--brand)] bg-[var(--cream)]" : "border-[var(--line)] bg-white",
      )}
    >
      <input
        type="checkbox"
        checked={selected}
        onChange={onToggle}
        className="mt-1 h-4 w-4 accent-[var(--brand)]"
      />
      {body}
    </label>
  );
}
