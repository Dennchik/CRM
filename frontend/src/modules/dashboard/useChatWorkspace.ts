import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import type {
   ConversationFilter,
   TaskTimelinePreview,
} from '@/modules/tasks/timeline';

export interface Chat {
   id: string;
   kind: 'direct' | 'group' | 'channel';
   title: string;
   version: number;
   updated_at: string;
   is_archived: boolean;
   can_manage: boolean;
   can_send: boolean;
   can_claim_ownership: boolean;
   member_count: number;
   last_entry: TaskTimelinePreview | null;
   unread_count: number;
   mention_count: number;
}
export interface ChatMember {
   user_id: string;
   full_name: string;
   role: 'owner' | 'editor' | 'member';
   can_mention: boolean;
}
export function useChatWorkspace(
   active: () => boolean,
   selected: () => string,
   channels: () => boolean = () => false
) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const available = computed(
      () =>
         access.canOpen('messenger', 'messenger.view') &&
         (!channels() ||
            access.hasCapability('messenger', 'messenger.channels'))
   );
   const channelsAvailable = computed(() =>
      access.hasCapability('messenger', 'messenger.channels')
   );
   const canCreate = computed(() =>
      access.canOpen('messenger', 'messenger.send')
   );
   const identity = computed(() =>
      auth.token && auth.currentMembership?.is_active && available.value
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':') + (channels() ? ':channels' : ':chats')
         : ''
   );
   const rows = shallowRef<Chat[]>([]);
   const chat = shallowRef<Chat | null>(null);
   const members = shallowRef<ChatMember[]>([]);
   const total = ref(0),
      offset = ref(0),
      search = ref('');
   const filter = ref<ConversationFilter>('all');
   const includeArchived = ref(false);
   const loading = ref(false),
      detailLoading = ref(false),
      busy = ref(false);
   const error = ref(''),
      detailError = ref(''),
      commandError = ref('');
   let listRequest: AbortController | undefined,
      detailRequest: AbortController | undefined,
      commandRequest: AbortController | undefined;
   let timer: ReturnType<typeof setTimeout> | undefined;
   let disposed = false;
   const options = (controller: AbortController) => ({
      signal: controller.signal,
      headers: { 'X-Tenant-ID': auth.tenantId },
   });
   function schedule() {
      clearTimeout(timer);
      if (!disposed && identity.value && active())
         timer = setTimeout(() => {
            if (
               typeof document === 'undefined' ||
               document.visibilityState !== 'hidden'
            )
               void load(true);
            else schedule();
         }, 5000);
   }
   async function load(silent = false) {
      clearTimeout(timer);
      listRequest?.abort();
      if (!identity.value || !active()) return;
      const key = identity.value,
         controller = new AbortController();
      listRequest = controller;
      loading.value = !silent;
      error.value = '';
      try {
         const { data } = await api.get<{ items: Chat[]; total: number }>(
            channels() ? '/messenger/channels' : '/messenger/chats',
            {
               ...options(controller),
               params: {
                  limit: 10,
                  offset: offset.value,
                  search: search.value || undefined,
                  conversation_filter: filter.value,
                  include_archived: includeArchived.value,
               },
            }
         );
         if (controller.signal.aborted || identity.value !== key) return;
         rows.value = data.items;
         total.value = data.total;
         if (offset.value && offset.value >= data.total) offset.value = 0;
      } catch (failure) {
         if (!controller.signal.aborted && identity.value === key) {
            error.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403, 404].includes(failure.response?.status ?? 0)
            ) {
               rows.value = [];
               total.value = 0;
            }
         }
      } finally {
         if (listRequest === controller) {
            loading.value = false;
            schedule();
         }
      }
   }
   async function detail() {
      detailRequest?.abort();
      if (!identity.value || !selected()) {
         chat.value = null;
         members.value = [];
         detailLoading.value = false;
         return;
      }
      const id = selected(),
         key = identity.value,
         controller = new AbortController();
      detailRequest = controller;
      detailLoading.value = true;
      detailError.value = '';
      try {
         const [response, roster] = await Promise.all([
            api.get<Chat>(`/messenger/chats/${id}`, options(controller)),
            api.get<ChatMember[]>(
               `/messenger/chats/${id}/members`,
               options(controller)
            ),
         ]);
         if (
            controller.signal.aborted ||
            identity.value !== key ||
            selected() !== id
         )
            return;
         chat.value = response.data;
         members.value = roster.data;
      } catch (failure) {
         if (
            !controller.signal.aborted &&
            identity.value === key &&
            selected() === id
         ) {
            detailError.value = extractApiError(failure);
            chat.value = null;
            members.value = [];
         }
      } finally {
         if (detailRequest === controller) detailLoading.value = false;
      }
   }
   async function command(
      path: string,
      method: 'post' | 'put' | 'patch' | 'delete',
      data?: unknown,
      resource: 'chats' | 'channels' = 'chats'
   ): Promise<Chat | true | null> {
      if (busy.value || !identity.value) return null;
      const key = identity.value,
         id = selected(),
         controller = new AbortController();
      commandRequest = controller;
      busy.value = true;
      commandError.value = '';
      try {
         const response = await api.request<Chat>({
            url: `/messenger/${resource}${path}`,
            method,
            data,
            ...options(controller),
         });
         if (
            controller.signal.aborted ||
            identity.value !== key ||
            selected() !== id
         )
            return null;
         void load(true);
         if (id && !path.endsWith('/leave')) void detail();
         return response.data || true;
      } catch (failure) {
         if (
            !controller.signal.aborted &&
            identity.value === key &&
            selected() === id
         ) {
            commandError.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403, 404].includes(failure.response?.status ?? 0)
            )
               void detail();
         }
         return null;
      } finally {
         if (commandRequest === controller) busy.value = false;
      }
   }
   function find(value: string) {
      search.value = value.trim();
      offset.value = 0;
   }
   function chooseFilter(value: ConversationFilter) {
      filter.value = value;
      offset.value = 0;
   }
   function page(direction: -1 | 1) {
      const next = offset.value + direction * 10;
      if (!loading.value && next >= 0 && next < total.value)
         offset.value = next;
   }
   watch(
      identity,
      () => {
         listRequest?.abort();
         detailRequest?.abort();
         commandRequest?.abort();
         clearTimeout(timer);
         rows.value = [];
         chat.value = null;
         members.value = [];
         total.value = 0;
         offset.value = 0;
         search.value = '';
         filter.value = 'all';
         includeArchived.value = false;
         error.value = '';
         detailError.value = '';
         commandError.value = '';
         loading.value = false;
         detailLoading.value = false;
         busy.value = false;
      },
      { flush: 'sync' }
   );
   watch(
      () => [
         identity.value,
         active(),
         channels(),
         offset.value,
         search.value,
         filter.value,
         includeArchived.value,
      ],
      () => {
         void load();
      },
      { immediate: true }
   );
   watch(
      () => [identity.value, selected()],
      () => {
         chat.value = null;
         members.value = [];
         commandError.value = '';
         void detail();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => {
      disposed = true;
      clearTimeout(timer);
      listRequest?.abort();
      detailRequest?.abort();
      commandRequest?.abort();
   });
   return {
      available,
      channelsAvailable,
      canCreate,
      rows,
      chat,
      members,
      total,
      offset,
      search,
      filter,
      includeArchived,
      loading,
      detailLoading,
      busy,
      error,
      detailError,
      commandError,
      load,
      detail,
      command,
      find,
      chooseFilter,
      page,
   };
}
