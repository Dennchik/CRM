<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';

import { api, extractApiError } from '@/core/api';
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
const confirmId = ref<string | null>(null);

async function load() {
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
      items.value = data.items;
      hasAppliedFilters.value = filtered;
      total.value = data.total;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

onMounted(load);

function resetFilters() {
   search.value = "";
   statusFilter.value = null;
   priorityFilter.value = null;
   applyFilters();
}

function applyFilters() {
   offset.value = 0;
   load();
}

function prev() {
   offset.value = Math.max(0, offset.value - limit);
   load();
}

function next() {
   if (offset.value + limit < total.value) {
      offset.value += limit;
      load();
   }
}

async function remove(task: Task) {
   if (confirmId.value !== task.id) {
      confirmId.value = task.id;
      return;
   }
   confirmId.value = null;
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
         <Button label="Создать задачу" @click="router.push({ name: 'task-create' })" />
      </header>
      <form class="tasks__filters" @submit.prevent="applyFilters">
         <InputText v-model="search" aria-label="Поиск задач по названию" placeholder="Поиск по названию" fluid />
         <Select
            v-model="statusFilter"
            aria-label="Фильтр задач по статусу"
            :options="TASK_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Select
            v-model="priorityFilter"
            aria-label="Фильтр задач по приоритету"
            :options="TASK_PRIORITY_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Любой приоритет"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Button type="submit" label="Найти" severity="secondary" />
      </form>
      <p v-if="error" class="tasks__error">{{ error }}</p>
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
                        <Button
                           :label="confirmId === task.id ? 'Подтвердить' : 'Удалить'"
                           severity="danger"
                           text
                           @click="remove(task)"
                        />
                        <span v-if="confirmId === task.id" class="tasks__confirm">
                           Точно удалить?
                        </span>
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="7">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Задачи не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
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
         <Button label="Назад" severity="secondary" text :disabled="offset === 0" @click="prev" />
         <span>
            {{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}
         </span>
         <Button
            label="Вперёд"
            severity="secondary"
            text
            :disabled="offset + limit >= total"
            @click="next"
         />
      </footer>
   </section>
</template>
