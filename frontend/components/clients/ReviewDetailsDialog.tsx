"use client";

import { useLocale, useTranslations } from "next-intl";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Link } from "@/i18n/navigation";
import { formatCrmDateTime } from "@/lib/format";
import type { CrmClientReviewSmsReview } from "@/lib/api/types";

type ReviewAuthor = {
  client_name: string | null;
  contact: string;
  nickname: string;
};

type ReviewDetails = ReviewAuthor & {
  order_id: number;
  order_date: string;
  client_id: number | null;
  delivered_at: string | null;
  sms_sent_at: string | null;
  review: CrmClientReviewSmsReview | null;
};

function localeTag(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

export function dayLabel(iso: string, locale: string): string {
  const [year, month, day] = iso.split("-");
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
}

export function authorLabel(row: ReviewAuthor, empty: string): string {
  const parts = [row.client_name, row.contact, row.nickname].filter(
    (value) => value !== null && value !== "",
  );
  return parts.length === 0 ? empty : parts.join(" · ");
}

export function ReviewDetailsDialog({
  details,
  onClose,
}: {
  details: ReviewDetails | null;
  onClose: () => void;
}) {
  const t = useTranslations("clients");
  const locale = useLocale();

  return (
    <Dialog open={details !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="w-[min(560px,calc(100vw-1.5rem))]">
        <div className="max-h-[calc(100vh-3rem)] overflow-y-auto p-6">
          <DialogTitle className="pr-10 text-lg font-semibold text-[var(--ink)]">
            {t("reviewDialog")}
          </DialogTitle>
          {details !== null ? (
            <div className="mt-4 grid gap-3 text-sm text-[var(--ink)]">
              <p>
                <span className="text-[var(--ink)]/60">{t("orderDeliveredAt")}: </span>
                {details.delivered_at === null
                  ? t("emptyValue")
                  : formatCrmDateTime(details.delivered_at, locale)}
              </p>
              <p>
                <span className="text-[var(--ink)]/60">{t("reviewSmsSentAt")}: </span>
                {details.sms_sent_at === null
                  ? t("reviewSmsNotSent")
                  : formatCrmDateTime(details.sms_sent_at, locale)}
              </p>
              <p>
                <span className="text-[var(--ink)]/60">{t("reviewReceivedAt")}: </span>
                {details.review === null
                  ? t("reviewNotLeft")
                  : formatCrmDateTime(details.review.created_at, locale)}
              </p>
              {details.review !== null ? (
                <>
                  <p>
                    <span className="text-[var(--ink)]/60">{t("rating")}: </span>
                    {details.review.rating}
                  </p>
                  <p>
                    <span className="text-[var(--ink)]/60">{t("reviewText")}: </span>
                    {details.review.text === "" ? t("emptyValue") : details.review.text}
                  </p>
                </>
              ) : null}
              <p>
                <span className="text-[var(--ink)]/60">{t("order")}: </span>
                <Link
                  href={`/crm?date=${details.order_date}&order=${details.order_id}`}
                  className="font-medium text-[var(--brand)]"
                >
                  {dayLabel(details.order_date, locale)} · #{details.order_id}
                </Link>
              </p>
              <p>
                <span className="text-[var(--ink)]/60">{t("author")}: </span>
                {details.client_id !== null ? (
                  <Link href={`/clients/${details.client_id}`} className="font-medium text-[var(--brand)]">
                    {authorLabel(details, t("emptyValue"))}
                  </Link>
                ) : (
                  authorLabel(details, t("emptyValue"))
                )}
              </p>
            </div>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}
