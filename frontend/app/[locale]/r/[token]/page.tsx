import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { OrderReviewForm } from "@/components/review/OrderReviewForm";
import { ApiError } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server-api";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("review");
  return {
    title: t("pageTitle"),
    robots: {
      index: false,
      follow: false,
      nocache: true,
      noarchive: true,
      nosnippet: true,
      noimageindex: true,
      googleBot: {
        index: false,
        follow: false,
        noimageindex: true,
        nosnippet: true,
        noarchive: true,
      },
    },
    referrer: "no-referrer",
  };
}

export default async function OrderReviewPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  if (!/^[A-Za-z0-9]{8}$/.test(token)) {
    notFound();
  }
  try {
    const review = await serverApi.getCrmOrderReview(token);
    return (
      <div className="mx-auto w-full max-w-lg px-4 py-10 md:py-16">
        <OrderReviewForm token={token} review={review} />
      </div>
    );
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) {
      notFound();
    }
    throw e;
  }
}
