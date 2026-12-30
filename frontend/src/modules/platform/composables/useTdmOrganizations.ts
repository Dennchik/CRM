import { computed, onBeforeUnmount, shallowRef } from 'vue';

import { api, extractApiError } from '@/core/api';
import type { TdmOrganization } from '../types/tdmOverview';

export function useTdmOrganizations() {
   const items = shallowRef<TdmOrganization[]>([]);
   const selected = shallowRef<TdmOrganization | null>(null);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const more = shallowRef(false);
   let controller: AbortController | undefined;
   let timer: ReturnType<typeof setTimeout> | undefined;
   let search = '';
   const tenantId = computed(() => selected.value?.tenant_id ?? '');
   const options = computed(() => {
      const visible =
         selected.value &&
         !items.value.some((item) => item.tenant_id === tenantId.value)
            ? [selected.value, ...items.value]
            : items.value;
      return visible.map((item) => ({
         value: item.tenant_id,
         label: `${item.organization_name} (${item.organization_slug})`,
      }));
   });

   async function load() {
      clearTimeout(timer);
      controller?.abort();
      const request = new AbortController();
      controller = request;
      const target = tenantId.value;
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<{
            items: TdmOrganization[];
            total: number;
         }>('/platform/tdm/tenants', {
            signal: request.signal,
            params: { search: search || undefined, limit: 50, offset: 0 },
         });
         if (request.signal.aborted) return;
         items.value = data.items;
         more.value = data.total > data.items.length;
         if (target && tenantId.value === target) {
            const current = data.items.find(
               (item) => item.tenant_id === target
            );
            if (current) selected.value = current;
            else {
               const { data: exact } = await api.get<{
                  items: TdmOrganization[];
               }>('/platform/tdm/tenants', {
                  signal: request.signal,
                  params: { tenant_id: target, limit: 1, offset: 0 },
               });
               if (!request.signal.aborted && tenantId.value === target)
                  selected.value = exact.items[0] ?? null;
            }
         }
      } catch (failure) {
         if (!request.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (controller === request) loading.value = false;
      }
   }
   function filter(event: { value: string }) {
      search = event.value;
      controller?.abort();
      items.value = [];
      more.value = false;
      loading.value = true;
      clearTimeout(timer);
      timer = setTimeout(() => {
         void load();
      }, 200);
   }
   function choose(value: string | null | undefined) {
      selected.value =
         items.value.find((item) => item.tenant_id === value) ??
         (selected.value?.tenant_id === value ? selected.value : null);
   }
   onBeforeUnmount(() => {
      controller?.abort();
      clearTimeout(timer);
   });
   return {
      selected,
      tenantId,
      options,
      loading,
      error,
      more,
      load,
      filter,
      choose,
   };
}
