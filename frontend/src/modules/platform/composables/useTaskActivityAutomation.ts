import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { isAxiosError } from 'axios';
import {
   TASK_AUTOMATION,
   type AutomationProfile,
} from '@/modules/platform/automationDesigner';

export const automationPath =
   '/organizations/current/automations/task-completion-activity';
export interface AutomationSetting {
   designer?: import('@/modules/platform/automationDesigner').DesignerState;
   code: string;
   title: string;
   description: string;
   enabled: boolean;
   version: string | null;
   enabled_at: string | null;
   available: boolean;
}
export interface AutomationDelivery {
   id: string;
   event_id: string;
   occurred_at: string;
   status: string;
   attempts: number;
   replay_count: number;
   last_error: string | null;
}
export interface AutomationStats {
   pending: number;
   processing: number;
   delivered: number;
   dead: number;
   deferred: number;
   retry_attempts: number;
   oldest_pending_seconds: number;
}
interface QueryState {
   page: number;
   size: number;
   status: string;
   field: string;
   direction: 'asc' | 'desc';
}
const defaults = (): QueryState => ({
   page: 1,
   size: 10,
   status: '',
   field: 'occurred_at',
   direction: 'desc',
});

export function useTaskActivityAutomation(
   profile: AutomationProfile = TASK_AUTOMATION
) {
   const endpoint = profile.path;
   const auth = useAuthStore();
   const setting = shallowRef<AutomationSetting | null>(null);
   const settingScope = shallowRef('');
   const stats = shallowRef<AutomationStats | null>(null);
   const rows = shallowRef<AutomationDelivery[]>([]);
   const total = shallowRef(0);
   const loading = shallowRef(false);
   const busy = shallowRef(false);
   const error = shallowRef('');
   const accessDenied = shallowRef(false);
   const query = shallowRef(defaults());
   let displayedQuery = defaults();
   let request: AbortController | undefined;
   let statusRequest: AbortController | undefined;
   const identity = computed(() =>
      auth.token &&
      auth.currentMembership?.is_active &&
      ['owner', 'admin'].includes(auth.currentMembership.role_code)
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':')
         : ''
   );
   const storageKey = computed(
      () =>
         `${profile.key === 'tasks' ? 'automation-deliveries' : 'warehouse-automation-deliveries'}${profile.path.includes('/rules/') ? ':' + profile.path : ''}:${auth.tenantId}:${auth.user?.id ?? ''}`
   );
   const headers = () => ({ 'X-Tenant-ID': auth.tenantId });

   async function load(): Promise<boolean> {
      if (!identity.value) return false;
      request?.abort();
      statusRequest?.abort();
      const controller = new AbortController();
      request = controller;
      const scope = identity.value;
      const selected = { ...query.value };
      const options = { headers: headers(), signal: controller.signal };
      loading.value = true;
      error.value = '';
      try {
         const [configuration, counts, deliveries] = await Promise.all([
            api.get<AutomationSetting>(endpoint, options),
            api.get<AutomationStats>(`${endpoint}/status`, options),
            api.get<{ items: AutomationDelivery[]; total: number }>(
               `${endpoint}/deliveries`,
               {
                  ...options,
                  params: {
                     limit: selected.size,
                     offset: (selected.page - 1) * selected.size,
                     status: selected.status || undefined,
                     sort_field: selected.field,
                     sort_direction: selected.direction,
                  },
               }
            ),
         ]);
         if (controller.signal.aborted || identity.value !== scope)
            return false;
         accessDenied.value = false;
         setting.value = configuration.data;
         settingScope.value = scope;
         stats.value = counts.data;
         rows.value = deliveries.data.items;
         total.value = deliveries.data.total;
         displayedQuery = selected;
         return true;
      } catch (failure) {
         if (!controller.signal.aborted && identity.value === scope) {
            error.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403].includes(failure.response?.status ?? 0)
            ) {
               accessDenied.value = true;
               setting.value = null;
               settingScope.value = '';
               stats.value = null;
               rows.value = [];
               total.value = 0;
            }
            query.value = { ...displayedQuery };
         }
         return false;
      } finally {
         if (request === controller) {
            loading.value = false;
            request = undefined;
         }
      }
   }
   async function refreshStatus() {
      if (!identity.value || loading.value || busy.value) return;
      statusRequest?.abort();
      const controller = new AbortController();
      statusRequest = controller;
      const scope = identity.value;
      try {
         const options = { headers: headers(), signal: controller.signal };
         const [configuration, counts] = await Promise.all([
            api.get<AutomationSetting>(endpoint, options),
            api.get<AutomationStats>(`${endpoint}/status`, options),
         ]);
         if (!controller.signal.aborted && scope === identity.value) {
            setting.value = configuration.data;
            settingScope.value = scope;
            stats.value = counts.data;
         }
      } catch (failure) {
         if (
            !controller.signal.aborted &&
            scope === identity.value &&
            isAxiosError(failure) &&
            [401, 403].includes(failure.response?.status ?? 0)
         ) {
            accessDenied.value = true;
            setting.value = null;
            settingScope.value = '';
            stats.value = null;
            rows.value = [];
            total.value = 0;
            error.value = 'Нет доступа к настройкам автоматизации.';
         }
      } finally {
         if (statusRequest === controller) statusRequest = undefined;
      }
   }
   async function configure(enabled: boolean) {
      if (!setting.value || busy.value || !identity.value) return;
      const scope = identity.value;
      busy.value = true;
      error.value = '';
      try {
         const { data } = await api.put<AutomationSetting>(
            endpoint,
            { enabled, expected_version: setting.value.version },
            { headers: headers() }
         );
         if (scope === identity.value) {
            setting.value = data;
            settingScope.value = scope;
            await load();
         }
      } catch (failure) {
         if (scope === identity.value) {
            const message = extractApiError(failure);
            await load();
            if (scope === identity.value) error.value = message;
         }
      } finally {
         if (scope === identity.value) busy.value = false;
      }
   }
   async function replay(id: string) {
      if (!identity.value || busy.value) return;
      const scope = identity.value;
      busy.value = true;
      error.value = '';
      try {
         await api.post(
            `${endpoint}/deliveries/${id}/replay`,
            {
               reason: 'Ручной повтор из настроек автоматизации',
            },
            { headers: headers() }
         );
         if (scope === identity.value) await load();
      } catch (failure) {
         if (scope === identity.value) error.value = extractApiError(failure);
      } finally {
         if (scope === identity.value) busy.value = false;
      }
   }
   function change(values: Partial<QueryState>) {
      query.value = { ...query.value, ...values };
      void load();
   }
   function sort(field: string) {
      if (!['occurred_at', 'status', 'attempts'].includes(field)) return;
      change({
         page: 1,
         field,
         direction:
            query.value.field === field && query.value.direction === 'asc'
               ? 'desc'
               : 'asc',
      });
   }
   watch(
      identity,
      () => {
         request?.abort();
         request = undefined;
         statusRequest?.abort();
         statusRequest = undefined;
         setting.value = null;
         settingScope.value = '';
         stats.value = null;
         rows.value = [];
         total.value = 0;
         loading.value = false;
         busy.value = false;
         error.value = '';
         accessDenied.value = false;
         query.value = defaults();
         displayedQuery = defaults();
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => {
      request?.abort();
      statusRequest?.abort();
   });
   return {
      setting,
      settingScope,
      stats,
      rows,
      total,
      loading,
      busy,
      error,
      accessDenied,
      query,
      storageKey,
      load,
      configure,
      replay,
      refreshStatus,
      pauseRefresh: () => statusRequest?.abort(),
      sort,
      next: () => {
         if (
            !loading.value &&
            query.value.page * query.value.size < total.value
         )
            change({ page: query.value.page + 1 });
      },
      previous: () => {
         if (!loading.value && query.value.page > 1)
            change({ page: query.value.page - 1 });
      },
      setSize: (size: number) => {
         if ([5, 10, 20, 50, 100].includes(size)) change({ size, page: 1 });
      },
      setStatus: (status: string) => change({ status, page: 1 }),
   };
}
