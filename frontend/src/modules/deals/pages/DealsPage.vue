<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';

import { api, extractApiError } from '@/core/api';
import EntitySelect from '@/core/EntitySelect.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Deal, DealList, DealStatus } from '@/modules/deals/types';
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
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(search.value || statusFilter.value || pipelineFilter.value);
   error.value = '';
   try {
      const dealsResponse = await api.get<DealList>('/deals', {
            params: {
               limit,
               offset: offset.value,
               search: search.value || undefined,
               status: statusFilter.value || undefined,
               pipeline_id: pipelineFilter.value || undefined,
               sort_by: 'created_at',
               order: 'desc',
            },
         });
      if (request !== loadSequence) return;
      items.value = dealsResponse.data.items;
      hasAppliedFilters.value = filtered;
      total.value = dealsResponse.data.total;
   } catch (e) {
      if (request === loadSequence) error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

const { sync } = useListQuery(offset, limit, () => ({ search: search.value, status: statusFilter.value, pipeline: pipelineFilter.value }), (query) => { search.value = query.search ?? ''; statusFilter.value = (query.status as DealStatus) || null; pipelineFilter.value = (query.pipeline as string) || null; }, load);

function resetFilters() {
   search.value = "";
   statusFilter.value = null;
   pipelineFilter.value = null;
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

async function remove(deal: Deal) {
   if (!window.confirm(`Удалить сделку «${deal.title}»?`)) return;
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
         <EntitySelect v-model="pipelineFilter" endpoint="/pipelines" label-field="name" sort-by="name" aria-label="Фильтр сделок по воронке" placeholder="Все воронки" show-clear @update:model-value="applyFilters" />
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
      <p v-if="error" role="alert" class="deals__error">{{ error }}</p>
      <Button v-if="error" type="button" label="Повторить загрузку" @click="load" />
      <p v-if="loading" role="status">Загрузка… <span v-if="items.length">Пока показаны предыдущие результаты.</span></p>
      <p v-else-if="error && items.length">Показаны предыдущие результаты.</p>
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
                           label="Удалить"
                           :aria-label="`Удалить сделку ${deal.title}`"
                           severity="danger"
                           text
                           @click="remove(deal)"
                        />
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
         <Button label="Назад" severity="secondary" text :disabled="loading || offset === 0" @click="prev" />
         <span>
            {{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}
         </span>
         <Button
            label="Вперёд"
            severity="secondary"
            text
            :disabled="loading || offset + limit >= total"
            @click="next"
         />
      </footer>
   </section>
</template>
