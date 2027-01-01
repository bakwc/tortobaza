import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Link } from "@/i18n/navigation";
import { CategoryPills } from "@/components/catalog/CategoryPills";
import { CategorySection } from "@/components/catalog/CategorySection";
import { ProductCard } from "@/components/catalog/ProductCard";
import { CartSidebar } from "@/components/catalog/CartSidebar";
import { MobileCartBar } from "@/components/catalog/MobileCartBar";
import { Breadcrumbs } from "@/components/seo/Breadcrumbs";
import { JsonLd } from "@/components/seo/JsonLd";
import { ApiError } from "@/lib/api/client";
import { getAllProducts } from "@/lib/api/catalog";
import { publicApi } from "@/lib/api/public-api";
import type { Locale } from "@/i18n/routing";
import { routing } from "@/i18n/routing";
import {
  breadcrumbJsonLd,
  itemListJsonLd,
  languageAlternates,
  localePath,
} from "@/lib/seo";
import { getPublicSiteOrigin } from "@/lib/site-origin";

export const revalidate = 300;

async function loadCategory(pageSlug: string, locale: string) {
  try {
    return await publicApi.getCategory(pageSlug, locale);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return null;
    }
    throw error;
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string; pageSlug: string }>;
}): Promise<Metadata> {
  const { locale, pageSlug } = await params;
  setRequestLocale(locale);
  const t = await getTranslations({ locale, namespace: "metadata" });
  const category = await loadCategory(pageSlug, locale);
  if (!category) {
    return { title: t("orderTitle") };
  }

  const origin = await getPublicSiteOrigin();
  const pageTitle = category.seo_title || category.page_heading || category.name;
  const title = t("pageTitleTemplate", { title: pageTitle });
  const description =
    category.seo_description ||
    category.page_description ||
    t("categoryFallbackDescription", { name: category.name });
  const path = `/categories/${category.page_slug}`;
  const pathsByLocale: Partial<Record<Locale, string>> = {};
  for (const loc of routing.locales) {
    const slug = category.page_slugs[loc];
    if (slug) {
      pathsByLocale[loc] = `/categories/${slug}`;
    }
  }

  return {
    title: { absolute: title },
    description,
    alternates: {
      canonical: localePath(locale as Locale, path),
      ...languageAlternates(origin, pathsByLocale),
    },
    openGraph: {
      title,
      description,
      url: localePath(locale as Locale, path),
      images: category.image
        ? [{ url: category.image.src, alt: title }]
        : undefined,
    },
  };
}

export default async function CategoryPage({
  params,
}: {
  params: Promise<{ locale: string; pageSlug: string }>;
}) {
  const { locale, pageSlug } = await params;
  setRequestLocale(locale);

  const category = await loadCategory(pageSlug, locale);
  if (!category) {
    notFound();
  }
  if (category.page_slug !== pageSlug) {
    permanentRedirect(
      localePath(
        locale as Locale,
        `/categories/${category.page_slug}`,
      ),
    );
  }

  const [categories, landings, productGroups, origin, tBreadcrumbs, tCatalog] = await Promise.all([
    publicApi.getCategories(),
    publicApi.getCategoryLandings(),
    Promise.all(
      category.sources.map((source) => getAllProducts({ category: source.slug })),
    ),
    getPublicSiteOrigin(),
    getTranslations("breadcrumbs"),
    getTranslations("catalog"),
  ]);

  const heading = category.page_heading || category.name;
  const description = category.page_description;
  const localeTyped = locale as Locale;
  const categoryPath = localePath(localeTyped, `/categories/${category.page_slug}`);
  const catalogPath = localePath(localeTyped, "/");
  const homePath = localePath(localeTyped, "/");
  const products = productGroups.flat();
  const singleSource = category.sources.length === 1 ? category.sources[0] : null;
  const groupedLanding =
    singleSource === null
      ? undefined
      : landings.find(
          (landing) =>
            landing.source_slugs.length > 1 &&
            landing.source_slugs.includes(singleSource.slug),
        );

  const pillCategories = categories.filter((item) => item.page_slug);

  return (
    <div className="mx-auto max-w-[1400px] px-3 md:px-6">
        <JsonLd
          data={[
            breadcrumbJsonLd(origin, [
              { name: tBreadcrumbs("home"), path: homePath },
              { name: tBreadcrumbs("catalog"), path: catalogPath },
              { name: heading, path: categoryPath },
            ]),
            itemListJsonLd(
              origin,
              heading,
              products.map((product) => ({
                name: product.name,
                path: localePath(localeTyped, `/order/${product.slug}`),
              })),
            ),
          ]}
        />

        <div className="pt-8">
          <Breadcrumbs
            items={[
              { name: tBreadcrumbs("home"), href: "/" },
              { name: tBreadcrumbs("catalog"), href: "/" },
              { name: heading },
            ]}
          />
        </div>

        <CategoryPills
          categories={pillCategories}
          activePageSlug={singleSource?.page_slug}
        />

        <div className="grid gap-8 pb-32 lg:grid-cols-[1fr_360px] lg:gap-10 lg:pb-20">
          <section className="py-6">
            {singleSource ? (
              <>
                <div className="flex flex-wrap items-center gap-3">
                  <h1 className="text-[32px] font-bold leading-[1.05] text-[#666]">
                    {heading}
                  </h1>
                  <span className="inline-flex shrink-0 items-center rounded-full bg-product-price-btn px-4 py-1.5 text-[16px] font-bold text-white">
                    {tCatalog(`deliveryTier.${singleSource.delivery_schedule_tier}`)}
                  </span>
                </div>
                {singleSource.delivery_schedule_tier === "same_day" ? (
                  <p className="mt-2 text-sm text-[var(--muted-2)]">
                    {tCatalog("deliveryTierSameDayCutoff")}
                  </p>
                ) : null}
                {singleSource.delivery_schedule_tier === "express" ? (
                  <p className="mt-2 text-sm text-[var(--muted-2)]">
                    {tCatalog("deliveryTierExpressHours")}
                  </p>
                ) : null}
              </>
            ) : (
              <h1 className="text-[32px] font-bold leading-[1.05] text-[#666]">
                {heading}
              </h1>
            )}
            {description ? (
              <p className="mt-4 max-w-3xl text-base leading-relaxed text-[var(--ink)]/75">
                {description}
              </p>
            ) : null}
            {groupedLanding?.page_slug ? (
              <p className="mt-2 max-w-3xl text-sm leading-relaxed text-[var(--ink)]/70">
                <Link
                  href={`/categories/${groupedLanding.page_slug}`}
                  className="underline underline-offset-2 hover:text-[var(--ink)]"
                >
                  {groupedLanding.page_heading}
                </Link>
              </p>
            ) : null}
            {singleSource ? (
              <div className="mt-8 grid grid-cols-2 gap-2 md:gap-6 xl:grid-cols-3">
                {products.map((product) => (
                  <ProductCard key={product.id} product={product} />
                ))}
              </div>
            ) : (
              category.sources.map((source, index) => (
                <CategorySection
                  key={source.id}
                  category={source}
                  products={productGroups[index]}
                />
              ))
            )}
          </section>
          <div className="hidden lg:block">
            <CartSidebar />
          </div>
        </div>

        <div className="fixed inset-x-0 bottom-0 z-30 px-4 pb-4 lg:hidden">
          <MobileCartBar />
        </div>
    </div>
  );
}
