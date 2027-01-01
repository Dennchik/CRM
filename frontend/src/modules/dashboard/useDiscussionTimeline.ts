import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import {
   mergeTimeline,
   type DiscussionEntry,
   type DiscussionResponse,
   type TaskAttention,
   type TaskMention,
} from '@/modules/tasks/timeline';

interface Submission {
   id: string;
   body: string;
   mentions: TaskMention[];
}
interface Draft {
   body: string;
   submission: Submission | null;
   mentions: TaskMention[];
}
const POLL_MS = 5000;

export function useDiscussionTimeline(
   taskId: () => string,
   resource: () => 'tasks' | 'task-projects' | 'messenger/chats' = () => 'tasks'
) {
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
   const product = computed(() =>
      resource() === 'messenger/chats' ? 'messenger' : 'tasks'
   );
   const viewPermission = computed(() =>
      product.value === 'messenger' ? 'messenger.view' : 'task.view'
   );
   const scope = computed(() =>
      identity.value &&
      taskId() &&
      access.canOpen(product.value, viewPermission.value) &&
      (resource() !== 'task-projects' ||
         access.hasCapability('tasks', 'tasks.project_chat'))
         ? `${identity.value}:${resource()}:${taskId()}`
         : ''
   );
   const entries = shallowRef<DiscussionEntry[]>([]);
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
         access.canOpen(
            product.value,
            product.value === 'messenger' ? 'messenger.send' : 'task.manage'
         )
   );
   const draft = ref('');
   const attentionAvailable = computed(
      () =>
         product.value === 'messenger' ||
         access.hasCapability(
            'tasks',
            resource() === 'tasks'
               ? 'tasks.discussion_attention'
               : 'tasks.project_chat'
         )
   );
   const mentions = shallowRef<TaskMention[]>([]);
   const attention = shallowRef<TaskAttention>({
      read_position: 0,
      unread_count: 0,
      mention_count: 0,
   });
   const readError = ref('');
   const readVersion = ref(0);
   let receiptRequest: AbortController | undefined;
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
         const { data } = await api.get<DiscussionResponse>(
            `/${resource()}/${id}/timeline`,
            { ...options(controller), params }
         );
         if (controller.signal.aborted || scope.value !== key) return;
         entries.value = mergeTimeline(entries.value, data.items);
         if (mode !== 'older' && data.items.length)
            latestReadPosition = data.items.at(-1)!.position;
         allowed.value = data.can_send;
         if (
            data.attention &&
            data.attention.read_position >= attention.value.read_position
         )
            attention.value = data.attention;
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
      if (
         !submission ||
         submission.body !== body ||
         JSON.stringify(submission.mentions) !== JSON.stringify(mentions.value)
      )
         submission = {
            id: crypto.randomUUID(),
            body,
            mentions: [...mentions.value],
         };
      const key = scope.value;
      const id = taskId();
      const pending = { ...submission };
      const controller = new AbortController();
      writeRequest = controller;
      sending.value = true;
      sendError.value = '';
      try {
         const { data } = await api.post<DiscussionEntry>(
            `/${resource()}/${id}/messages`,
            {
               client_message_id: pending.id,
               body,
               ...(attentionAvailable.value
                  ? {
                       mention_ids: pending.mentions.map(
                          (item) => item.user_id
                       ),
                    }
                  : {}),
            },
            options(controller)
         );
         if (controller.signal.aborted || scope.value !== key) return false;
         entries.value = mergeTimeline(entries.value, [data]);
         draft.value = '';
         mentions.value = [];
         submission = null;
         drafts.delete(key);
         return true;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === key) {
            sendError.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               failure.response?.status === 403 &&
               failure.response.data?.error?.code ===
                  'channel_publication_forbidden'
            ) {
               allowed.value = false;
               void load('new');
            } else if (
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
   async function markRead() {
      // Подтверждение собственной отправки не продвигает курсор прочитанной ленты.
      const position = latestReadPosition;
      if (
         !attentionAvailable.value ||
         !scope.value ||
         denied ||
         loading.value ||
         receiptRequest ||
         position <= attention.value.read_position
      )
         return;
      const controller = new AbortController();
      receiptRequest = controller;
      const key = scope.value;
      try {
         const { data } = await api.put<TaskAttention>(
            `/${resource()}/${taskId()}/read`,
            { position },
            options(controller)
         );
         if (controller.signal.aborted || scope.value !== key) return;
         if (data.read_position >= attention.value.read_position)
            attention.value = data;
         readError.value = '';
         readVersion.value++;
      } catch (failure) {
         if (!controller.signal.aborted && scope.value === key)
            readError.value = extractApiError(failure);
      } finally {
         if (receiptRequest === controller) receiptRequest = undefined;
      }
   }
   function addMention(item: TaskMention) {
      if (
         mentions.value.length < 20 &&
         !mentions.value.some((row) => row.user_id === item.user_id)
      )
         mentions.value = [...mentions.value, item];
   }
   function removeMention(id: string) {
      mentions.value = mentions.value.filter((row) => row.user_id !== id);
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
            drafts.set(previous, {
               body: draft.value,
               submission,
               mentions: [...mentions.value],
            });
         readRequest?.abort();
         olderRequest?.abort();
         writeRequest?.abort();
         receiptRequest?.abort();
         receiptRequest = undefined;
         readRequest = undefined;
         olderRequest = undefined;
         writeRequest = undefined;
         clearTimeout(timer);
         entries.value = [];
         allowed.value = false;
         hasOlder.value = false;
         latestReadPosition = 0;
         attention.value = {
            read_position: 0,
            unread_count: 0,
            mention_count: 0,
         };
         readError.value = '';
         loading.value = false;
         loadingOlder.value = false;
         sending.value = false;
         error.value = '';
         sendError.value = '';
         denied = false;
         draft.value = drafts.get(key)?.body ?? '';
         submission = drafts.get(key)?.submission ?? null;
         mentions.value = drafts.get(key)?.mentions ?? [];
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
      receiptRequest?.abort();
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
      mentions,
      addMention,
      removeMention,
      attention,
      markRead,
      readError,
      readVersion,
      attentionAvailable,
      currentUserId: computed(() => auth.user?.id),
   };
}
