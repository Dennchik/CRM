<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import {
   eventDescription,
   type ConversationFilter,
} from '@/modules/tasks/timeline';
import ProjectEditor from './ProjectEditor.vue';

import type { WorkspaceProject } from '../workspace';
const props = defineProps<{
   active: boolean;
   selectedId: string;
   refreshKey?: number;
}>();
const emit = defineEmits<{ select: [project: WorkspaceProject] }>();
const auth = useAuthStore();
const access = useProductAccessStore();
const managed = computed(() =>
   access.hasCapability('tasks', 'tasks.project_chat')
);
const canManage = computed(
   () => managed.value && access.canOpen('tasks', 'task.manage')
);
const editor = ref(false);
const archived = ref(false);
const filter = ref<ConversationFilter>('all');
const filters: { value: ConversationFilter; label: string }[] = [
   { value: 'all', label: 'Все' },
   { value: 'unread', label: 'Непрочитанные' },
   { value: 'mentions', label: 'С упоминанием' },
];
const scope = computed(() =>
   props.active && auth.token && auth.currentMembership?.is_active
      ? [auth.user?.id, auth.tenantId, auth.currentMembership.role_code].join(
           ':'
        )
      : ''
);
const rows = shallowRef<WorkspaceProject[]>([]);
const loading = ref(false);
const error = ref('');
const query = ref('');
const search = ref('');
const offset = ref(0);
const total = ref(0);
let request: AbortController | undefined;
let timer: ReturnType<typeof setTimeout> | undefined;
let disposed = false;
async function load(silent = false) {
   clearTimeout(timer);
   request?.abort();
   if (!scope.value) return;
   const controller = new AbortController();
   request = controller;
   const key = scope.value;
   loading.value = !silent;
   error.value = '';
   try {
      const { data } = await api.get<{
         items: WorkspaceProject[];
         total: number;
      }>('/task-projects', {
         signal: controller.signal,
         headers: { 'X-Tenant-ID': auth.tenantId },
         params: {
            limit: 10,
            offset: offset.value,
            search: search.value || undefined,
            ...(managed.value
               ? {
                    include_archived: archived.value,
                    conversation_filter: filter.value,
                 }
               : {}),
         },
      });
      if (controller.signal.aborted || scope.value !== key) return;
      rows.value = data.items;
      total.value = data.total;
   } catch (failure) {
      if (!controller.signal.aborted && scope.value === key)
         error.value = extractApiError(failure);
   } finally {
      if (request === controller) loading.value = false;
      if (request === controller) schedule();
   }
}
function schedule() {
   clearTimeout(timer);
   if (!disposed && scope.value)
      timer = setTimeout(() => {
         if (document.visibilityState !== 'hidden') void load(true);
         else schedule();
      }, 5000);
}
function saved(project: WorkspaceProject) {
   void load();
   emit('select', project);
}
watch(
   scope,
   () => {
      request?.abort();
      clearTimeout(timer);
      editor.value = false;
      archived.value = false;
      filter.value = 'all';
      rows.value = [];
      total.value = 0;
      offset.value = 0;
      query.value = '';
      search.value = '';
      loading.value = false;
   },
   { flush: 'sync' }
);
watch(
   () => [
      scope.value,
      search.value,
      offset.value,
      archived.value,
      filter.value,
   ],
   () => {
      void load();
   },
   { immediate: true }
);
function find() {
   offset.value = 0;
   search.value = query.value.trim();
}
watch(
   () => props.refreshKey,
   () => {
      void load(true);
   }
);
watch(
   () => [archived.value, filter.value],
   () => {
      offset.value = 0;
   },
   { flush: 'sync' }
);
onScopeDispose(() => {
   disposed = true;
   clearTimeout(timer);
   request?.abort();
});
</script>
<template>
   <aside class="task-workspace__list" aria-label="Проекты">
      <header class="task-workspace__list-header">
         <form
            class="task-workspace__search"
            role="search"
            @submit.prevent="find"
         >
            <input
               v-model="query"
               type="search"
               maxlength="200"
               placeholder="Найти проект"
               aria-label="Поиск проектов"
            /><button
               class="button button--secondary"
               type="submit"
               :disabled="loading"
            >
               <span>Найти</span>
            </button>
            <button
               v-if="canManage"
               class="button button--primary task-workspace__create"
               type="button"
               aria-label="Создать проект"
               @click="editor = true"
            >
               +
            </button>
         </form>
         <div
            v-if="managed"
            class="task-workspace__filters"
            aria-label="Фильтры проектов"
         >
            <button
               v-for="item in filters"
               :key="item.value"
               class="button task-workspace__filter"
               :class="{
                  'task-workspace__filter--active': filter === item.value,
               }"
               type="button"
               :aria-pressed="filter === item.value"
               @click="filter = item.value"
            >
               <span>{{ item.label }}</span>
            </button>
         </div>
         <label v-if="managed" class="workspace-project__archive-filter"
            ><input v-model="archived" type="checkbox" /> Показать архив</label
         >
      </header>
      <div class="task-workspace__conversations" :aria-busy="loading">
         <ContentPreloader
            :loading="loading"
            label="Загрузка проектов…"
            overlay
         />
         <p v-if="error" class="task-workspace__notice" role="alert">
            {{ error }}
            <button
               class="button button--secondary"
               type="button"
               @click="load"
            >
               <span>Повторить</span>
            </button>
         </p>
         <ul :inert="loading">
            <li v-for="project in rows" :key="project.id">
               <button
                  class="button task-workspace__conversation"
                  :class="{
                     'task-workspace__conversation--active':
                        selectedId === project.id,
                  }"
                  type="button"
                  :aria-pressed="selectedId === project.id"
                  @click="emit('select', project)"
               >
                  <span class="task-workspace__avatar" aria-hidden="true">{{
                     project.name.slice(0, 1)
                  }}</span><span class="task-workspace__preview"
                     ><span class="task-workspace__subject">{{
                        project.name
                     }}</span
                     ><span class="task-workspace__snippet"
                        >{{ project.archived_at ? 'Архив · ' : ''
                        }}{{
                           project.last_entry
                              ? `${project.last_entry.author_name ?? 'Участник'}: ${project.last_entry.kind === 'message' ? project.last_entry.body : eventDescription(project.last_entry)}`
                              : `Задач: ${project.task_count}`
                        }}</span
                     ></span
                  >
                  <span
                     v-if="project.unread_count"
                     class="task-workspace__badge"
                     :aria-label="`Непрочитанных записей: ${project.unread_count}`"
                     >{{
                        project.unread_count > 99 ? '99+' : project.unread_count
                     }}</span
                  >
                  <span
                     v-if="project.mention_count"
                     class="task-workspace__badge task-workspace__badge--mention"
                     :aria-label="`Непрочитанных упоминаний: ${project.mention_count}`"
                     >@</span
                  >
               </button>
            </li>
         </ul>
         <p
            v-if="!loading && !error && !rows.length"
            class="task-workspace__notice"
         >
            Проекты не найдены.
         </p>
      </div>
      <footer v-if="total > 10" class="task-workspace__pagination">
         <button
            class="button button--secondary"
            type="button"
            :disabled="loading || offset === 0"
            @click="offset -= 10"
         >
            <span>Предыдущая</span></button
         ><button
            class="button button--secondary"
            type="button"
            :disabled="loading || offset + 10 >= total"
            @click="offset += 10"
         >
            <span>Следующая</span>
         </button>
      </footer>
      <ProjectEditor v-model:visible="editor" @saved="saved" />
   </aside>
</template>
