"use client";

import { useTranslations } from "next-intl";
import { CircleAlert } from "lucide-react";

export function CrmProblemBadge() {
  const t = useTranslations("crm");
  return (
    <span
      className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-red-600 text-white"
      title={t("problemOrder")}
      aria-label={t("problemOrder")}
    >
      <CircleAlert className="h-3.5 w-3.5" />
    </span>
  );
}
