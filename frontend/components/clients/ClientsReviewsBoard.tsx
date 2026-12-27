"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { ClientsShell } from "@/components/clients/ClientsShell";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useCrmClientReviews } from "@/hooks/useClients";
import { Link } from "@/i18n/navigation";
import { formatCrmDateTime } from "@/lib/format";
import type { CrmClientReview } from "@/lib/api/types";

function localeTag(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

function dayLabel(iso: string, locale: string): string {
  const [year, month, day] = iso.split("-");
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
}

function authorLabel(row: CrmClientReview, empty: string): string {
  const parts = [row.client_name, row.contact, row.nickname].filter(
    (value) => value !== null && value !== "",
  );
  return parts.length === 0 ? empty : parts.join(" · ");
}

function pageHref(page: number): string {
  return page > 1 ? `/clients/reviews?page=${page}` : "/clients/reviews";
}

export function ClientsReviewsBoard() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto flex min-h-[40vh] w-full max-w-5xl items-center justify-center px-4 py-8">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      }
    >
      <ClientsReviewsBoardContent />
    </Suspense>
  );
}

function ClientsReviewsBoardContent() {
  const t = useTranslations("clients");
  const locale = useLocale();
  const searchParams = useSearchParams();
  const page = Number(searchParams.get("page") ?? "1");
  const query = useCrmClientReviews(Number.isFinite(page) && page > 0 ? page : 1, true);

  return (
    <ClientsShell section="reviews">
      {query.isPending ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      ) : null}
      {query.isError ? <p className="text-sm text-[var(--ink)]">{t("reviewsLoadError")}</p> : null}
      {query.data && query.data.results.length === 0 ? (
        <p className="text-sm text-[var(--ink)]">{t("emptyReviews")}</p>
      ) : null}
      {query.data && query.data.results.length > 0 ? (
        <div className="grid gap-3">
          <div className="overflow-x-auto rounded-3xl border border-[var(--line)] bg-white">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wide text-[var(--muted)]">
                  <th className="px-4 py-3 font-medium">{t("date")}</th>
                  <th className="px-4 py-3 font-medium">{t("rating")}</th>
                  <th className="px-4 py-3 font-medium">{t("reviewText")}</th>
                  <th className="px-4 py-3 font-medium">{t("order")}</th>
                  <th className="px-4 py-3 font-medium">{t("author")}</th>
                </tr>
              </thead>
              <tbody>
                {query.data.results.map((row) => (
                  <tr key={row.id} className="border-t border-[var(--line)] hover:bg-[var(--cream)]">
                    <td className="px-4 py-3 whitespace-nowrap">{formatCrmDateTime(row.created_at, locale)}</td>
                    <td className="px-4 py-3 tabular-nums">{row.rating}</td>
                    <td className="px-4 py-3">{row.text === "" ? t("emptyValue") : row.text}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <Link
                        href={`/crm?date=${row.order_date}&order=${row.order_id}`}
                        className="font-medium text-[var(--brand)]"
                      >
                        {dayLabel(row.order_date, locale)} · #{row.order_id}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      {row.client_id !== null ? (
                        <Link href={`/clients/${row.client_id}`} className="font-medium text-[var(--brand)]">
                          {authorLabel(row, t("emptyValue"))}
                        </Link>
                      ) : (
                        authorLabel(row, t("emptyValue"))
                      )}
                    </td>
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
                  <Link href={pageHref(query.data.page - 1)}>{t("previous")}</Link>
                </Button>
              ) : null}
              {query.data.page < query.data.pages ? (
                <Button asChild variant="outline" size="sm">
                  <Link href={pageHref(query.data.page + 1)}>{t("next")}</Link>
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </ClientsShell>
  );
}
