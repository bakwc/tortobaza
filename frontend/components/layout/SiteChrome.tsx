"use client";

import type { ReactNode } from "react";
import { usePathname } from "@/i18n/navigation";

export function SiteChrome({
  header,
  footer,
  children,
}: {
  header: ReactNode;
  footer: ReactNode;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const hideChrome =
    pathname === "/crm" ||
    pathname.startsWith("/crm/") ||
    pathname === "/leads" ||
    pathname.startsWith("/leads/") ||
    pathname === "/finance" ||
    pathname.startsWith("/finance/") ||
    pathname === "/wishlist" ||
    pathname.startsWith("/wishlist/") ||
    pathname === "/menu" ||
    pathname.startsWith("/menu/") ||
    pathname === "/inventory" ||
    pathname.startsWith("/inventory/") ||
    pathname === "/rsge" ||
    pathname.startsWith("/rsge/") ||
    pathname === "/analytics" ||
    pathname.startsWith("/analytics/") ||
    pathname === "/history" ||
    pathname.startsWith("/history/") ||
    pathname === "/gallery" ||
    pathname.startsWith("/gallery/") ||
    pathname === "/clients" ||
    pathname.startsWith("/clients/") ||
    pathname === "/employees" ||
    pathname.startsWith("/employees/") ||
    pathname === "/attendance" ||
    pathname.startsWith("/attendance/") ||
    pathname === "/site" ||
    pathname.startsWith("/site/") ||
    pathname === "/pigs" ||
    pathname.startsWith("/pigs/");

  return (
    <>
      {hideChrome ? null : header}
      <main className="flex-1">{children}</main>
      {hideChrome ? null : footer}
    </>
  );
}
