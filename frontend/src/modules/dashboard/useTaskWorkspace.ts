import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import type { Task, TaskList, TaskStatus } from '@/modules/tasks/types';
import type { WorkspaceLayout } from './workspace';
import type { ConversationFilter } from '@/modules/tasks/timeline';

const PAGE_SIZE = 10;

export function useTaskWorkspace(
   view: () => WorkspaceLayout,
   ready: () => boolean,
   projectId: () => string = () => '',
   listEnabled: () => boolean = () => true
) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const rows = shallowRef<Task[]>([]);
   const total = ref(0);
   const offset = ref(0);
   const search = ref('');
   const conversationFilter = ref<ConversationFilter>('all');
   const selected = shallowRef<Task | null>(null);
   const selectedId = ref('');
   const loading = ref(false);
   const detailLoading = ref(false);
   const saving = ref(false);
   const error = ref('');
   const detailError = ref('');
   const actionError = ref('');
   const identity = computed(() =>
      auth.token && auth.currentMembership?.is_active
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':')
         : ''
   );
   const available = computed(
      () => !!identity.value && ready() && access.canOpen('tasks', 'task.view')
   );
   const canManage = computed(
      () => available.value && access.canOpen('tasks', 'task.manage')
   );
   const attentionAvailable = computed(() =>
      access.hasCapability('tasks', 'tasks.discussion_attention')
   );
   const scope = computed(() => (available.value ? identity.value : ''));
   let listRequest: AbortController | undefined;
   let detailRequest: AbortController | undefined;
   let writeRequest: AbortController | undefined;
   let pollTimer: ReturnType<typeof setTimeout> | undefined;
   let disposed = false;
   let denied = false;
   const options = (controller: AbortController) => ({
      signal: controller.signal,
      headers: { 'X-Tenant-ID': auth.tenantId },
   });
   function clearSelection() {
      detailRequest?.abort();
      detailRequest = undefined;
      selected.value = null;
      selectedId.value = '';
      detailLoading.value = false;
      detailError.value = '';
      actionError.value = '';
   }
   async function load(silent = false) {
      clearTimeout(pollTimer);
      listRequest?.abort();
      if (!scope.value || !listEnabled()) return;
      if (!silent) denied = false;
      const currentScope = scope.value;
      const controller = new AbortController();
      listRequest = controller;
      loading.value = !silent;
      error.value = '';
      const query = new URLSearchParams({
         limit: String(PAGE_SIZE),
         offset: String(offset.value),
         sort_by: 'updated_at',
         order: 'desc',
      });
      if (search.value) query.set('search', search.value);
      if (projectId()) query.set('project_id', projectId());
      if (attentionAvailable.value)
         query.set('conversation_filter', conversationFilter.value);
      if (view().task_scope === 'mine')
         for (const role of ['doer', 'helper', 'assigner', 'observer'])
            query.append('roles', role);
      const statuses =
         view().task_filter === 'active'
            ? ['open', 'in_progress', 'review', 'deferred']
            : view().task_filter === 'done'
              ? ['done']
              : [];
      for (const status of statuses) query.append('status', status);
      try {
         const { data } = await api.get<TaskList>('/tasks', {
            ...options(controller),
            params: query,
         });
         if (controller.signal.aborted || scope.value !== currentScope) return;
         rows.value = data.items;
         total.value = data.total;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === currentScope) {
            error.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403, 404].includes(failure.response?.status ?? 0)
            ) {
               denied = true;
               rows.value = [];
               total.value = 0;
               clearSelection();
            }
         }
      } finally {
         if (listRequest === controller) loading.value = false;
         if (listRequest === controller) scheduleRefresh();
      }
   }
   function scheduleRefresh() {
      clearTimeout(pollTimer);
      if (!disposed && !denied && scope.value && listEnabled())
         pollTimer = setTimeout(() => {
            if (
               typeof document === 'undefined' ||
               document.visibilityState !== 'hidden'
            )
               void load(true);
            else scheduleRefresh();
         }, 5000);
   }
   function refresh() {
      void load(true);
   }
   function filter(value: ConversationFilter) {
      offset.value = 0;
      conversationFilter.value = value;
   }
   async function select(id: string) {
      clearSelection();
      if (!scope.value) return;
      selectedId.value = id;
      const currentScope = scope.value;
      const controller = new AbortController();
      detailRequest = controller;
      detailLoading.value = true;
      try {
         const { data } = await api.get<Task>(
            `/tasks/${id}`,
            options(controller)
         );
         if (!controller.signal.aborted && scope.value === currentScope)
            selected.value = data;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === currentScope)
            detailError.value = extractApiError(failure);
      } finally {
         if (detailRequest === controller) detailLoading.value = false;
      }
   }
   async function changeStatus(status: TaskStatus) {
      const task = selected.value;
      if (!task || task.archived_at || !canManage.value || saving.value)
         return false;
      const currentScope = scope.value;
      const controller = new AbortController();
      writeRequest = controller;
      saving.value = true;
      actionError.value = '';
      try {
         const { data } = await api.patch<Task>(
            `/tasks/${task.id}`,
            { status },
            options(controller)
         );
         if (controller.signal.aborted || scope.value !== currentScope)
            return false;
         if (selectedId.value === task.id) selected.value = data;
         await load();
         return true;
      } catch (failure) {
         if (
            !controller.signal.aborted &&
            scope.value === currentScope &&
            selectedId.value === task.id
         )
            actionError.value = extractApiError(failure);
         return false;
      } finally {
         if (writeRequest === controller) saving.value = false;
      }
   }
   function find(value: string) {
      offset.value = 0;
      search.value = value.trim();
   }
   function page(direction: -1 | 1) {
      const next = offset.value + PAGE_SIZE * direction;
      if (!loading.value && next >= 0 && next < total.value)
         offset.value = next;
   }
   watch(
      scope,
      () => {
         listRequest?.abort();
         denied = false;
         clearTimeout(pollTimer);
         writeRequest?.abort();
         writeRequest = undefined;
         clearSelection();
         rows.value = [];
         total.value = 0;
         offset.value = 0;
         search.value = '';
         conversationFilter.value = 'all';
         loading.value = false;
         saving.value = false;
         error.value = '';
      },
      { flush: 'sync' }
   );
   watch(
      () => [view().task_scope, view().task_filter],
      () => {
         offset.value = 0;
      },
      { flush: 'sync' }
   );
   watch(
      () => [
         scope.value,
         view().task_scope,
         view().task_filter,
         search.value,
         offset.value,
         projectId(),
         conversationFilter.value,
         listEnabled(),
      ],
      () => {
         clearSelection();
         void load();
      },
      { immediate: true }
   );
   onScopeDispose(() => {
      disposed = true;
      clearTimeout(pollTimer);
      listRequest?.abort();
      detailRequest?.abort();
      writeRequest?.abort();
   });
   return {
      rows,
      total,
      offset,
      search,
      conversationFilter,
      filter,
      refresh,
      attentionAvailable,
      selected,
      selectedId,
      loading,
      detailLoading,
      saving,
      error,
      detailError,
      actionError,
      available,
      canManage,
      load,
      select,
      clearSelection,
      changeStatus,
      find,
      page,
   };
}
