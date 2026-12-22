<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import { useListQuery } from '@/core/useListQuery';
import type {
   Task,
   TaskList,
   TaskPriority,
   TaskStatus,
} from '@/modules/tasks/types';
import {
   TASK_PRIORITY_LABELS,
   TASK_PRIORITY_OPTIONS,
   TASK_STATUS_LABELS,
   TASK_STATUS_OPTIONS,
} from '@/modules/tasks/types';

const router = useRouter();
const items = ref<Task[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const statusFilter = ref<TaskStatus | null>(null);
const priorityFilter = ref<TaskPriority | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(search.value || statusFilter.value || priorityFilter.value);
   error.value = '';
   try {
      const { data } = await api.get<TaskList>('/tasks', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            status: statusFilter.value || undefined,
            priority: priorityFilter.value || undefined,
            sort_by: 'created_at',
            order: 'desc',
         },
      });
      if (request !== loadSequence) return;
      items.value = data.items;
      hasAppliedFilters.value = filtered;
      total.value = data.total;
   } catch (e) {
      if (request === loadSequence) error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

const { sync } = useListQuery(offset, limit, () => ({ search: search.value, status: statusFilter.value, priority: priorityFilter.value }), (query) => { search.value = query.search ?? ''; statusFilter.value = (query.status as TaskStatus) || null; priorityFilter.value = (query.priority as TaskPriority) || null; }, load);

function resetFilters() {
   search.value = "";
   statusFilter.value = null;
   priorityFilter.value = null;
   applyFilters();
}

function applyFilters() {
   offset.value = 0;
   sync();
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

async function remove(task: Task) {
   if (!await confirmAction(`Удалить задачу «${task.title}»?`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
   try {
      await api.delete(`/tasks/${task.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="tasks">
      <header class="tasks__header">
         <h1 class="tasks__title">Задачи</h1>
         <button class="button button--primary" type="button" @click="router.push({ name: 'task-create' })"><span>Создать задачу</span></button>
      </header>
      <form class="tasks__filters" @submit.prevent="applyFilters">
         <InputText v-model="search" aria-label="Поиск задач по названию" placeholder="Поиск по названию" fluid />
         <CustomSelect
            v-model="statusFilter"
            accessible-label="Фильтр задач по статусу"
            :options="TASK_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <CustomSelect
            v-model="priorityFilter"
            accessible-label="Фильтр задач по приоритету"
            :options="TASK_PRIORITY_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Любой приоритет"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <button class="button button--primary" type="submit"><span>Найти</span></button>
      </form>
      <p v-if="error" role="alert" class="tasks__error">{{ error }}</p>
      <button class="button button--primary" v-if="error" type="button" @click="load"><span>Повторить загрузку</span></button>
      <p v-if="loading" role="status">Загрузка… <span v-if="items.length">Пока показаны предыдущие результаты.</span></p>
      <p v-else-if="error && items.length">Показаны предыдущие результаты.</p>
      <div class="workspace__table-scroll" role="region" aria-label="Таблица задач, прокрутка по горизонтали" tabindex="0">
         <table class="tasks__table">
            <thead>
               <tr>
                  <th>Название</th>
                  <th>Статус</th>
                  <th>Приоритет</th>
                  <th>Срок</th>
                  <th>Исполнитель</th>
                  <th>Сделка</th>
                  <th>Действия</th>
               </tr>
            </thead>
            <tbody>
               <tr v-for="task in items" :key="task.id">
                  <td>
                     <RouterLink
                        class="tasks__link"
                        :to="{ name: 'task-edit', params: { id: task.id } }"
                     >
                        {{ task.title }}
                     </RouterLink>
                  </td>
                  <td>
                     <span class="tasks__status" :class="`tasks__status--${task.status}`">
                        {{ TASK_STATUS_LABELS[task.status] }}
                     </span>
                  </td>
                  <td>
                     <span class="tasks__priority" :class="`tasks__priority--${task.priority}`">
                        {{ TASK_PRIORITY_LABELS[task.priority] }}
                     </span>
                  </td>
                  <td>{{ task.due_date ?? '—' }}</td>
                  <td>{{ task.owner_name ?? '—' }}</td>
                  <td>{{ task.deal_title ?? '—' }}</td>
                  <td>
                     <div class="tasks__actions">
                        <button class="button button--primary" type="button" :aria-label="`Удалить задачу ${task.title}`" @click="remove(task)"><span>Удалить</span></button>
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="7">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Задачи не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="button button--primary workspace__empty-action" @click="resetFilters"><span>Сбросить фильтры</span></button>
                        </template>
                        <template v-else>
                           <span>Задач пока нет.</span>
                           <RouterLink class="workspace__empty-action" :to="{ name: 'task-create' }">Создать задачу</RouterLink>
                        </template>
                     </div>
                  </td>
               </tr>
            </tbody>
         </table>
      </div>
      <footer class="tasks__pagination">
         <button class="button button--primary" type="button" :disabled="loading || offset === 0" @click="prev"><span>Назад</span></button>
         <span>
            {{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}
         </span>
         <button class="button button--primary" type="button" :disabled="loading || offset + limit >= total" @click="next"><span>Вперёд</span></button>
      </footer>
   </section>
</template>
