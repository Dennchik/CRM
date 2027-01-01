<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import ContentPreloader from '@/core/ContentPreloader.vue';

import type { WorkspaceProject } from '../workspace';
const props = defineProps<{ active: boolean; selectedId: string }>();
const emit = defineEmits<{ select: [project: WorkspaceProject] }>();
const auth = useAuthStore();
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
async function load() {
   request?.abort();
   if (!scope.value) return;
   const controller = new AbortController();
   request = controller;
   const key = scope.value;
   loading.value = true;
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
   }
}
watch(
   scope,
   () => {
      request?.abort();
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
   () => [scope.value, search.value, offset.value],
   () => {
      void load();
   },
   { immediate: true }
);
function find() {
   offset.value = 0;
   search.value = query.value.trim();
}
onScopeDispose(() => request?.abort());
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
         </form>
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
                  }}</span
                  ><span class="task-workspace__preview"
                     ><span class="task-workspace__subject">{{
                        project.name
                     }}</span
                     ><span class="task-workspace__snippet"
                        >Задач: {{ project.task_count }}</span
                     ></span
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
   </aside>
</template>
