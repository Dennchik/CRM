import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { Activity, ActivityList } from '@/modules/activities/types';

export type ActivityEntity = 'company' | 'contact' | 'deal' | 'lead';
const keys: Record<ActivityEntity, string> = {
   company: 'company_id',
   contact: 'contact_id',
   deal: 'deal_id',
   lead: 'lead_id',
};

export function useEntityActivities(
   entity: () => { type: ActivityEntity; id?: string; enabled: boolean }
) {
   const auth = useAuthStore();
   const rows = shallowRef<Activity[]>([]);
   const total = shallowRef(0);
   const page = shallowRef(1);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const forbidden = shallowRef(false);
   const sortField = shallowRef('happened_at');
   const sortDirection = shallowRef<'asc' | 'desc'>('desc');
   const limit = 10;
   let request: AbortController | undefined;
   let displayed = {
      page: 1,
      field: 'happened_at',
      direction: 'desc' as 'asc' | 'desc',
   };
   const identity = computed(() => {
      const target = entity();
      return auth.token &&
         auth.currentMembership?.is_active &&
         target.enabled &&
         target.id &&
         Object.hasOwn(keys, target.type)
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
              target.type,
              target.id,
           ].join(':')
         : '';
   });
   const storageKey = computed(
      () =>
         `entity-activities:${auth.tenantId}:${auth.user?.id ?? ''}:${entity().type}:${entity().id ?? ''}`
   );
   async function load() {
      if (!identity.value) return;
      request?.abort();
      const controller = new AbortController();
      request = controller;
      const scope = identity.value;
      const target = entity();
      const selected = {
         page: page.value,
         field: sortField.value,
         direction: sortDirection.value,
      };
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<ActivityList>('/activities', {
            signal: controller.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
            params: {
               [keys[target.type]]: target.id,
               limit,
               offset: (selected.page - 1) * limit,
               sort_by: selected.field,
               order: selected.direction,
            },
         });
         if (controller.signal.aborted || identity.value !== scope) return;
         forbidden.value = false;
         rows.value = data.items;
         total.value = data.total;
         displayed = selected;
      } catch (failure) {
         if (controller.signal.aborted || identity.value !== scope) return;
         error.value = extractApiError(failure);
         page.value = displayed.page;
         sortField.value = displayed.field;
         sortDirection.value = displayed.direction;
         if (
            isAxiosError(failure) &&
            [401, 403].includes(failure.response?.status ?? 0)
         ) {
            forbidden.value = true;
            rows.value = [];
            total.value = 0;
         }
      } finally {
         if (request === controller) {
            request = undefined;
            loading.value = false;
         }
      }
   }
   function sort(field: string) {
      if (!['happened_at', 'kind', 'author_name'].includes(field)) return;
      sortDirection.value =
         sortField.value === field && sortDirection.value === 'asc'
            ? 'desc'
            : 'asc';
      sortField.value = field;
      page.value = 1;
      void load();
   }
   watch(
      identity,
      () => {
         request?.abort();
         request = undefined;
         rows.value = [];
         total.value = 0;
         page.value = 1;
         loading.value = false;
         error.value = '';
         forbidden.value = false;
         sortField.value = 'happened_at';
         sortDirection.value = 'desc';
         displayed = { page: 1, field: 'happened_at', direction: 'desc' };
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => request?.abort());
   return {
      rows,
      total,
      page,
      limit,
      loading,
      error,
      forbidden,
      storageKey,
      sortField,
      sortDirection,
      load,
      sort,
      next: () => {
         if (!loading.value && page.value * limit < total.value) {
            page.value++;
            void load();
         }
      },
      previous: () => {
         if (!loading.value && page.value > 1) {
            page.value--;
            void load();
         }
      },
   };
}
