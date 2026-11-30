"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export function useCrmGallery() {
  return useInfiniteQuery({
    queryKey: ["crm-gallery"] as const,
    queryFn: ({ pageParam }) => api.getCrmGallery(pageParam),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
  });
}
