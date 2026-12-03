"use client";

import { useTranslations } from "next-intl";
import { QueryState, formatMoney, formatQuantity } from "@/components/menu/ui";
import { useStockMovements } from "@/hooks/useStock";
import { Link } from "@/i18n/navigation";
import type { StockComponentBody, StockMovement } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export function movementDocumentHref(document: StockMovement["document"]): string {
  if (document.type === "supply") return `/inventory/supplies?supply=${document.id}`;
  if (document.type === "production") return `/inventory/productions?production=${document.id}`;
  if (document.type === "finished_production") return `/inventory/finished?production=${document.id}`;
  if (document.type === "write_off") return `/inventory/write-offs?write_off=${document.id}`;
  if (document.type === "inventory_count") return `/inventory/inventory-counts?count=${document.id}`;
  return `/crm/${document.id}/edit`;
}

export function MovementsTable({ component }: { component: StockComponentBody }) {
  const t = useTranslations("stock");
  const kinds = useTranslations("stock.movementKinds");
  const units = useTranslations("stock.units");
  const movements = useStockMovements(component);
  return (
    <QueryState isLoading={movements.isLoading} isError={movements.isError}>
      <div className="mt-4 grid text-sm">
        <div className="grid grid-cols-[6.5rem_1fr_auto_auto] gap-3 text-xs font-semibold uppercase tracking-wide text-[var(--ink)]/50">
          <span>{t("date")}</span>
          <span>{t("movementKind")}</span>
          <span className="text-right">{t("quantity")}</span>
          <span className="text-right">{t("unitCost")}</span>
        </div>
        {(movements.data ?? []).map((movement) => (
          <Link
            key={movement.id}
            href={movementDocumentHref(movement.document)}
            className="grid grid-cols-[6.5rem_1fr_auto_auto] items-center gap-3 border-t border-[var(--line)] py-2 text-[var(--ink)] hover:bg-[var(--cream)]"
          >
            <span>{movement.date}</span>
            <span>
              {kinds(movement.kind)}
              {movement.document.type === "crm_order" ? ` #${movement.document.id}` : ""}
            </span>
            <span
              className={cn(
                "text-right",
                Number(movement.quantity) < 0 ? "text-[var(--danger)]" : "text-emerald-700",
              )}
            >
              {formatQuantity(movement.quantity)} {units(movement.unit)}
            </span>
            <span className="text-right">
              {movement.unit_cost !== undefined ? formatMoney(movement.unit_cost) : "—"}
            </span>
          </Link>
        ))}
      </div>
    </QueryState>
  );
}
