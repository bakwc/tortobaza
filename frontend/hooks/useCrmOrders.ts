"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  currentUserQueryKey,
  isUnauthenticatedError,
} from "@/hooks/useAuth";
import { api } from "@/lib/api";
import type {
  CrmOrderItemCostBody,
  CrmExpensesDay,
  CrmExpensesMonth,
  CrmSalaries,
  CrmSalaryDetail,
  SalaryPayoutWriteBody,
  CrmMapOrderRange,
  CrmMapOrdersResponse,
  CrmMonthlyOrdersResponse,
  CrmUnconfirmedOrdersResponse,
  CrmClientOrdersResponse,
  CrmOrder,
  CrmOrderEvent,
  CrmOrdersResponse,
  ResolveGoogleAddressResponse,
  UpdateCrmOrderBody,
  DeliveryCouriersResponse,
  DeliveryTasksResponse,
} from "@/lib/api/types";

export const crmOrdersQueryKey = (date?: string) =>
  date ? (["crm-orders", date] as const) : (["crm-orders"] as const);

export const crmMonthlyOrdersQueryKey = (month: string) =>
  ["crm-orders", "month", month] as const;

export const crmUnconfirmedOrdersQueryKey = ["crm-orders", "unconfirmed"] as const;

export const crmMapOrdersQueryKey = (
  range: CrmMapOrderRange | null,
  date: string | null,
) => ["crm-orders", "map", range, date] as const;

export const crmExpensesQueryKey = (date?: string) =>
  date ? (["crm-expenses", date] as const) : (["crm-expenses"] as const);

export const crmMonthlyExpensesQueryKey = (month: string) =>
  ["crm-expenses", "month", month] as const;

export const crmSalariesQueryKey = (month: string) => ["crm-salaries", month] as const;

export const crmOrderQueryKey = (id: number) => ["crm-order", id] as const;

export const crmOrderEventsQueryKey = (id: number) => ["crm-order-events", id] as const;

const CRM_BOARD_REFETCH_INTERVAL_MS = 15_000;

export function useCrmOrders(date?: string) {
  return useQuery<CrmOrdersResponse>({
    queryKey: crmOrdersQueryKey(date),
    queryFn: () => api.getCrmOrders(date),
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmOrdersByMonth(month: string) {
  return useQuery<CrmMonthlyOrdersResponse>({
    queryKey: crmMonthlyOrdersQueryKey(month),
    queryFn: () => api.getCrmOrdersByMonth(month),
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmUnconfirmedOrders() {
  return useQuery<CrmUnconfirmedOrdersResponse>({
    queryKey: crmUnconfirmedOrdersQueryKey,
    queryFn: () => api.getCrmUnconfirmedOrders(),
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmMapOrders(range: CrmMapOrderRange | null, date: string | null) {
  return useQuery<CrmMapOrdersResponse>({
    queryKey: crmMapOrdersQueryKey(range, date),
    queryFn: () => api.getCrmMapOrders(range, date),
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmExpenses(date: string | undefined, enabled: boolean) {
  return useQuery<CrmExpensesDay>({
    queryKey: crmExpensesQueryKey(date),
    queryFn: () => api.getCrmExpenses(date),
    enabled,
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmExpensesByMonth(month: string, enabled: boolean) {
  return useQuery<CrmExpensesMonth>({
    queryKey: crmMonthlyExpensesQueryKey(month),
    queryFn: () => api.getCrmExpensesByMonth(month),
    enabled,
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCrmSalaries(month: string) {
  return useQuery<CrmSalaries>({
    queryKey: crmSalariesQueryKey(month),
    queryFn: () => api.getCrmSalaries(month),
    enabled: /^\d{4}-(0[1-9]|1[0-2])$/.test(month),
    staleTime: 0,
    refetchInterval: CRM_BOARD_REFETCH_INTERVAL_MS,
    refetchOnWindowFocus: true,
  });
}

export function useCreateSalaryPayout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, body }: { userId: number; body: SalaryPayoutWriteBody }) =>
      api.createSalaryPayout(userId, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-salaries"] });
    },
  });
}

export function useCrmSalaryDetail(userId: number, start: string, end: string, enabled: boolean) {
  return useQuery<CrmSalaryDetail>({
    queryKey: ["crm-salary-detail", userId, start, end] as const,
    queryFn: () => api.getCrmSalaryDetail(userId, start, end),
    enabled,
  });
}

export function useCrmClientOrders(orderId: number, enabled: boolean) {
  return useQuery<CrmClientOrdersResponse>({
    queryKey: ["crm-client-orders", orderId] as const,
    queryFn: () => api.getCrmClientOrders(orderId),
    enabled,
  });
}

export function useCrmOrder(id: number) {
  return useQuery<CrmOrder>({
    queryKey: crmOrderQueryKey(id),
    queryFn: () => api.getCrmOrder(id),
    enabled: Number.isFinite(id),
  });
}

export function useCrmOrderEvents(orderId: number, enabled: boolean) {
  return useQuery<CrmOrderEvent[]>({
    queryKey: crmOrderEventsQueryKey(orderId),
    queryFn: () => api.getCrmOrderEvents(orderId),
    enabled,
  });
}

export function useDeliveryCouriers(date: string, enabled: boolean) {
  return useQuery<DeliveryCouriersResponse>({
    queryKey: ["delivery-couriers", date] as const,
    queryFn: () => api.getDeliveryCouriers(date),
    enabled,
  });
}

export function useDeliveryTasks(date: string, enabled: boolean) {
  return useQuery<DeliveryTasksResponse>({
    queryKey: ["delivery-tasks", date] as const,
    queryFn: () => api.getDeliveryTasks(date),
    enabled,
  });
}

export function useAssignDeliveryOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ orderId, courierId }: { orderId: number; courierId: number }) =>
      api.assignDeliveryOrder(orderId, courierId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
      qc.invalidateQueries({ queryKey: ["delivery-tasks"] });
    },
  });
}

export function usePatchDeliveryTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, courierId }: { id: number; courierId: number | null }) =>
      api.patchDeliveryTask(id, courierId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
      qc.invalidateQueries({ queryKey: ["delivery-tasks"] });
    },
  });
}

export function usePatchCrmOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: UpdateCrmOrderBody | FormData }) =>
      api.patchCrmOrder(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
    },
  });
}

export function useNotifyCrmOrderClient() {
  return useMutation({
    mutationFn: ({ id, lat, lng }: { id: number; lat: number; lng: number }) =>
      api.notifyCrmOrderClient(id, { lat, lng }),
  });
}

export function useCreateCrmPaymentLink() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.createCrmPaymentLink(id),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
      qc.invalidateQueries({ queryKey: crmOrderQueryKey(id) });
    },
  });
}

export function useCrmItemCost(body: CrmOrderItemCostBody | null) {
  return useQuery({
    queryKey: ["crm", "order-item-cost", body],
    queryFn: () => api.getCrmOrderItemCost(body as CrmOrderItemCostBody),
    enabled: body !== null,
  });
}

export function useCreateCrmOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FormData) => api.createCrmOrder(body),
    onError: (error) => {
      if (isUnauthenticatedError(error)) {
        qc.setQueryData(currentUserQueryKey, null);
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
    },
  });
}

export function useUpdateCrmOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: FormData }) =>
      api.updateCrmOrder(id, body),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
      qc.invalidateQueries({ queryKey: crmOrderQueryKey(variables.id) });
    },
  });
}

export function useDeleteCrmOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.deleteCrmOrder(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm-orders"] });
    },
  });
}

export function useResolveYandexAddress() {
  return useMutation({
    mutationFn: (address: string) => api.resolveYandexAddress(address),
  });
}

export function useResolveGoogleAddress() {
  return useMutation({
    mutationFn: (address: string) => api.resolveGoogleAddress(address),
  });
}

export function useCrmClientOrderMap(token: string, enabled: boolean) {
  return useQuery<ResolveGoogleAddressResponse>({
    queryKey: ["crm-client-order-map", token],
    queryFn: () => api.getCrmClientOrderMap(token),
    enabled,
  });
}
