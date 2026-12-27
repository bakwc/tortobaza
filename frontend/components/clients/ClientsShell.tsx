"use client";

import type { ReactNode } from "react";
import { useTranslations } from "next-intl";
import { SectionShell, type SectionTab } from "@/components/menu/SectionShell";

export type ClientsSection = "clients" | "reviews" | "sms";

export function ClientsShell({ section, children }: { section: ClientsSection; children: ReactNode }) {
  const t = useTranslations("clients");
  const tabs: SectionTab[] = [
    { key: "clients", href: "/clients", label: t("title") },
    { key: "reviews", href: "/clients/reviews", label: t("reviews") },
    { key: "sms", href: "/clients/sms", label: t("sms") },
  ];
  return (
    <SectionShell active={section} permission="view_clients" tabs={tabs}>
      {children}
    </SectionShell>
  );
}
