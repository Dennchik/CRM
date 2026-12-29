import { onUnmounted, ref, shallowRef, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import { isTdmUuid } from '../types/tdmGovernance';

export function useTdmRegistryList<T extends { id: string }>(
   tenantId: () => string,
   resource: 'legal-holds' | 'deletion-approvals',
) {
   const items = shallowRef<T[]>([]);
   const loading = ref(false);
   const error = ref('');
   const hasMore = ref(false);
   let offset = 0;
   let controller: AbortController | undefined;
   let disposed = false;

   async function fetchPage(append: boolean) {
      if (disposed) return;
      controller?.abort();
      const request = new AbortController();
      controller = request;
      error.value = '';
      const target = tenantId();
      if (!isTdmUuid(target)) {
         items.value = [];
         loading.value = false;
         hasMore.value = false;
         offset = 0;
         return;
      }
      loading.value = true;
      const pageOffset = append ? offset : 0;
      try {
         const { data } = await api.get<T[]>(
            `/platform/tdm/tenants/${target}/${resource}`,
            { signal: request.signal, params: { limit: 51, offset: pageOffset } },
         );
         if (!request.signal.aborted) {
            const page = data.slice(0, 50);
            items.value = append
               ? [...new Map([...items.value, ...page].map(item => [item.id, item])).values()]
               : page;
            offset = pageOffset + page.length;
            hasMore.value = data.length > 50;
         }
      } catch (failure) {
         if (!request.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (controller === request) loading.value = false;
      }
   }

   function load() {
      return fetchPage(false);
   }

   function loadMore() {
      if (loading.value || !hasMore.value) return;
      return fetchPage(true);
   }

   watch(tenantId, () => {
      items.value = [];
      void load();
   }, { immediate: true });
   onUnmounted(() => {
      disposed = true;
      controller?.abort();
   });

   return { items, loading, error, hasMore, load, loadMore };
}
