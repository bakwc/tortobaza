"use client";

import { Suspense } from "react";
import { useTranslations } from "next-intl";
import { CrmAuthGate } from "@/components/crm/CrmAuthGate";
import { CrmOverflowMenu } from "@/components/crm/CrmOverflowMenu";
import { useCan } from "@/hooks/useAuth";

export default function PigsPage() {
  const t = useTranslations("crm");
  const allowed = useCan("view_pigs");

  return (
    <CrmAuthGate>
      {allowed ? (
        <iframe src="/pigs/index.html" className="fixed inset-0 h-full w-full border-0" title="pigs" />
      ) : (
        <div className="mx-auto w-full max-w-5xl px-4 py-8">
          <div className="flex justify-end">
            <Suspense>
              <CrmOverflowMenu />
            </Suspense>
          </div>
          <div className="mx-auto max-w-md px-4 py-16 text-center text-sm text-[var(--ink)]">{t("adminOnly")}</div>
        </div>
      )}
    </CrmAuthGate>
  );
}
