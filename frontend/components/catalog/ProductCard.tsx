"use client";

import { useTranslations } from "next-intl";
import { formatAed } from "@/lib/format";
import type { ProductListItem } from "@/lib/api/types";
import { Link } from "@/i18n/navigation";

export function ProductCard({ product }: { product: ProductListItem }) {
  const t = useTranslations("catalog");

  return (
    <Link
      href={`/order/${product.slug}`}
      scroll={false}
      className="group flex flex-col bg-white md:p-5"
    >
      <div className="aspect-square w-full overflow-hidden bg-[var(--cream)]">
        {product.primary_image ? (
          <img
            src={product.primary_image.src}
            srcSet={product.primary_image.srcset}
            sizes="(max-width: 767px) 50vw, 33vw"
            alt={product.name}
            className="h-full w-full object-cover"
            loading="lazy"
            decoding="async"
          />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-[var(--muted-2)]">
            {t("noImage")}
          </div>
        )}
      </div>
      <div className="flex flex-1 flex-col px-2 pt-5 pb-2 md:px-0 md:pb-0">
        <h3 className="text-[22px] font-normal leading-snug text-[#666]">{product.name}</h3>
        <div className="mt-6">
          <span className="inline-flex h-[36px] w-full items-center justify-center rounded-full bg-product-price-btn px-6 text-[14px] font-normal text-white">
            {formatAed(product.base_price)}
          </span>
        </div>
      </div>
    </Link>
  );
}
