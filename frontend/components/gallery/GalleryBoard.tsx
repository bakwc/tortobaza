"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { SectionShell, type SectionTab } from "@/components/menu/SectionShell";
import { useCrmGallery } from "@/hooks/useCrmGallery";
import { Link } from "@/i18n/navigation";
import type { CrmGalleryItem } from "@/lib/api/types";

function dateLocale(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

function formatDate(iso: string, locale: string): string {
  return new Date(`${iso}T12:00:00+04:00`).toLocaleDateString(dateLocale(locale), {
    timeZone: "Asia/Tbilisi",
    day: "numeric",
    month: "short",
  });
}

function caption(item: CrmGalleryItem, locale: string): string {
  return `#${item.order_id} · ${formatDate(item.order_date, locale)}`;
}

export function GalleryBoard() {
  const t = useTranslations("gallery");
  const tabs: SectionTab[] = [{ key: "gallery", href: "/gallery", label: t("title") }];
  return (
    <SectionShell active="gallery" permission="view_gallery" tabs={tabs}>
      <GalleryGrid />
    </SectionShell>
  );
}

function GalleryGrid() {
  const t = useTranslations("gallery");
  const locale = useLocale();
  const query = useCrmGallery();
  const sentinel = useRef<HTMLDivElement | null>(null);
  const [index, setIndex] = useState<number | null>(null);
  const items = query.data?.pages.flatMap((page) => page.results) ?? [];
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query;

  useEffect(() => {
    const node = sentinel.current;
    if (node === null) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && hasNextPage && !isFetchingNextPage) {
          void fetchNextPage();
        }
      },
      { rootMargin: "1200px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [fetchNextPage, hasNextPage, isFetchingNextPage]);

  return (
    <div className="grid gap-4">
      {query.isPending ? (
        <div className="grid grid-cols-3 gap-2 lg:grid-cols-5 lg:gap-3">
          {Array.from({ length: 4 }, (_, card) => (
            <div key={card} className="aspect-[4/5] animate-pulse rounded-3xl bg-[var(--line)]" />
          ))}
        </div>
      ) : null}
      {query.isError ? <p className="text-sm text-[var(--ink)]">{t("loadError")}</p> : null}
      {query.data && items.length === 0 ? <p className="text-sm text-[var(--ink)]">{t("empty")}</p> : null}
      {items.length > 0 ? (
        <div className="grid grid-cols-3 gap-2 lg:grid-cols-5 lg:gap-3">
          {items.map((item, itemIndex) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setIndex(itemIndex)}
              className="group relative aspect-[4/5] overflow-hidden rounded-3xl bg-[var(--cream)] text-left"
            >
              <img
                src={item.image.src}
                srcSet={item.image.srcset}
                sizes="(min-width: 1024px) 200px, 130px"
                alt={caption(item, locale)}
                loading="lazy"
                className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
              />
              <span className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 to-transparent px-2 pb-2 pt-8 text-xs font-medium text-white">
                {caption(item, locale)}
              </span>
            </button>
          ))}
          {isFetchingNextPage
            ? Array.from({ length: 2 }, (_, card) => (
                <div key={card} className="aspect-[4/5] animate-pulse rounded-3xl bg-[var(--line)]" />
              ))
            : null}
        </div>
      ) : null}
      <div ref={sentinel} className="h-px" />
      {index !== null && items[index] !== undefined ? (
        <Lightbox
          items={items}
          index={index}
          hasNextPage={hasNextPage}
          isFetchingNextPage={isFetchingNextPage}
          fetchNextPage={fetchNextPage}
          onIndex={setIndex}
          onClose={() => setIndex(null)}
        />
      ) : null}
    </div>
  );
}

function Lightbox({
  items,
  index,
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
  onIndex,
  onClose,
}: {
  items: CrmGalleryItem[];
  index: number;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => void;
  onIndex: (index: number) => void;
  onClose: () => void;
}) {
  const t = useTranslations("gallery");
  const locale = useLocale();
  const item = items[index];
  const touchStart = useRef<number | null>(null);

  const go = useCallback(
    (next: number) => {
      if (next < 0 || next >= items.length) return;
      onIndex(next);
    },
    [items.length, onIndex],
  );

  useEffect(() => {
    if (index === items.length - 1 && hasNextPage && !isFetchingNextPage) {
      fetchNextPage();
    }
  }, [index, items.length, hasNextPage, isFetchingNextPage, fetchNextPage]);

  useEffect(() => {
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowLeft") go(index - 1);
      if (event.key === "ArrowRight") go(index + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [go, index, onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-black/90"
      onTouchStart={(event) => {
        touchStart.current = event.changedTouches[0].clientX;
      }}
      onTouchEnd={(event) => {
        if (touchStart.current === null) return;
        const delta = event.changedTouches[0].clientX - touchStart.current;
        touchStart.current = null;
        if (delta > 40) go(index - 1);
        else if (delta < -40) go(index + 1);
      }}
    >
      <div className="flex items-center justify-between gap-3 px-4 py-3 text-white">
        <p className="text-sm font-medium">{caption(item, locale)}</p>
        <div className="flex items-center gap-3">
          <Link
            href={`/crm?date=${item.order_date}&order=${item.order_id}`}
            className="text-sm underline underline-offset-4"
          >
            {t("openOrder")}
          </Link>
          <button type="button" onClick={onClose} aria-label={t("close")} className="rounded-full p-2">
            <X className="h-5 w-5" />
          </button>
        </div>
      </div>
      <div className="relative min-h-0 flex-1">
        <img
          src={item.image.src}
          srcSet={item.image.srcset}
          sizes="(min-width: 1024px) 800px, 100vw"
          alt={caption(item, locale)}
          className="h-full w-full object-contain"
        />
        <button
          type="button"
          aria-label={t("previous")}
          disabled={index === 0}
          onClick={() => go(index - 1)}
          className="absolute left-3 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-3 text-white disabled:opacity-30"
        >
          <ChevronLeft className="h-6 w-6" />
        </button>
        <button
          type="button"
          aria-label={t("next")}
          disabled={index === items.length - 1}
          onClick={() => go(index + 1)}
          className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-3 text-white disabled:opacity-30"
        >
          <ChevronRight className="h-6 w-6" />
        </button>
      </div>
    </div>
  );
}
