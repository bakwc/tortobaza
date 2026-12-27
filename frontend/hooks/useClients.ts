"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type {
  CrmClientDetail,
  CrmClientReviewSmsResponse,
  CrmClientReviewsResponse,
  CrmClientWriteBody,
  CrmClientsResponse,
} from "@/lib/api/types";

export type CrmClientsQuery = {
  page: number;
  name: string;
  nickname: string;
  phone: string;
  ordersMin: string;
  ordersMax: string;
  lastFrom: string;
  lastTo: string;
  ordering: string;
};

export function useCrmClients(query: CrmClientsQuery, enabled: boolean) {
  return useQuery<CrmClientsResponse>({
    queryKey: ["crm-clients", query] as const,
    queryFn: () => api.getCrmClients(query),
    enabled,
  });
}

export function useCrmClient(id: number, enabled: boolean) {
  return useQuery<CrmClientDetail>({
    queryKey: ["crm-client", id] as const,
    queryFn: () => api.getCrmClient(id),
    enabled: enabled && Number.isFinite(id),
  });
}

export function useCrmClientReviews(page: number, enabled: boolean) {
  return useQuery<CrmClientReviewsResponse>({
    queryKey: ["crm-client-reviews", page] as const,
    queryFn: () => api.getCrmClientReviews(page),
    enabled,
  });
}

export function useCrmClientReviewSms(page: number, enabled: boolean) {
  return useQuery<CrmClientReviewSmsResponse>({
    queryKey: ["crm-client-review-sms", page] as const,
    queryFn: () => api.getCrmClientReviewSms(page),
    enabled,
  });
}

export function usePatchCrmClient(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CrmClientWriteBody) => api.patchCrmClient(id, body),
    onSuccess: (client) => {
      queryClient.setQueryData(["crm-client", id], client);
      void queryClient.invalidateQueries({ queryKey: ["crm-clients"] });
    },
  });
}
