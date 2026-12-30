<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import DataTable from '@/components/DataTable.vue';
import type { DataTableColumn } from '@/components/data-table.types';
import { useAuthStore } from '@/stores/auth';
import ListPagination from '@/core/ListPagination.vue';
import { useListQuery } from '@/core/useListQuery';
import type { TaskTemplate, TaskTemplateList } from '@/modules/tasks/types';
import {
   TASK_PRIORITY_LABELS,
   TASK_STATUS_LABELS,
} from '@/modules/tasks/types';

const TABLE_COLUMNS: DataTableColumn[] = [
   { key: 'name', label: 'Название' },
   { key: 'title', label: 'Название задачи' },
   { key: 'priority', label: 'Приоритет' },
   { key: 'status', label: 'Статус' },
   { key: 'updated_at', label: 'Обновлён' },
   { key: 'actions', label: 'Действия' },
];
const auth = useAuthStore();
const tableStorageKey = computed(
   () =>
      `tasks:TaskTemplatesPage:${auth.user?.id ?? 'guest'}:${auth.tenantId ?? 'no-tenant'}`
);
const rowKey = (template: TaskTemplate) => template.id;

const router = useRouter();
const items = ref<TaskTemplate[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
let loadController: AbortController | undefined;
async function load() {
   loadController?.abort();
   const request = ++loadSequence;
   const tenantId = auth.tenantId;
   if (!tenantId) {
      items.value = [];
      total.value = 0;
      loading.value = false;
      return;
   }
   const controller = new AbortController();
   loadController = controller;
   loading.value = true;
   const filtered = Boolean(search.value.trim());
   error.value = '';
   try {
      const params: Record<string, string | number> = {
         limit,
         offset: offset.value,
         sort_by: 'name',
         order: 'asc',
      };
      if (search.value.trim()) params.search = search.value.trim();
      const { data } = await api.get<TaskTemplateList>('/task-templates', {
         signal: controller.signal,
         headers: { 'X-Tenant-ID': tenantId },
         params,
      });
      if (request !== loadSequence || controller.signal.aborted) return;
      items.value = data.items;
      total.value = data.total;
      hasAppliedFilters.value = filtered;
   } catch (e) {
      if (request === loadSequence && !controller.signal.aborted)
         error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

watch(
   () => auth.tenantId,
   () => {
      items.value = [];
      total.value = 0;
      offset.value = 0;
      void load();
   },
   { flush: 'sync' }
);
onBeforeUnmount(() => {
   loadSequence += 1;
   loadController?.abort();
});

const { sync } = useListQuery(
   offset,
   limit,
   () => ({ search: search.value }),
   (query) => {
      search.value = query.search ?? '';
   },
   load
);

function applySearch() {
   offset.value = 0;
   sync();
}

function resetFilters() {
   search.value = '';
   applySearch();
}

function prev() {
   offset.value = Math.max(0, offset.value - limit);
   sync();
}

function next() {
   if (offset.value + limit < total.value) {
      offset.value += limit;
      sync();
   }
}

function createTask(template: TaskTemplate) {
   void router.push({ name: 'task-create', query: { template: template.id } });
}

async function remove(template: TaskTemplate) {
   if (
      !(await confirmAction(`Удалить шаблон «${template.name}»?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
   try {
      await api.delete(`/task-templates/${template.id}`);
      if (items.value.length === 1 && offset.value > 0) {
         offset.value = Math.max(0, offset.value - limit);
         sync();
      } else {
         await load();
      }
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="task-templates">
      <header class="task-templates__header">
         <h1 class="task-templates__title">Шаблоны задач</h1>
         <button
            class="button button--primary"
            type="button"
            @click="router.push({ name: 'task-template-create' })"
         >
            <span>Создать шаблон</span>
         </button>
      </header>
      <form class="task-templates__search" @submit.prevent="applySearch">
         <InputText
            v-model="search"
            aria-label="Поиск шаблонов по названию"
            placeholder="Поиск по названию"
            fluid
         />
         <button class="button button--primary" type="submit">
            <span>Найти</span>
         </button>
      </form>
      <p v-if="error" role="alert" class="task-templates__error">{{ error }}</p>
      <button
         v-if="error"
         class="button button--primary"
         type="button"
         @click="load"
      >
         <span>Повторить загрузку</span>
      </button>
      <p v-if="error && items.length" role="status">
         Показаны предыдущие результаты.
      </p>
      <div class="workspace__data" :aria-busy="loading">
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица шаблонов задач, прокрутка по горизонтали"
            tabindex="0"
         >
            <DataTable
               :rows="items"
               :columns="TABLE_COLUMNS"
               :row-key="rowKey"
               :loading="loading"
               :storage-key="tableStorageKey"
               :settings-open="false"
               settings-title="Настройка списка «Шаблоны задач»"
               table-label="Шаблоны задач"
               table-class="task-templates__table"
               :empty="!items.length && !loading && !error"
            >
               <template #cell-name="{ row: template }">
                  <RouterLink
                     class="task-templates__link"
                     :to="{
                        name: 'task-template-edit',
                        params: { id: template.id },
                     }"
                  >
                     {{ template.name }}
                  </RouterLink>
               </template>
               <template #cell-title="{ row: template }">{{
                  template.title
               }}</template>
               <template #cell-priority="{ row: template }">{{
                  TASK_PRIORITY_LABELS[template.priority]
               }}</template>
               <template #cell-status="{ row: template }">{{
                  TASK_STATUS_LABELS[template.status]
               }}</template>
               <template #cell-updated_at="{ row: template }">
                  {{
                     new Date(template.updated_at).toLocaleDateString('ru-RU')
                  }}
               </template>
               <template #cell-actions="{ row: template }">
                  <div class="task-templates__actions">
                     <button
                        class="button button--primary"
                        type="button"
                        @click="createTask(template)"
                     >
                        <span>Создать задачу</span>
                     </button>
                     <button
                        class="button button--danger"
                        type="button"
                        :aria-label="`Удалить шаблон ${template.name}`"
                        @click="remove(template)"
                     >
                        <span>Удалить</span>
                     </button>
                  </div>
               </template>
               <template #empty>
                  <div class="workspace__empty" role="status">
                     <template v-if="hasAppliedFilters">
                        <span
                           >Шаблоны не найдены. Измените условия или сбросьте
                           фильтры.</span
                        >
                        <button
                           type="button"
                           class="button button--primary"
                           @click="resetFilters"
                        >
                           <span>Сбросить фильтры</span>
                        </button>
                     </template>
                     <template v-else>
                        <span>Шаблонов пока нет.</span>
                        <RouterLink
                           class="workspace__empty-action"
                           :to="{ name: 'task-template-create' }"
                           >Создать шаблон</RouterLink
                        >
                     </template>
                  </div>
               </template>
            </DataTable>
         </div>
      </div>
      <ListPagination
         class="task-templates__pagination"
         :offset="offset"
         :limit="limit"
         :total="total"
         :loading="loading"
         @prev="prev"
         @next="next"
      />
   </section>
</template>
