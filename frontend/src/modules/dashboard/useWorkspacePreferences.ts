import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { defineStore, storeToRefs } from 'pinia';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { ListViewResource } from '@/components/list-views';
import {
   type WorkspaceLayout,
   type WorkspacePreference,
   defaultWorkspace,
} from './workspace';

const PATH = '/platform/workspace-preferences';

const useWorkspacePreferenceStore = defineStore('workspace-preferences', () => {
   const auth = useAuthStore();
   const preference = shallowRef<WorkspacePreference>({
      version: 0,
      layout: defaultWorkspace(),
   });
   const loading = shallowRef(false);
   const saving = shallowRef(false);
   const ready = shallowRef(false);
   const error = shallowRef('');
   const conflict = shallowRef(false);
   const identity = computed(() =>
      auth.token && auth.currentMembership?.is_active
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':')
         : ''
   );
   let request: AbortController | undefined;

   async function load(): Promise<boolean> {
      if (!identity.value || saving.value) return false;
      request?.abort();
      const controller = new AbortController();
      request = controller;
      const scope = identity.value;
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<WorkspacePreference>(PATH, {
            signal: controller.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         });
         if (controller.signal.aborted || identity.value !== scope)
            return false;
         preference.value = data;
         ready.value = true;
         conflict.value = false;
         return true;
      } catch (failure) {
         if (!controller.signal.aborted && identity.value === scope)
            error.value = extractApiError(failure);
         return false;
      } finally {
         if (request === controller) loading.value = false;
      }
   }
   async function write(path: string, values: object): Promise<boolean> {
      if (
         !identity.value ||
         !ready.value ||
         loading.value ||
         saving.value ||
         conflict.value
      )
         return false;
      request?.abort();
      const controller = new AbortController();
      request = controller;
      const scope = identity.value;
      saving.value = true;
      error.value = '';
      try {
         const { data } = await api.put<WorkspacePreference>(
            path,
            {
               expected_version: preference.value.version,
               ...values,
            },
            {
               signal: controller.signal,
               headers: { 'X-Tenant-ID': auth.tenantId },
            }
         );
         if (controller.signal.aborted || identity.value !== scope)
            return false;
         preference.value = data;
         return true;
      } catch (failure) {
         if (controller.signal.aborted || identity.value !== scope)
            return false;
         conflict.value =
            isAxiosError(failure) && failure.response?.status === 409;
         error.value = conflict.value
            ? 'Рабочий стол изменён на другом устройстве или в другой вкладке. Текущий выбор остаётся на странице. Загрузите сохранённый вид, чтобы продолжить.'
            : extractApiError(failure);
         return false;
      } finally {
         if (request === controller) saving.value = false;
      }
   }
   const save = (layout: WorkspaceLayout) => write(PATH, { layout });
   const setListDefault = (resource: ListViewResource, viewId: string | null) =>
      write(`/platform/list-views/${resource}/default`, { view_id: viewId });
   watch(
      identity,
      () => {
         request?.abort();
         request = undefined;
         preference.value = { version: 0, layout: defaultWorkspace() };
         ready.value = false;
         saving.value = false;
         loading.value = false;
         conflict.value = false;
         error.value = '';
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => request?.abort());
   return {
      preference,
      identity,
      ready,
      loading,
      saving,
      error,
      conflict,
      load,
      save,
      setListDefault,
   };
});

export function useWorkspacePreferences() {
   const store = useWorkspacePreferenceStore();
   return {
      ...storeToRefs(store),
      load: store.load,
      save: store.save,
      setListDefault: store.setListDefault,
   };
}
