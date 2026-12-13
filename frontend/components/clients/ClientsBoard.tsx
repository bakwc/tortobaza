"use client";

import { Suspense, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { SectionShell, type SectionTab } from "@/components/menu/SectionShell";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useCrmClients } from "@/hooks/useClients";
import { Link, useRouter } from "@/i18n/navigation";
import { formatMoney } from "@/lib/format";

const SORT_FIELDS = ["name", "nickname", "orders", "last", "first"] as const;

function localeTag(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

function dayLabel(iso: string | null, locale: string, empty: string): string {
  if (iso === null) return empty;
  const [year, month, day] = iso.split("-");
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
}

function queryHref(params: URLSearchParams): string {
  const query = params.toString();
  return query ? `/clients?${query}` : "/clients";
}

function pageHref(searchParams: { toString(): string }, page: number): string {
  const params = new URLSearchParams(searchParams.toString());
  params.set("page", String(page));
  return queryHref(params);
}

function nextOrdering(current: string, field: string): string {
  if (current === field) return `-${field}`;
  if (current === `-${field}`) return field;
  return field === "last" || field === "orders" || field === "first" ? `-${field}` : field;
}

export function ClientsBoard() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto flex min-h-[40vh] w-full max-w-5xl items-center justify-center px-4 py-8">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      }
    >
      <ClientsBoardContent />
    </Suspense>
  );
}

function ClientsBoardContent() {
  const t = useTranslations("clients");
  const locale = useLocale();
  const router = useRouter();
  const searchParams = useSearchParams();
  const page = Number(searchParams.get("page") ?? "1");
  const name = searchParams.get("name") ?? "";
  const nickname = searchParams.get("nickname") ?? "";
  const phone = searchParams.get("phone") ?? "";
  const ordersMin = searchParams.get("orders_min") ?? "";
  const ordersMax = searchParams.get("orders_max") ?? "";
  const lastFrom = searchParams.get("last_from") ?? "";
  const lastTo = searchParams.get("last_to") ?? "";
  const ordering = searchParams.get("ordering") ?? "-last";
  const query = useCrmClients(
    {
      page: Number.isFinite(page) && page > 0 ? page : 1,
      name,
      nickname,
      phone,
      ordersMin,
      ordersMax,
      lastFrom,
      lastTo,
      ordering,
    },
    true,
  );
  const tabs: SectionTab[] = [{ key: "clients", href: "/clients", label: t("title") }];

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const key of ["name", "nickname", "phone", "orders_min", "orders_max", "last_from", "last_to"]) {
      const value = String(data.get(key) ?? "");
      if (value) params.set(key, value);
    }
    if (ordering) params.set("ordering", ordering);
    router.replace(queryHref(params));
  };

  const sortHref = (field: (typeof SORT_FIELDS)[number]) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("ordering", nextOrdering(ordering, field));
    params.delete("page");
    return queryHref(params);
  };

  return (
    <SectionShell active="clients" permission="view_clients" tabs={tabs}>
      <form onSubmit={onSubmit} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("name")}
          <input
            name="name"
            type="search"
            defaultValue={name}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("nickname")}
          <input
            name="nickname"
            type="search"
            defaultValue={nickname}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("phones")}
          <input
            name="phone"
            type="search"
            defaultValue={phone}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("ordersMin")}
          <input
            name="orders_min"
            type="number"
            min={0}
            defaultValue={ordersMin}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("ordersMax")}
          <input
            name="orders_max"
            type="number"
            min={0}
            defaultValue={ordersMax}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("lastFrom")}
          <input
            name="last_from"
            type="date"
            defaultValue={lastFrom}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("lastTo")}
          <input
            name="last_to"
            type="date"
            defaultValue={lastTo}
            className="h-10 rounded-xl border border-[var(--line)] bg-white px-3"
          />
        </label>
        <div className="flex items-end">
          <Button type="submit" size="sm">
            {t("apply")}
          </Button>
        </div>
      </form>
      {query.isPending ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      ) : null}
      {query.isError ? <p className="text-sm text-[var(--ink)]">{t("loadError")}</p> : null}
      {query.data && query.data.results.length === 0 ? (
        <p className="text-sm text-[var(--ink)]">{t("empty")}</p>
      ) : null}
      {query.data && query.data.results.length > 0 ? (
        <div className="grid gap-3">
          <div className="overflow-x-auto rounded-3xl border border-[var(--line)] bg-white">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wide text-[var(--muted)]">
                  <th className="px-4 py-3 font-medium">
                    <Link href={sortHref("name")}>{t("name")}</Link>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <Link href={sortHref("nickname")}>{t("nickname")}</Link>
                  </th>
                  <th className="px-4 py-3 font-medium">{t("phones")}</th>
                  <th className="px-4 py-3 text-right font-medium">
                    <Link href={sortHref("orders")}>{t("orders")}</Link>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <Link href={sortHref("last")}>{t("last")}</Link>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <Link href={sortHref("first")}>{t("first")}</Link>
                  </th>
                  <th className="px-4 py-3 text-right font-medium">{t("revenue")}</th>
                </tr>
              </thead>
              <tbody>
                {query.data.results.map((row) => (
                  <tr key={row.id} className="border-t border-[var(--line)] hover:bg-[var(--cream)]">
                    <td className="px-4 py-3">
                      <Link href={`/clients/${row.id}`} className="font-medium text-[var(--brand)]">
                        {row.name === "" ? t("emptyValue") : row.name}
                      </Link>
                    </td>
                    <td className="px-4 py-3">{row.nickname === "" ? t("emptyValue") : row.nickname}</td>
                    <td className="px-4 py-3 tabular-nums">
                      {row.phones.length === 0 ? t("emptyValue") : row.phones.join(", ")}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.orders_count}</td>
                    <td className="px-4 py-3">{dayLabel(row.last_date, locale, t("emptyValue"))}</td>
                    <td className="px-4 py-3">{dayLabel(row.first_date, locale, t("emptyValue"))}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{formatMoney(row.revenue, "GEL")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between gap-3 text-sm text-[var(--ink)]">
            <span>{t("page", { page: query.data.page, pages: query.data.pages })}</span>
            <div className="flex gap-2">
              {query.data.page > 1 ? (
                <Button asChild variant="outline" size="sm">
                  <Link href={pageHref(searchParams, query.data.page - 1)}>{t("previous")}</Link>
                </Button>
              ) : null}
              {query.data.page < query.data.pages ? (
                <Button asChild variant="outline" size="sm">
                  <Link href={pageHref(searchParams, query.data.page + 1)}>{t("next")}</Link>
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </SectionShell>
  );
}
