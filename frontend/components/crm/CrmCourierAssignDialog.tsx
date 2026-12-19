"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { Spinner } from "@/components/ui/spinner";
import type { DeliveryCourier } from "@/lib/api/types";

export function CrmCourierAssignDialog({
  open,
  onOpenChange,
  couriers,
  isPending,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  couriers: DeliveryCourier[];
  isPending: boolean;
  onConfirm: (courierId: number) => void;
}) {
  const t = useTranslations("crm");
  const [value, setValue] = useState("");

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(420px,calc(100vw-1.5rem))] max-w-[420px] p-6">
        <DialogTitle className="pr-10 text-lg font-semibold text-[var(--ink)]">
          {t("chooseCourier")}
        </DialogTitle>
        <div className="mt-4">
          <SearchSelect
            options={couriers.map((courier) => ({
              value: String(courier.id),
              label: courier.work_day
                ? `${courier.name} · ${t("courierWorkDay")}`
                : courier.name,
            }))}
            value={value}
            onChange={setValue}
            placeholder={t("assignCourier")}
            required={true}
            name={null}
            className=""
            onCreate={null}
            createPending={false}
            keepSelectedOnDigit={false}
          />
        </div>
        <div className="mt-6 flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {t("cancelDelete")}
          </Button>
          <Button
            type="button"
            disabled={value === "" || isPending}
            onClick={() => onConfirm(Number(value))}
          >
            {isPending ? <Spinner className="h-4 w-4" /> : t("assignCourier")}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
