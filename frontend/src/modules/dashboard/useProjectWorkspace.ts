import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import type { WorkspaceProject } from './workspace';

export function useProjectWorkspace(id: () => string, active: () => boolean) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const scope = computed(() =>
      active() &&
      id() &&
      auth.token &&
      auth.currentMembership?.is_active &&
      access.canOpen('tasks', 'task.view') &&
      access.hasCapability('tasks', 'tasks.project_chat')
         ? `${auth.user?.id}:${auth.tenantId}:${auth.currentMembership.role_code}:${id()}`
         : ''
   );
   const project = shallowRef<WorkspaceProject | null>(null);
   const loading = ref(false);
   const busy = ref(false);
   const error = ref('');
   const actionError = ref('');
   const revision = ref(0);
   const canManage = computed(
      () => !!scope.value && access.canOpen('tasks', 'task.manage')
   );
   let request: AbortController | undefined;
   let write: AbortController | undefined;
   let timer: ReturnType<typeof setTimeout> | undefined;
   let disposed = false;
   let denied = false;
   const options = (controller: AbortController) => ({
      signal: controller.signal,
      headers: { 'X-Tenant-ID': auth.tenantId },
   });
   async function load(silent = false) {
      clearTimeout(timer);
      if (!scope.value) return;
      request?.abort();
      const controller = new AbortController();
      request = controller;
      const key = scope.value;
      loading.value = !silent;
      error.value = '';
      try {
         const { data } = await api.get<WorkspaceProject>(
            `/task-projects/${id()}`,
            options(controller)
         );
         if (controller.signal.aborted || scope.value !== key) return;
         project.value = data;
         denied = false;
      } catch (failure) {
         if (controller.signal.aborted || scope.value !== key) return;
         error.value = extractApiError(failure);
         if (
            isAxiosError(failure) &&
            [401, 403, 404].includes(failure.response?.status ?? 0)
         ) {
            project.value = null;
            denied = true;
         }
      } finally {
         if (request === controller) {
            loading.value = false;
            schedule();
         }
      }
   }
   function schedule() {
      clearTimeout(timer);
      if (!disposed && !denied && scope.value)
         timer = setTimeout(() => {
            if (
               typeof document === 'undefined' ||
               document.visibilityState !== 'hidden'
            )
               void load(true);
            else schedule();
         }, 5000);
   }
   async function mutate(
      path: string,
      body: object,
      method: 'post' | 'delete' = 'post'
   ) {
      if (!canManage.value || busy.value) return false;
      const key = scope.value;
      const controller = new AbortController();
      write = controller;
      busy.value = true;
      actionError.value = '';
      try {
         if (method === 'delete') await api.delete(path, options(controller));
         else await api.post(path, body, options(controller));
         if (controller.signal.aborted || scope.value !== key) return false;
         await load(true);
         if (controller.signal.aborted || scope.value !== key) return false;
         revision.value++;
         return true;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === key)
            actionError.value = extractApiError(failure);
         return false;
      } finally {
         if (write === controller) busy.value = false;
      }
   }
   async function archive() {
      const current = project.value;
      if (!current || !canManage.value) return;
      const key = scope.value;
      const accepted = await confirmAction(
         current.archived_at
            ? 'Восстановить проект и возможность общения в нём?'
            : 'Отправить проект в архив? Его чат и задачи сохранятся.',
         {
            title: current.archived_at
               ? 'Восстановление проекта'
               : 'Архивирование проекта',
            confirmLabel: current.archived_at ? 'Восстановить' : 'В архив',
         }
      );
      if (!accepted || scope.value !== key) return;
      await mutate(
         `/task-projects/${current.id}/${current.archived_at ? 'restore' : 'archive'}`,
         { version: current.version }
      );
   }
   async function createTask(title: string) {
      if (!project.value || project.value.archived_at || !title.trim())
         return false;
      return mutate('/tasks', {
         title: title.trim(),
         project_id: project.value.id,
      });
   }
   async function attach(taskId: string) {
      if (!project.value || project.value.archived_at || !taskId) return false;
      return mutate(`/task-projects/${project.value.id}/tasks`, {
         task_id: taskId,
      });
   }
   async function detach(taskId: string) {
      if (!project.value || project.value.archived_at) return false;
      return mutate(
         `/task-projects/${project.value.id}/tasks/${taskId}`,
         {},
         'delete'
      );
   }
   function changed(value: WorkspaceProject) {
      if (value.id === id()) {
         project.value = value;
         revision.value++;
      }
   }
   watch(
      scope,
      () => {
         request?.abort();
         write?.abort();
         clearTimeout(timer);
         request = undefined;
         write = undefined;
         project.value = null;
         loading.value = false;
         busy.value = false;
         error.value = '';
         actionError.value = '';
         denied = false;
         if (scope.value) void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => {
      disposed = true;
      clearTimeout(timer);
      request?.abort();
      write?.abort();
   });
   return {
      project,
      loading,
      busy,
      error,
      actionError,
      canManage,
      revision,
      load,
      archive,
      createTask,
      attach,
      detach,
      changed,
   };
}
