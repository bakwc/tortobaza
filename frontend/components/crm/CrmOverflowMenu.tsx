"use client";

import { useState, type ComponentType } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { BookOpen, ChartColumn, ClipboardList, Contact, Globe, History, Images, LogOut, MessageSquare, MoreHorizontal, PiggyBank, Receipt, Sparkles, UserRound, Users, Wallet, Warehouse } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCan, useCurrentUser, useLogout } from "@/hooks/useAuth";
import { useRsgePendingCount } from "@/hooks/useRsgePendingCount";
import { Link, usePathname } from "@/i18n/navigation";

type MenuItem = {
  key: string;
  href: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  active: boolean;
};

function isUnder(pathname: string, base: string): boolean {
  return pathname === base || pathname.startsWith(`${base}/`);
}

function PendingBadge({ count }: { count: number }) {
  if (count === 0) return null;
  return (
    <span className="inline-flex min-w-5 animate-pulse items-center justify-center rounded-full bg-red-600 px-1.5 text-xs font-bold text-white">
      {count}
    </span>
  );
}

export function CrmOverflowMenu() {
  const t = useTranslations("crm");
  const logout = useLogout();
  const currentUser = useCurrentUser();
  const canViewOrders = useCan("view_orders");
  const canViewLeads = useCan("view_leads");
  const canViewAnalytics = useCan("view_analytics");
  const canViewFinance = useCan("view_finance");
  const canViewWishlist = useCan("view_wishlist");
  const canViewEmployees = useCan("view_employees");
  const canViewSchedule = useCan("view_schedule");
  const canViewRsge = useCan("view_rsge");
  const canViewMenu = useCan("view_menu");
  const canViewInventory = useCan("view_inventory");
  const canViewFinished = useCan("view_finished");
  const canViewHistory = useCan("view_history");
  const canViewGallery = useCan("view_gallery");
  const canViewClients = useCan("view_clients");
  const canViewCatalog = useCan("view_catalog");
  const canViewPigs = useCan("view_pigs");
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [open, setOpen] = useState(false);
  const monthParam = searchParams.get("month");
  const dateParam = searchParams.get("date");
  const month = monthParam ?? (dateParam ? dateParam.slice(0, 7) : null);
  const scope = searchParams.get("scope");
  const financeParams = new URLSearchParams();
  if (month) financeParams.set("month", month);
  if (scope === "personal" || scope === "business") financeParams.set("scope", scope);
  const financeQuery = financeParams.toString();
  const financeHref = financeQuery ? `/finance?${financeQuery}` : "/finance";
  const analyticsHref = month ? `/analytics?month=${month}` : "/analytics";
  const pendingQuery = useRsgePendingCount(canViewRsge);
  const pendingCount = pendingQuery.data?.count ?? 0;
  const internalName = currentUser.data?.internal_name.trim() ?? "";
  const displayName = internalName !== "" ? internalName : (currentUser.data?.username ?? "");
  const rsgeHref =
    pendingQuery.data !== undefined && pendingQuery.data.count > 0
      ? pendingQuery.data.section === "invoices"
        ? `/rsge/invoices?month=${pendingQuery.data.month}`
        : `/rsge?month=${pendingQuery.data.month}`
      : "/rsge";

  const items: MenuItem[] = [
    ...(canViewOrders
      ? [
          {
            key: "orders",
            href: "/crm",
            label: t("ordersSection"),
            icon: ClipboardList,
            active: isUnder(pathname, "/crm"),
          },
        ]
      : []),
    ...(canViewLeads
      ? [
          {
            key: "leads",
            href: "/leads",
            label: t("leadsSection"),
            icon: MessageSquare,
            active: isUnder(pathname, "/leads"),
          },
        ]
      : []),
    ...(canViewAnalytics
      ? [
          {
            key: "analytics",
            href: analyticsHref,
            label: t("analyticsSection"),
            icon: ChartColumn,
            active: isUnder(pathname, "/analytics"),
          },
        ]
      : []),
    ...(canViewFinance
      ? [
          {
            key: "finance",
            href: financeHref,
            label: t("finance"),
            icon: Wallet,
            active: isUnder(pathname, "/finance"),
          },
        ]
      : []),
    ...(canViewWishlist
      ? [
          {
            key: "wishlist",
            href: "/wishlist",
            label: t("wishlistSection"),
            icon: Sparkles,
            active: isUnder(pathname, "/wishlist"),
          },
        ]
      : []),
    ...(canViewEmployees || canViewSchedule
      ? [
          {
            key: "employees",
            href: canViewEmployees ? "/employees" : "/employees/schedule",
            label: t("employeesSection"),
            icon: Users,
            active: isUnder(pathname, "/employees"),
          },
        ]
      : []),
    ...(canViewRsge
      ? [
          {
            key: "rsge",
            href: rsgeHref,
            label: t("rsgeSection"),
            icon: Receipt,
            active: isUnder(pathname, "/rsge"),
          },
        ]
      : []),
    ...(canViewGallery
      ? [
          {
            key: "gallery",
            href: "/gallery",
            label: t("gallerySection"),
            icon: Images,
            active: isUnder(pathname, "/gallery"),
          },
        ]
      : []),
    ...(canViewClients
      ? [
          {
            key: "clients",
            href: "/clients",
            label: t("clientsSection"),
            icon: Contact,
            active: isUnder(pathname, "/clients"),
          },
        ]
      : []),
    ...(canViewMenu
      ? [
          {
            key: "menu",
            href: "/menu",
            label: t("menuSection"),
            icon: BookOpen,
            active: isUnder(pathname, "/menu"),
          },
        ]
      : []),
    ...(canViewCatalog
      ? [
          {
            key: "site",
            href: "/site",
            label: t("siteSection"),
            icon: Globe,
            active: isUnder(pathname, "/site"),
          },
        ]
      : []),
    ...(canViewInventory || canViewFinished
      ? [
          {
            key: "inventory",
            href: canViewInventory ? "/inventory" : "/inventory/finished",
            label: t("inventorySection"),
            icon: Warehouse,
            active: isUnder(pathname, "/inventory"),
          },
        ]
      : []),
    ...(canViewHistory
      ? [
          {
            key: "history",
            href: "/history",
            label: t("historySection"),
            icon: History,
            active: isUnder(pathname, "/history"),
          },
        ]
      : []),
    ...(canViewPigs
      ? [
          {
            key: "pigs",
            href: "/pigs",
            label: t("pigsSection"),
            icon: PiggyBank,
            active: isUnder(pathname, "/pigs"),
          },
        ]
      : []),
  ];

  return (
    <div className="flex items-center gap-2">
      {displayName !== "" ? (
        <div className="flex select-none flex-col items-center text-[var(--ink)]" title={displayName}>
          <UserRound className="h-5 w-5" />
          <span className="max-w-[90px] truncate text-[11px] leading-tight">{displayName}</span>
        </div>
      ) : null}
      <div className="relative">
        <Button
          type="button"
          variant="outline"
          size="icon"
          onClick={() => setOpen((prev) => !prev)}
          aria-label={t("menu")}
          aria-expanded={open}
          className={pendingCount > 0 ? "w-auto gap-1.5 px-2.5" : undefined}
        >
          <MoreHorizontal className="h-4 w-4" />
          <PendingBadge count={pendingCount} />
        </Button>
        {open ? (
          <div className="absolute right-0 z-20 mt-2 min-w-[180px] rounded-2xl border border-[var(--line)] bg-white py-1 shadow-lg">
            {items.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.key}
                  href={item.href}
                  aria-current={item.active ? "page" : undefined}
                  className={`flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm font-medium text-[var(--ink)] ${
                    item.active ? "bg-[var(--brand)]/15" : "hover:bg-[var(--cream)]"
                  }`}
                  onClick={() => setOpen(false)}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                  {item.key === "rsge" && pendingCount > 0 ? (
                    <span className="ml-auto">
                      <PendingBadge count={pendingCount} />
                    </span>
                  ) : null}
                </Link>
              );
            })}
            <div className="my-1 border-t border-[var(--line)]" />
            <button
              type="button"
              className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm font-medium text-[var(--ink)] hover:bg-[var(--cream)] disabled:opacity-50"
              onClick={() => {
                setOpen(false);
                logout.mutate(undefined, {
                  onSuccess: () => {
                    window.location.reload();
                  },
                });
              }}
              disabled={logout.isPending}
            >
              <LogOut className="h-4 w-4" />
              {t("signOut")}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
