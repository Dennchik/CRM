<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ListPagination from '@/core/ListPagination.vue';
import { useListQuery } from '@/core/useListQuery';
import type { TaskTemplate, TaskTemplateList } from '@/modules/tasks/types';
import {
   TASK_PRIORITY_LABELS,
   TASK_STATUS_LABELS,
} from '@/modules/tasks/types';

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
async function load() {
   const request = ++loadSequence;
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
         params,
      });
      if (request !== loadSequence) return;
      items.value = data.items;
      total.value = data.total;
      hasAppliedFilters.value = filtered;
   } catch (e) {
      if (request === loadSequence) error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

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
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица шаблонов задач, прокрутка по горизонтали"
            tabindex="0"
         >
            <table class="task-templates__table">
               <thead>
                  <tr>
                     <th>Название</th>
                     <th>Название задачи</th>
                     <th>Приоритет</th>
                     <th>Статус</th>
                     <th>Обновлён</th>
                     <th>Действия</th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="template in items" :key="template.id">
                     <td>
                        <RouterLink
                           class="task-templates__link"
                           :to="{
                              name: 'task-template-edit',
                              params: { id: template.id },
                           }"
                        >
                           {{ template.name }}
                        </RouterLink>
                     </td>
                     <td>{{ template.title }}</td>
                     <td>{{ TASK_PRIORITY_LABELS[template.priority] }}</td>
                     <td>{{ TASK_STATUS_LABELS[template.status] }}</td>
                     <td>
                        {{
                           new Date(template.updated_at).toLocaleDateString(
                              'ru-RU'
                           )
                        }}
                     </td>
                     <td>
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
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading && !error">
                     <td colspan="6">
                        <div class="workspace__empty" role="status">
                           <template v-if="hasAppliedFilters">
                              <span
                                 >Шаблоны не найдены. Измените условия или
                                 сбросьте фильтры.</span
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
                     </td>
                  </tr>
               </tbody>
            </table>
         </div>
         <ContentPreloader
            :loading="loading"
            overlay
            :label="
               items.length ? 'Обновляем данные…' : 'Загрузка шаблонов…'
            "
         />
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
