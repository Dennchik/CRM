import { computed, onBeforeUnmount, shallowRef, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import type { WarehouseList } from '@/modules/warehouse/types';
import { useAuthStore } from '@/stores/auth';

interface StockQuery {
   resource: 'balances' | 'movements' | 'documents';
   params: Record<string, string | undefined>;
   enabled?: boolean;
}

const PAGE_SIZE = 50;

// Владеет только чтением и страницами: смена организации сразу убирает прежние данные.
export function useStockQuery<T>(query: () => StockQuery) {
   const auth = useAuthStore();
   const items = shallowRef<T[]>([]);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const total = shallowRef<number | null>(null);
   const offset = shallowRef(0);
   const hasMore = shallowRef(false);
   const page = computed(() => offset.value / PAGE_SIZE + 1);
   let controller: AbortController | undefined;

   function clear() {
      controller?.abort();
      items.value = [];
      total.value = null;
      hasMore.value = false;
      error.value = '';
      loading.value = false;
   }

   async function load(targetOffset = offset.value) {
      clear();
      const tenantId = auth.tenantId;
      const target = query();
      if (!tenantId || target.enabled === false) return;
      const request = new AbortController();
      controller = request;
      loading.value = true;
      try {
         const { data } = await api.get<WarehouseList<T> | T[]>(
            `/warehouse/${target.resource}`,
            {
               headers: { 'X-Tenant-ID': tenantId },
               signal: request.signal,
               params: {
                  ...target.params,
                  limit: target.resource === 'movements' ? PAGE_SIZE + 1 : PAGE_SIZE,
                  offset: targetOffset,
               },
            },
         );
         if (request.signal.aborted) return;
         items.value = Array.isArray(data) ? data.slice(0, PAGE_SIZE) : data.items;
         total.value = Array.isArray(data) ? null : data.total;
         hasMore.value = Array.isArray(data)
            ? data.length > PAGE_SIZE
            : targetOffset + data.items.length < data.total;
         offset.value = targetOffset;
      } catch (failure) {
         if (!request.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (controller === request) loading.value = false;
      }
   }

   function next() {
      if (!loading.value && hasMore.value) void load(offset.value + PAGE_SIZE);
   }

   function previous() {
      if (!loading.value && offset.value > 0) void load(offset.value - PAGE_SIZE);
   }

   watch(
      () => [auth.tenantId, query()] as const,
      () => {
         offset.value = 0;
         void load(0);
      },
      { immediate: true, flush: 'sync' },
   );
   onBeforeUnmount(clear);

   return { items, loading, error, total, page, hasMore, load, next, previous };
}
