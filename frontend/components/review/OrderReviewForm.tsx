"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GOOGLE_REVIEW_LINK } from "@/content/contacts/embed";
import { api } from "@/lib/api";
import type { CrmOrderReview } from "@/lib/api/types";

const RATINGS = [1, 2, 3, 4, 5];

export function OrderReviewForm({
  token,
  review,
}: {
  token: string;
  review: CrmOrderReview;
}) {
  const t = useTranslations("review");
  const [rating, setRating] = useState<number | null>(review.rating);
  const [text, setText] = useState(review.text);
  const [saved, setSaved] = useState(review.rating !== null);
  const [pending, setPending] = useState(false);

  const submit = async () => {
    if (rating === null) return;
    setPending(true);
    const next = await api.saveCrmOrderReview(token, { rating, text });
    setRating(next.rating);
    setText(next.text);
    setSaved(true);
    setPending(false);
  };

  return (
    <div className="rounded-3xl border border-[var(--line)] bg-white p-6 shadow-sm md:p-8">
      <h1 className="text-2xl font-semibold text-[var(--ink)]">{t("title")}</h1>
      <p className="mt-2 text-sm text-[var(--ink)]/70">{t("subtitle")}</p>
      <div className="mt-6 flex gap-2" role="group" aria-label={t("ratingLabel")}>
        {RATINGS.map((value) => {
          const active = rating !== null && value <= rating;
          return (
            <button
              key={value}
              type="button"
              className="rounded-full p-1 text-[var(--ink)] hover:bg-[var(--cream)]"
              aria-label={t("star", { rating: value })}
              aria-pressed={rating === value}
              onClick={() => setRating(value)}
            >
              <Star
                className="h-8 w-8"
                fill={active ? "currentColor" : "none"}
                strokeWidth={1.5}
              />
            </button>
          );
        })}
      </div>
      <label className="mt-6 block text-sm font-medium text-[var(--ink)]" htmlFor="review-text">
        {t("textLabel")}
      </label>
      <textarea
        id="review-text"
        value={text}
        maxLength={500}
        rows={4}
        placeholder={t("textPlaceholder")}
        className="mt-2 w-full resize-none rounded-2xl border border-[var(--line)] bg-[var(--cream)] px-4 py-3 text-sm text-[var(--ink)] outline-none focus:border-[var(--ink)]"
        onChange={(event) => setText(event.target.value)}
      />
      <Button
        type="button"
        className="mt-4"
        disabled={rating === null || pending}
        onClick={() => {
          void submit();
        }}
      >
        {saved ? t("save") : t("submit")}
      </Button>
      {saved ? (
        <div className="mt-8 border-t border-[var(--line)] pt-6">
          <p className="text-base font-medium text-[var(--ink)]">{t("thanks")}</p>
          <p className="mt-2 text-sm text-[var(--ink)]/70">{t("googleAsk")}</p>
          <Button asChild variant="outline" className="mt-4">
            <a href={GOOGLE_REVIEW_LINK} target="_blank" rel="noreferrer">
              {t("googleButton")}
            </a>
          </Button>
        </div>
      ) : null}
    </div>
  );
}
