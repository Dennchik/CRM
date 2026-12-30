import { computed, onBeforeUnmount, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { isStockUuid } from '@/modules/warehouse/stockPresentation';
import type { StockHistoryEntry } from '../types';

export function useStockHistory(
   documentId: () => string,
   version: () => number
) {
   const auth = useAuthStore();
   const items = shallowRef<StockHistoryEntry[]>([]);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const offset = shallowRef(0);
   const pageSize = shallowRef(10);
   const hasMore = shallowRef(false);
   let request: AbortController | undefined;
   async function load(target = offset.value) {
      request?.abort();
      const tenantId = auth.tenantId,
         id = documentId();
      if (!tenantId || !isStockUuid(id)) return;
      const pending = new AbortController();
      request = pending;
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<StockHistoryEntry[]>(
            `/warehouse/documents/${id}/history`,
            {
               headers: { 'X-Tenant-ID': tenantId },
               signal: pending.signal,
               params: { limit: pageSize.value + 1, offset: target },
            }
         );
         if (pending.signal.aborted) return;
         items.value = data.slice(0, pageSize.value);
         hasMore.value = data.length > pageSize.value;
         offset.value = target;
      } catch (failure) {
         if (!pending.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (request === pending) loading.value = false;
      }
   }
   watch(
      () => [auth.tenantId, documentId(), version()] as const,
      (value, previous) => {
         request?.abort();
         if (
            !previous ||
            value[0] !== previous[0] ||
            value[1] !== previous[1]
         ) {
            items.value = [];
            hasMore.value = false;
            loading.value = false;
            error.value = '';
         }
         offset.value = 0;
         void load(0);
      },
      { immediate: true, flush: 'sync' }
   );
   onBeforeUnmount(() => request?.abort());
   function previous() {
      if (!loading.value && offset.value)
         void load(Math.max(0, offset.value - pageSize.value));
   }
   function next() {
      if (!loading.value && hasMore.value)
         void load(offset.value + pageSize.value);
   }
   function setPageSize(value: number) {
      if (loading.value || ![5, 10, 20, 50, 100].includes(value)) return;
      pageSize.value = value;
      void load(0);
   }
   return {
      items,
      loading,
      error,
      pageSize,
      hasMore,
      page: computed(() => offset.value / pageSize.value + 1),
      load,
      previous,
      next,
      setPageSize,
   };
}
