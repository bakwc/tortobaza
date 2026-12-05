"use client";

import { useEffect, useRef, type ReactNode, type SelectHTMLAttributes } from "react";
import { useTranslations } from "next-intl";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export function Field({
  label,
  children,
  className,
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={cn("flex flex-col gap-1.5", className)}>
      <span className="text-xs font-medium uppercase tracking-wide text-[var(--ink)]/60">{label}</span>
      {children}
    </label>
  );
}

export function NativeSelect({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={cn(
        "h-12 w-full rounded-full border border-[var(--line)] bg-white px-5 text-sm text-[var(--ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand)]/30",
        className,
      )}
    />
  );
}

export function GroupSelect({
  ids,
  selected,
  onChange,
}: {
  ids: number[];
  selected: number[];
  onChange: (ids: number[], checked: boolean) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const chosen = ids.filter((id) => selected.includes(id)).length;
  const checked = ids.length > 0 && chosen === ids.length;
  const indeterminate = chosen > 0 && !checked;
  useEffect(() => {
    if (ref.current !== null) ref.current.indeterminate = indeterminate;
  }, [indeterminate]);
  return (
    <input
      ref={ref}
      type="checkbox"
      checked={checked}
      aria-checked={indeterminate ? "mixed" : checked}
      onChange={(event) => onChange(ids, event.target.checked)}
      className="h-4 w-4 accent-[var(--brand)]"
    />
  );
}

export function CheckboxField({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label
      className={cn(
        "flex items-center gap-2 text-sm text-[var(--ink)]",
        disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer",
      )}
    >
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="h-4 w-4 accent-[var(--brand)]"
      />
      {label}
    </label>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-3xl border border-[var(--line)] bg-white p-6 shadow-sm", className)}>
      {children}
    </section>
  );
}

export function CardTitle({ children }: { children: ReactNode }) {
  return (
    <h2 className="text-sm font-semibold uppercase tracking-wide text-[var(--ink)]/50">{children}</h2>
  );
}

function collectMessages(value: unknown, out: string[]): void {
  if (typeof value === "string") {
    out.push(value);
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) collectMessages(item, out);
    return;
  }
  if (value && typeof value === "object") {
    for (const item of Object.values(value)) collectMessages(item, out);
  }
}

export function apiErrorMessage(error: unknown, fallback: string): string | null {
  if (!error) return null;
  if (error instanceof ApiError) {
    const messages: string[] = [];
    collectMessages(error.parsed(), messages);
    if (messages.length > 0) return messages.join(" ");
    const detail = error.detail.trim();
    if (detail !== "" && !detail.startsWith("<")) return detail.slice(0, 500);
    return fallback;
  }
  if (error instanceof Error && error.message !== "") return error.message;
  return fallback;
}

export function ErrorText({ error }: { error: unknown }) {
  const t = useTranslations("stock");
  const message = apiErrorMessage(error, t("saveError"));
  if (!message) return null;
  return <p className="text-sm text-[var(--danger)]">{message}</p>;
}

export function LoadingBlock() {
  return (
    <div className="flex min-h-[30vh] items-center justify-center">
      <Spinner className="h-6 w-6 text-[var(--brand)]" />
    </div>
  );
}

export function QueryState({
  isLoading,
  isError,
  children,
}: {
  isLoading: boolean;
  isError: boolean;
  children: ReactNode;
}) {
  const t = useTranslations("stock");
  if (isError) return <p className="text-sm text-[var(--danger)]">{t("loadError")}</p>;
  if (isLoading) return <LoadingBlock />;
  return children;
}

export function formatQuantity(value: string): string {
  const number = Number(value);
  return Number.isInteger(number) ? String(number) : String(Number(number.toFixed(3)));
}

export function lossPercentText(quantity: string | null, loss: string): string | null {
  if (quantity === null || quantity.trim() === "" || loss.trim() === "") return null;
  const net = Number(quantity.replace(",", "."));
  const waste = Number(loss.replace(",", "."));
  if (!Number.isFinite(net) || !Number.isFinite(waste) || waste <= 0 || net + waste <= 0) return null;
  const rounded = Number(((waste / (net + waste)) * 100).toFixed(2));
  return Number.isInteger(rounded) ? String(rounded) : String(rounded);
}

export function formatLossLabel(quantity: string | null, loss: string, unit: string): string {
  const percent = lossPercentText(quantity, loss);
  if (percent === null) return "";
  return `${formatQuantity(loss)} ${unit} (${percent}%)`;
}

export function formatLineAmount(quantity: string | null, unit: string): string {
  if (quantity === null) return "—";
  return `${formatQuantity(quantity)} ${unit}`;
}

export function lineGrams(quantity: string | null, quantityUnit: string, gramsPerUnit: string | null): number {
  if (quantity === null || quantity.trim() === "") return 0;
  const amount = Number(quantity.replace(",", "."));
  if (!Number.isFinite(amount)) return 0;
  if (quantityUnit === "g") return amount;
  if (quantityUnit === "ml") {
    if (gramsPerUnit === null || gramsPerUnit.trim() === "") return amount;
    return amount * Number(gramsPerUnit.replace(",", "."));
  }
  if (quantityUnit === "pcs" && gramsPerUnit !== null && gramsPerUnit.trim() !== "") {
    return amount * Number(gramsPerUnit.replace(",", "."));
  }
  return 0;
}

export function gramTotal(
  lines: { quantity: string | null; quantity_unit: string; grams_per_unit: string | null }[],
): number {
  let total = 0;
  for (const line of lines) {
    total += lineGrams(line.quantity, line.quantity_unit, line.grams_per_unit);
  }
  return Math.round(total * 1000) / 1000;
}

export function formatMoney(value: string): string {
  return `${Number(value).toFixed(2)} ₾`;
}

export function formatUnitCost(value: string): string {
  const trimmed = value.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
  return `${trimmed} ₾`;
}
