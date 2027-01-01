import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import {
   mergeTimeline,
   type TaskTimelineEntry,
   type TaskTimelineResponse,
} from '@/modules/tasks/timeline';

interface Submission {
   id: string;
   body: string;
}
interface Draft {
   body: string;
   submission: Submission | null;
}
const POLL_MS = 5000;

export function useTaskTimeline(taskId: () => string) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const identity = computed(() =>
      auth.token && auth.currentMembership?.is_active
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':')
         : ''
   );
   const scope = computed(() =>
      identity.value && taskId() && access.canOpen('tasks', 'task.view')
         ? `${identity.value}:${taskId()}`
         : ''
   );
   const entries = shallowRef<TaskTimelineEntry[]>([]);
   const loading = ref(false);
   const loadingOlder = ref(false);
   const sending = ref(false);
   const error = ref('');
   const sendError = ref('');
   const hasOlder = ref(false);
   const allowed = ref(false);
   const canSend = computed(
      () =>
         !!scope.value &&
         allowed.value &&
         access.canOpen('tasks', 'task.manage')
   );
   const draft = ref('');
   const drafts = new Map<string, Draft>();
   let submission: Submission | null = null;
   let readRequest: AbortController | undefined;
   let olderRequest: AbortController | undefined;
   let writeRequest: AbortController | undefined;
   let timer: ReturnType<typeof setTimeout> | undefined;
   let disposed = false;
   let denied = false;
   let latestReadPosition = 0;
   const visible = () =>
      typeof document === 'undefined' || document.visibilityState !== 'hidden';
   const options = (controller: AbortController) => ({
      signal: controller.signal,
      headers: { 'X-Tenant-ID': auth.tenantId },
   });
   function schedule() {
      clearTimeout(timer);
      if (disposed || !scope.value || denied || !visible()) return;
      timer = setTimeout(() => {
         void load('new');
      }, POLL_MS);
   }
   async function load(mode: 'initial' | 'new' | 'older' = 'initial') {
      if (
         !scope.value ||
         (mode === 'older' && (loadingOlder.value || !hasOlder.value))
      )
         return;
      const controller = new AbortController();
      if (mode === 'older') {
         olderRequest?.abort();
         olderRequest = controller;
         loadingOlder.value = true;
      } else {
         readRequest?.abort();
         readRequest = controller;
         loading.value = mode === 'initial';
      }
      const key = scope.value;
      const id = taskId();
      const params: Record<string, number> = { limit: 50 };
      if (mode === 'older' && entries.value[0])
         params.before = entries.value[0].position;
      const forward = mode !== 'older' && latestReadPosition > 0;
      if (forward) params.after = latestReadPosition;
      try {
         const { data } = await api.get<TaskTimelineResponse>(
            `/tasks/${id}/timeline`,
            { ...options(controller), params }
         );
         if (controller.signal.aborted || scope.value !== key) return;
         entries.value = mergeTimeline(entries.value, data.items);
         if (mode !== 'older' && data.items.length)
            latestReadPosition = data.items.at(-1)!.position;
         allowed.value = data.can_send;
         if (!forward) hasOlder.value = data.has_more;
         error.value = '';
         denied = false;
      } catch (failure) {
         if (controller.signal.aborted || scope.value !== key) return;
         error.value = extractApiError(failure);
         if (
            isAxiosError(failure) &&
            [401, 403, 404].includes(failure.response?.status ?? 0)
         ) {
            denied = true;
            entries.value = [];
            allowed.value = false;
            latestReadPosition = 0;
         }
      } finally {
         if (olderRequest === controller) loadingOlder.value = false;
         if (readRequest === controller) {
            loading.value = false;
            schedule();
         }
      }
   }
   async function send(): Promise<boolean> {
      const body = draft.value.trim();
      if (!canSend.value || sending.value || !body || body.length > 4000)
         return false;
      if (!submission || submission.body !== body)
         submission = { id: crypto.randomUUID(), body };
      const key = scope.value;
      const id = taskId();
      const pending = { ...submission };
      const controller = new AbortController();
      writeRequest = controller;
      sending.value = true;
      sendError.value = '';
      try {
         const { data } = await api.post<TaskTimelineEntry>(
            `/tasks/${id}/messages`,
            {
               client_message_id: pending.id,
               body,
            },
            options(controller)
         );
         if (controller.signal.aborted || scope.value !== key) return false;
         entries.value = mergeTimeline(entries.value, [data]);
         draft.value = '';
         submission = null;
         drafts.delete(key);
         return true;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === key) {
            sendError.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403, 404].includes(failure.response?.status ?? 0)
            ) {
               entries.value = [];
               allowed.value = false;
               denied = true;
               latestReadPosition = 0;
               clearTimeout(timer);
            }
         }
         return false;
      } finally {
         if (writeRequest === controller) sending.value = false;
      }
   }
   watch(
      identity,
      () => {
         drafts.clear();
      },
      { flush: 'sync' }
   );
   watch(
      scope,
      (key, previous) => {
         if (previous && previous.startsWith(`${identity.value}:`))
            drafts.set(previous, { body: draft.value, submission });
         readRequest?.abort();
         olderRequest?.abort();
         writeRequest?.abort();
         readRequest = undefined;
         olderRequest = undefined;
         writeRequest = undefined;
         clearTimeout(timer);
         entries.value = [];
         allowed.value = false;
         hasOlder.value = false;
         latestReadPosition = 0;
         loading.value = false;
         loadingOlder.value = false;
         sending.value = false;
         error.value = '';
         sendError.value = '';
         denied = false;
         draft.value = drafts.get(key)?.body ?? '';
         submission = drafts.get(key)?.submission ?? null;
         if (key) void load();
      },
      { immediate: true, flush: 'sync' }
   );
   function visibilityChanged() {
      clearTimeout(timer);
      if (visible() && scope.value && !denied) void load('new');
   }
   if (typeof document !== 'undefined')
      document.addEventListener('visibilitychange', visibilityChanged);
   onScopeDispose(() => {
      disposed = true;
      clearTimeout(timer);
      readRequest?.abort();
      olderRequest?.abort();
      writeRequest?.abort();
      drafts.clear();
      if (typeof document !== 'undefined')
         document.removeEventListener('visibilitychange', visibilityChanged);
   });
   return {
      entries,
      loading,
      loadingOlder,
      sending,
      error,
      sendError,
      hasOlder,
      canSend,
      draft,
      load,
      send,
      currentUserId: computed(() => auth.user?.id),
   };
}
