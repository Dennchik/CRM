<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';

import { api, extractApiError } from '@/core/api';
import type { Deal, DealList, DealStatus, Pipeline, PipelineList } from '@/modules/deals/types';
import {
   DEAL_STATUS_LABELS,
   DEAL_STATUS_OPTIONS,
   formatDealAmount,
} from '@/modules/deals/types';

const router = useRouter();
const items = ref<Deal[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const statusFilter = ref<DealStatus | null>(null);
const pipelineFilter = ref<string | null>(null);
const pipelines = ref<Pipeline[]>([]);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);
const confirmId = ref<string | null>(null);

async function load() {
   loading.value = true;
   const filtered = Boolean(search.value || statusFilter.value || pipelineFilter.value);
   error.value = '';
   try {
      const [dealsResponse, pipelinesResponse] = await Promise.all([
         api.get<DealList>('/deals', {
            params: {
               limit,
               offset: offset.value,
               search: search.value || undefined,
               status: statusFilter.value || undefined,
               pipeline_id: pipelineFilter.value || undefined,
               sort_by: 'created_at',
               order: 'desc',
            },
         }),
         api.get<PipelineList>('/pipelines', { params: { limit: 200, sort_by: 'name', order: 'asc' } }),
      ]);
      items.value = dealsResponse.data.items;
      hasAppliedFilters.value = filtered;
      total.value = dealsResponse.data.total;
      pipelines.value = pipelinesResponse.data.items;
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
   pipelineFilter.value = null;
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

async function remove(deal: Deal) {
   if (confirmId.value !== deal.id) {
      confirmId.value = deal.id;
      return;
   }
   confirmId.value = null;
   try {
      await api.delete(`/deals/${deal.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="deals">
      <header class="deals__header">
         <h1 class="deals__title">Сделки</h1>
         <Button label="Создать сделку" @click="router.push({ name: 'deal-create' })" />
      </header>
      <form class="deals__filters" @submit.prevent="applyFilters">
         <InputText v-model="search" aria-label="Поиск сделок по названию" placeholder="Поиск по названию" fluid />
         <Select
            v-model="pipelineFilter"
            aria-label="Фильтр сделок по воронке"
            :options="pipelines"
            option-label="name"
            option-value="id"
            placeholder="Все воронки"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Select
            v-model="statusFilter"
            aria-label="Фильтр сделок по статусу"
            :options="DEAL_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Button type="submit" label="Найти" severity="secondary" />
      </form>
      <p v-if="error" class="deals__error">{{ error }}</p>
      <div class="workspace__table-scroll" role="region" aria-label="Таблица сделок, прокрутка по горизонтали" tabindex="0">
         <table class="deals__table">
            <thead>
               <tr>
                  <th>Название</th>
                  <th>Этап</th>
                  <th>Воронка</th>
                  <th>Статус</th>
                  <th>Сумма</th>
                  <th>Компания</th>
                  <th>Ответственный</th>
                  <th>Действия</th>
               </tr>
            </thead>
            <tbody>
               <tr v-for="deal in items" :key="deal.id">
                  <td>
                     <RouterLink
                        class="deals__link"
                        :to="{ name: 'deal-edit', params: { id: deal.id } }"
                     >
                        {{ deal.title }}
                     </RouterLink>
                  </td>
                  <td>{{ deal.stage_name ?? '—' }}</td>
                  <td>{{ deal.pipeline_name ?? '—' }}</td>
                  <td>
                     <span class="deals__status" :class="`deals__status--${deal.status}`">
                        {{ DEAL_STATUS_LABELS[deal.status] }}
                     </span>
                  </td>
                  <td>{{ formatDealAmount(deal.amount) }}</td>
                  <td>{{ deal.company_name ?? '—' }}</td>
                  <td>{{ deal.owner_name ?? '—' }}</td>
                  <td>
                     <div class="deals__actions">
                        <Button
                           :label="confirmId === deal.id ? 'Подтвердить' : 'Удалить'"
                           severity="danger"
                           text
                           @click="remove(deal)"
                        />
                        <span v-if="confirmId === deal.id" class="deals__confirm">
                           Точно удалить?
                        </span>
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="8">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Сделки не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
                        </template>
                        <template v-else>
                           <span>Сделок пока нет.</span>
                           <RouterLink class="workspace__empty-action" :to="{ name: 'deal-create' }">Создать сделку</RouterLink>
                        </template>
                     </div>
                  </td>
               </tr>
            </tbody>
         </table>
      </div>
      <footer class="deals__pagination">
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
