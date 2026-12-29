<script setup lang="ts">
import { computed, onMounted, shallowRef } from 'vue';

import { api } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import type { DealList } from '@/modules/deals/types';
import type { LeadList } from '@/modules/leads/types';
import type { Task, TaskList } from '@/modules/tasks/types';
import { useAuthStore } from '@/stores/auth';
import '@/scss/components/overview.scss';

const authStore = useAuthStore();
const loading = shallowRef(true);
const hasError = shallowRef(false);
const openDeals = shallowRef<number | null>(null);
const wonDeals = shallowRef<number | null>(null);
const lostDeals = shallowRef<number | null>(null);
const newLeads = shallowRef<number | null>(null);
const openTasks = shallowRef<number | null>(null);
const activeTasks = shallowRef<number | null>(null);
const upcomingTasks = shallowRef<Task[]>([]);

const dealStages = computed(() => [
   { label: 'В работе', count: openDeals.value, tone: 'open' },
   { label: 'Закрыты успешно', count: wonDeals.value, tone: 'won' },
   { label: 'Закрыты без сделки', count: lostDeals.value, tone: 'lost' },
]);
const largestDealStage = computed(() =>
   Math.max(1, ...dealStages.value.map((stage) => stage.count ?? 0))
);
const totalDeals = computed(() =>
   [openDeals.value, wonDeals.value, lostDeals.value].every(
      (count) => count !== null
   )
      ? (openDeals.value ?? 0) + (wonDeals.value ?? 0) + (lostDeals.value ?? 0)
      : null
);

function displayCount(count: number | null): string {
   return count === null ? (loading.value ? '…' : '—') : String(count);
}

function stageWidth(count: number | null): string {
   return `${((count ?? 0) / largestDealStage.value) * 100}%`;
}

function formatDueDate(value: string | null): string {
   if (!value) return '—';
   return new Intl.DateTimeFormat('ru-RU', {
      day: 'numeric',
      month: 'short',
   }).format(new Date(`${value}T00:00:00`));
}

async function loadOverview() {
   loading.value = true;
   hasError.value = false;

   const [
      openDealResult,
      wonDealResult,
      lostDealResult,
      leadResult,
      taskResult,
      activeTaskResult,
      upcomingTaskResult,
   ] = await Promise.allSettled([
      api.get<DealList>('/deals', { params: { status: 'open', limit: 1 } }),
      api.get<DealList>('/deals', { params: { status: 'won', limit: 1 } }),
      api.get<DealList>('/deals', { params: { status: 'lost', limit: 1 } }),
      api.get<LeadList>('/leads', { params: { status: 'new', limit: 1 } }),
      api.get<TaskList>('/tasks', {
         params: { status: 'open', limit: 1 },
      }),
      api.get<TaskList>('/tasks', {
         params: { status: 'in_progress', limit: 1 },
      }),
      api.get<TaskList>('/tasks', {
         params: new URLSearchParams([
            ['status', 'open'],
            ['status', 'in_progress'],
            ['sort_by', 'due_date'],
            ['order', 'asc'],
            ['limit', '5'],
         ]),
      }),
   ]);

   openDeals.value =
      openDealResult.status === 'fulfilled'
         ? openDealResult.value.data.total
         : null;
   wonDeals.value =
      wonDealResult.status === 'fulfilled'
         ? wonDealResult.value.data.total
         : null;
   lostDeals.value =
      lostDealResult.status === 'fulfilled'
         ? lostDealResult.value.data.total
         : null;
   newLeads.value =
      leadResult.status === 'fulfilled' ? leadResult.value.data.total : null;
   openTasks.value =
      taskResult.status === 'fulfilled' ? taskResult.value.data.total : null;
   activeTasks.value =
      activeTaskResult.status === 'fulfilled'
         ? activeTaskResult.value.data.total
         : null;
   upcomingTasks.value =
      upcomingTaskResult.status === 'fulfilled'
         ? upcomingTaskResult.value.data.items.filter(
              (task) => task.due_date !== null
           )
         : [];
   hasError.value = [
      openDealResult,
      wonDealResult,
      lostDealResult,
      leadResult,
      taskResult,
      activeTaskResult,
      upcomingTaskResult,
   ].some((result) => result.status === 'rejected');
   loading.value = false;
}

onMounted(() => void loadOverview());
</script>

<template>
   <section class="overview" aria-labelledby="overview-title">
      <header class="overview__hero">
         <div class="overview__hero-copy">
            <p class="overview__kicker">
               {{
                  authStore.currentMembership?.organization_name ??
                  'Ваша организация'
               }}
            </p>
            <h1 id="overview-title" class="overview__title">Обзор продаж</h1>
            <p class="overview__intro">
               Сделки, задачи и новые обращения на одном экране.
            </p>
            <RouterLink
               class="overview__create button button--primary"
               :to="{ name: 'deal-create' }"
            >
               <i class="icon icon-plus" aria-hidden="true" />
               <span>Новая сделка</span>
            </RouterLink>
         </div>
         <div class="overview__hero-stats" aria-label="Ключевые показатели">
            <div class="overview__hero-stat">
               <span class="overview__hero-label">Сделки в работе</span>
               <strong class="overview__hero-value">{{
                  displayCount(openDeals)
               }}</strong>
               <span class="overview__hero-detail"
                  >Требуют следующего шага</span
               >
            </div>
            <div class="overview__hero-stat">
               <span class="overview__hero-label">Закрыто успешно</span>
               <strong class="overview__hero-value">{{
                  displayCount(wonDeals)
               }}</strong>
               <span class="overview__hero-detail">Завершённые сделки</span>
            </div>
            <div class="overview__hero-stat">
               <span class="overview__hero-label">Новые лиды</span>
               <strong class="overview__hero-value">{{
                  displayCount(newLeads)
               }}</strong>
               <span class="overview__hero-detail">Ожидают обработки</span>
            </div>
         </div>
      </header>

      <div v-if="hasError" class="overview__notice" role="alert">
         <span
            >Часть данных не загрузилась. Показаны доступные показатели.</span
         >
         <button
            class="button button--primary"
            type="button"
            :disabled="loading"
            @click="loadOverview"
         >
            <span>Повторить</span>
         </button>
      </div>

      <div class="overview__metrics" aria-label="Показатели CRM">
         <RouterLink class="overview__metric" :to="{ name: 'leads' }">
            <span class="overview__metric-label">Новые лиды</span>
            <strong class="overview__metric-value">{{
               displayCount(newLeads)
            }}</strong>
            <span class="overview__metric-detail">Перейти к обращениям</span>
         </RouterLink>
         <RouterLink
            class="overview__metric overview__metric--urgent"
            :to="{ name: 'tasks' }"
         >
            <span class="overview__metric-label">Открытые задачи</span>
            <strong class="overview__metric-value">{{
               displayCount(openTasks)
            }}</strong>
            <span class="overview__metric-detail">Нужны действия</span>
         </RouterLink>
         <RouterLink class="overview__metric" :to="{ name: 'tasks' }">
            <span class="overview__metric-label">Задачи в работе</span>
            <strong class="overview__metric-value">{{
               displayCount(activeTasks)
            }}</strong>
            <span class="overview__metric-detail">Уже выполняются</span>
         </RouterLink>
         <RouterLink
            class="overview__metric overview__metric--success"
            :to="{ name: 'deals' }"
         >
            <span class="overview__metric-label">Всего сделок</span>
            <strong class="overview__metric-value">{{
               displayCount(totalDeals)
            }}</strong>
            <span class="overview__metric-detail">Во всех статусах</span>
         </RouterLink>
      </div>

      <div class="overview__details">
         <section
            class="overview__panel"
            aria-labelledby="overview-tasks-title"
         >
            <header class="overview__panel-header">
               <div>
                  <p class="overview__panel-kicker">На повестке</p>
                  <h2 id="overview-tasks-title" class="overview__panel-title">
                     Ближайшие задачи
                  </h2>
               </div>
               <RouterLink class="overview__panel-link" :to="{ name: 'tasks' }"
                  >Все задачи</RouterLink
               >
            </header>
            <div
               class="overview__panel-body"
               :class="{ 'overview__panel-body--loading': loading }"
               :aria-busy="loading"
            >
               <ul v-if="upcomingTasks.length" class="overview__task-list">
                  <li
                     v-for="task in upcomingTasks"
                     :key="task.id"
                     class="overview__task"
                  >
                     <div class="overview__task-copy">
                        <RouterLink
                           class="overview__task-title"
                           :to="{ name: 'task-edit', params: { id: task.id } }"
                        >
                           {{ task.title }}
                        </RouterLink>
                        <span class="overview__task-meta">{{
                           task.company_name ??
                           task.deal_title ??
                           'Без привязки'
                        }}</span>
                     </div>
                     <time
                        class="overview__task-date"
                        :datetime="task.due_date ?? undefined"
                     >
                        {{ formatDueDate(task.due_date) }}
                     </time>
                  </li>
               </ul>
               <p v-else-if="!loading" class="overview__empty">
                  Задач с назначенным сроком пока нет.
               </p>
               <ContentPreloader
                  :loading="loading"
                  overlay
                  label="Загрузка задач…"
               />
            </div>
         </section>

         <section
            class="overview__panel"
            aria-labelledby="overview-deals-title"
         >
            <header class="overview__panel-header">
               <div>
                  <p class="overview__panel-kicker">Продажи</p>
                  <h2 id="overview-deals-title" class="overview__panel-title">
                     Состояние сделок
                  </h2>
               </div>
               <RouterLink class="overview__panel-link" :to="{ name: 'deals' }"
                  >Все сделки</RouterLink
               >
            </header>
            <div
               class="overview__stage-list"
               aria-label="Количество сделок по статусам"
            >
               <div
                  v-for="stage in dealStages"
                  :key="stage.tone"
                  class="overview__stage"
               >
                  <span class="overview__stage-label">{{ stage.label }}</span>
                  <span class="overview__stage-track" aria-hidden="true">
                     <span
                        class="overview__stage-fill"
                        :class="`overview__stage-fill--${stage.tone}`"
                        :style="{ width: stageWidth(stage.count) }"
                     />
                  </span>
                  <strong class="overview__stage-count">{{
                     displayCount(stage.count)
                  }}</strong>
               </div>
            </div>
            <p class="overview__panel-note">
               Данные отражают текущие статусы сделок организации.
            </p>
         </section>
      </div>
   </section>
</template>
