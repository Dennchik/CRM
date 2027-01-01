import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import type { Task, TaskList, TaskStatus } from '@/modules/tasks/types';
import type { WorkspaceLayout } from './workspace';

const PAGE_SIZE = 10;

export function useTaskWorkspace(
   view: () => WorkspaceLayout,
   ready: () => boolean,
   projectId: () => string = () => ''
) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const rows = shallowRef<Task[]>([]);
   const total = ref(0);
   const offset = ref(0);
   const search = ref('');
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
   const scope = computed(() => (available.value ? identity.value : ''));
   let listRequest: AbortController | undefined;
   let detailRequest: AbortController | undefined;
   let writeRequest: AbortController | undefined;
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
   async function load() {
      listRequest?.abort();
      if (!scope.value) return;
      const currentScope = scope.value;
      const controller = new AbortController();
      listRequest = controller;
      loading.value = true;
      error.value = '';
      const query = new URLSearchParams({
         limit: String(PAGE_SIZE),
         offset: String(offset.value),
         sort_by: 'updated_at',
         order: 'desc',
      });
      if (search.value) query.set('search', search.value);
      if (projectId()) query.set('project_id', projectId());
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
         if (!controller.signal.aborted && scope.value === currentScope)
            error.value = extractApiError(failure);
      } finally {
         if (listRequest === controller) loading.value = false;
      }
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
         writeRequest?.abort();
         writeRequest = undefined;
         clearSelection();
         rows.value = [];
         total.value = 0;
         offset.value = 0;
         search.value = '';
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
      ],
      () => {
         clearSelection();
         void load();
      },
      { immediate: true }
   );
   onScopeDispose(() => {
      listRequest?.abort();
      detailRequest?.abort();
      writeRequest?.abort();
   });
   return {
      rows,
      total,
      offset,
      search,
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
