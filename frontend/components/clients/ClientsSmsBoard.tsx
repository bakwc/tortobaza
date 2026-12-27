"use client";

import { Suspense, useState, type MouseEvent } from "react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { ClientsShell } from "@/components/clients/ClientsShell";
import { authorLabel, dayLabel, ReviewDetailsDialog } from "@/components/clients/ReviewDetailsDialog";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useCrmClientReviewSms } from "@/hooks/useClients";
import { Link } from "@/i18n/navigation";
import { formatCrmDateTime } from "@/lib/format";
import type { CrmClientReviewSms } from "@/lib/api/types";

function pageHref(page: number): string {
  return page > 1 ? `/clients/sms?page=${page}` : "/clients/sms";
}

export function ClientsSmsBoard() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto flex min-h-[40vh] w-full max-w-5xl items-center justify-center px-4 py-8">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      }
    >
      <ClientsSmsBoardContent />
    </Suspense>
  );
}

function ClientsSmsBoardContent() {
  const t = useTranslations("clients");
  const locale = useLocale();
  const searchParams = useSearchParams();
  const page = Number(searchParams.get("page") ?? "1");
  const query = useCrmClientReviewSms(Number.isFinite(page) && page > 0 ? page : 1, true);
  const [selected, setSelected] = useState<CrmClientReviewSms | null>(null);

  const stopRowClick = (event: MouseEvent<HTMLAnchorElement>) => {
    event.stopPropagation();
  };

  return (
    <ClientsShell section="sms">
      {query.isPending ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6 text-[var(--brand)]" />
        </div>
      ) : null}
      {query.isError ? <p className="text-sm text-[var(--ink)]">{t("smsLoadError")}</p> : null}
      {query.data && query.data.results.length === 0 ? (
        <p className="text-sm text-[var(--ink)]">{t("emptySms")}</p>
      ) : null}
      {query.data && query.data.results.length > 0 ? (
        <div className="grid gap-3">
          <div className="overflow-x-auto rounded-3xl border border-[var(--line)] bg-white">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wide text-[var(--muted)]">
                  <th className="px-4 py-3 font-medium">{t("sentAt")}</th>
                  <th className="px-4 py-3 font-medium">{t("destination")}</th>
                  <th className="px-4 py-3 font-medium">{t("order")}</th>
                  <th className="px-4 py-3 font-medium">{t("title")}</th>
                  <th className="px-4 py-3 font-medium">{t("smsText")}</th>
                  <th className="px-4 py-3 font-medium">{t("reviewStatus")}</th>
                </tr>
              </thead>
              <tbody>
                {query.data.results.map((row) => (
                  <tr
                    key={row.id}
                    className={
                      row.review !== null
                        ? "cursor-pointer border-t border-[var(--line)] bg-emerald-100 hover:bg-emerald-200"
                        : "cursor-pointer border-t border-[var(--line)] hover:bg-[var(--cream)]"
                    }
                    onClick={() => setSelected(row)}
                  >
                    <td className="px-4 py-3 whitespace-nowrap">{formatCrmDateTime(row.created_at, locale)}</td>
                    <td className="px-4 py-3 tabular-nums">{row.destination}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <Link
                        href={`/crm?date=${row.order_date}&order=${row.order_id}`}
                        className="font-medium text-[var(--brand)]"
                        onClick={stopRowClick}
                      >
                        {dayLabel(row.order_date, locale)} · #{row.order_id}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      {row.client_id !== null ? (
                        <Link
                          href={`/clients/${row.client_id}`}
                          className="font-medium text-[var(--brand)]"
                          onClick={stopRowClick}
                        >
                          {authorLabel(row, t("emptyValue"))}
                        </Link>
                      ) : (
                        authorLabel(row, t("emptyValue"))
                      )}
                    </td>
                    <td className="px-4 py-3">{row.content}</td>
                    <td className="px-4 py-3">{row.review_left ? t("reviewLeft") : t("reviewNotLeft")}</td>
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
      <ReviewDetailsDialog
        details={selected === null ? null : { ...selected, sms_sent_at: selected.created_at }}
        onClose={() => setSelected(null)}
      />
    </ClientsShell>
  );
}
