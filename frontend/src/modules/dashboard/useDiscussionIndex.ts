import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import type {
   ConversationFilter,
   TaskTimelinePreview,
} from '@/modules/tasks/timeline';
export interface DiscussionSummary {
   id: string;
   kind: 'task' | 'project' | 'direct' | 'group' | 'channel';
   product_code?: string;
   title: string;
   updated_at: string;
   last_entry: TaskTimelinePreview | null;
   unread_count: number;
   mention_count: number;
}
export function useDiscussionIndex(active: () => boolean) {
   const auth = useAuthStore();
   const access = useProductAccessStore();
   const combined = computed(() => access.hasProduct('messenger'));
   const available = computed(
      () =>
         (access.canOpen('tasks', 'task.view') &&
            access.hasCapability('tasks', 'tasks.project_chat')) ||
         access.canOpen('messenger', 'messenger.view')
   );
   const cursors = shallowRef<(string | undefined)[]>([undefined]);
   const nextCursor = shallowRef<string | null>(null);
   const scope = computed(() =>
      active() &&
      auth.token &&
      auth.currentMembership?.is_active &&
      available.value
         ? [
              auth.user?.id,
              auth.tenantId,
              auth.currentMembership.role_code,
           ].join(':')
         : ''
   );
   const rows = shallowRef<DiscussionSummary[]>([]);
   const total = ref(0);
   const offset = ref(0);
   const search = ref('');
   const filter = ref<ConversationFilter>('all');
   const loading = ref(false);
   const error = ref('');
   let request: AbortController | undefined;
   let timer: ReturnType<typeof setTimeout> | undefined;
   let disposed = false;
   let denied = false;
   async function load(silent = false) {
      clearTimeout(timer);
      request?.abort();
      if (!scope.value) return;
      const key = scope.value;
      const controller = new AbortController();
      request = controller;
      loading.value = !silent;
      error.value = '';
      try {
         const { data } = await api.get<{
            items: DiscussionSummary[];
            total: number;
            next_cursor?: string | null;
         }>(combined.value ? '/workspace/discussions' : '/task-discussions', {
            signal: controller.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
            params: {
               limit: 10,
               offset: combined.value ? undefined : offset.value,
               cursor: combined.value
                  ? cursors.value[offset.value / 10]
                  : undefined,
               search: search.value || undefined,
               conversation_filter: filter.value,
            },
         });
         if (controller.signal.aborted || scope.value !== key) return;
         nextCursor.value = data.next_cursor ?? null;
         rows.value = data.items;
         total.value = data.total;
         denied = false;
      } catch (failure) {
         if (controller.signal.aborted || scope.value !== key) return;
         error.value = extractApiError(failure);
         if (
            isAxiosError(failure) &&
            [401, 403, 404].includes(failure.response?.status ?? 0)
         ) {
            rows.value = [];
            total.value = 0;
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
   function refresh() {
      void load(true);
   }
   function find(value: string) {
      search.value = value.trim();
      cursors.value = [undefined];
      nextCursor.value = null;
      offset.value = 0;
   }
   function chooseFilter(value: ConversationFilter) {
      filter.value = value;
      cursors.value = [undefined];
      nextCursor.value = null;
      offset.value = 0;
   }
   function page(direction: -1 | 1) {
      const next = offset.value + direction * 10;
      if (loading.value || next < 0 || next >= total.value) return;
      if (combined.value && direction === 1) {
         if (!nextCursor.value) return;
         cursors.value = [
            ...cursors.value.slice(0, next / 10),
            nextCursor.value,
         ];
      }
      offset.value = next;
   }
   watch(
      scope,
      () => {
         request?.abort();
         request = undefined;
         clearTimeout(timer);
         rows.value = [];
         total.value = 0;
         cursors.value = [undefined];
         nextCursor.value = null;
         offset.value = 0;
         search.value = '';
         filter.value = 'all';
         error.value = '';
         loading.value = false;
         denied = false;
      },
      { flush: 'sync' }
   );
   watch(
      () => [scope.value, offset.value, search.value, filter.value],
      () => {
         void load();
      },
      { immediate: true }
   );
   onScopeDispose(() => {
      disposed = true;
      clearTimeout(timer);
      request?.abort();
   });
   return {
      available,
      rows,
      total,
      offset,
      search,
      filter,
      loading,
      error,
      refresh,
      load,
      find,
      chooseFilter,
      page,
   };
}
