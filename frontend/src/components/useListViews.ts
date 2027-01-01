import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type {
   ListViewConfiguration,
   ListViewResource,
   SavedListView,
} from './list-views';

export function useListViews(resource: () => ListViewResource) {
   const auth = useAuthStore();
   const items = shallowRef<SavedListView[]>([]),
      canShare = shallowRef(false);
   const loading = shallowRef(false),
      busy = shallowRef(false),
      error = shallowRef('');
   const ready = shallowRef(false);
   const identity = computed(() =>
      [
         auth.user?.id,
         auth.tenantId,
         auth.currentMembership?.role_code,
         resource(),
      ].join(':')
   );
   let read: AbortController | undefined, write: AbortController | undefined;
   const path = () => `/platform/list-views/${resource()}`;
   async function load() {
      if (busy.value) return;
      read?.abort();
      if (!auth.user || !auth.tenantId) return;
      const pending = new AbortController(),
         key = identity.value;
      read = pending;
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<{
            items: SavedListView[];
            can_share: boolean;
         }>(path(), {
            signal: pending.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         });
         if (pending.signal.aborted || key !== identity.value) return;
         items.value = data.items;
         canShare.value = data.can_share;
         ready.value = true;
      } catch (failure) {
         if (!pending.signal.aborted && key === identity.value) {
            error.value =
               isAxiosError(failure) && failure.response?.status === 404
                  ? 'Сохранённые представления ещё не подключены на сервере.'
                  : extractApiError(failure);
            ready.value = false;
            canShare.value = false;
            if (
               isAxiosError(failure) &&
               [401, 403, 404].includes(failure.response?.status ?? 0)
            )
               items.value = [];
         }
      } finally {
         if (read === pending) loading.value = false;
      }
   }
   async function save(
      name: string,
      configuration: ListViewConfiguration,
      scope: 'personal' | 'shared',
      existing?: SavedListView
   ) {
      if (busy.value || !ready.value || !auth.tenantId) return null;
      if (scope === 'shared' && !canShare.value) {
         error.value = 'Нет права изменения общего представления.';
         return null;
      }
      read?.abort();
      loading.value = false;
      const pending = new AbortController(),
         key = identity.value;
      write = pending;
      busy.value = true;
      error.value = '';
      try {
         const payload = {
            name,
            configuration,
            ...(existing ? { expected_version: existing.version } : { scope }),
         };
         const { data } = await api.request<SavedListView>({
            url: path() + (existing ? `/${existing.id}` : ''),
            method: existing ? 'put' : 'post',
            data: payload,
            signal: pending.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         });
         if (pending.signal.aborted || key !== identity.value) return null;
         items.value = [
            ...items.value.filter((item) => item.id !== data.id),
            data,
         ];
         return data;
      } catch (failure) {
         if (!pending.signal.aborted && key === identity.value)
            error.value = extractApiError(failure);
         return null;
      } finally {
         if (write === pending) busy.value = false;
      }
   }
   async function remove(item: SavedListView) {
      if (busy.value || !ready.value || !auth.tenantId) return false;
      if (item.scope === 'shared' && !canShare.value) {
         error.value = 'Нет права изменения общего представления.';
         return false;
      }
      read?.abort();
      loading.value = false;
      const pending = new AbortController(),
         key = identity.value;
      write = pending;
      busy.value = true;
      error.value = '';
      try {
         await api.delete(`${path()}/${item.id}`, {
            params: { expected_version: item.version },
            signal: pending.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         });
         if (pending.signal.aborted || key !== identity.value) return false;
         items.value = items.value.filter((row) => row.id !== item.id);
         return true;
      } catch (failure) {
         if (!pending.signal.aborted && key === identity.value)
            error.value = extractApiError(failure);
         return false;
      } finally {
         if (write === pending) busy.value = false;
      }
   }
   watch(
      identity,
      () => {
         read?.abort();
         write?.abort();
         items.value = [];
         canShare.value = false;
         ready.value = false;
         busy.value = false;
         loading.value = false;
         error.value = '';
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => {
      read?.abort();
      write?.abort();
   });
   return {
      items,
      canShare,
      loading,
      busy,
      error,
      ready,
      identity,
      load,
      save,
      remove,
   };
}
