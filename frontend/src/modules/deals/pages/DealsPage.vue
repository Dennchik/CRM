<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Deal, DealList, DealStatus } from '@/modules/deals/types';
import {
   DEAL_STATUS_LABELS,
   DEAL_STATUS_OPTIONS,
   displayStageName,
   formatDealAmount,
} from '@/modules/deals/types';

const router = useRouter();
const items = ref<Deal[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const includeArchived = ref(false);
const statusFilter = ref<DealStatus | null>(null);
const pipelineFilter = ref<string | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(
      search.value || statusFilter.value || pipelineFilter.value || includeArchived.value
   );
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
            include_archived: includeArchived.value,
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

const { sync } = useListQuery(
   offset,
   limit,
   () => ({
      search: search.value,
      status: statusFilter.value,
      pipeline: pipelineFilter.value,
   }),
   (query) => {
      search.value = query.search ?? '';
      statusFilter.value = (query.status as DealStatus) || null;
      pipelineFilter.value = (query.pipeline as string) || null;
   },
   load
);

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   void load();
}

function resetFilters() {
   search.value = '';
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
   if (
      !(await confirmAction(`Удалить сделку «${deal.title}»?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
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
         <button class="button button--primary" type="button" @click="toggleArchived">{{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}</button>
         <button
            class="button button--primary"
            type="button"
            @click="router.push({ name: 'deal-create' })"
         >
            <span>Создать сделку</span>
         </button>
      </header>
      <form class="deals__filters" @submit.prevent="applyFilters">
         <InputText
            v-model="search"
            aria-label="Поиск сделок по названию"
            placeholder="Поиск по названию"
            fluid
         />
         <EntitySelect
            v-model="pipelineFilter"
            endpoint="/pipelines"
            label-field="name"
            sort-by="name"
            accessible-label="Фильтр сделок по воронке"
            placeholder="Все воронки"
            show-clear
            @update:model-value="applyFilters"
         />
         <CustomSelect
            v-model="statusFilter"
            accessible-label="Фильтр сделок по статусу"
            :options="DEAL_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <button class="button button--primary" type="submit">
            <span>Найти</span>
         </button>
      </form>
      <p v-if="error" role="alert" class="deals__error">{{ error }}</p>
      <button
         class="button button--primary"
         v-if="error"
         type="button"
         @click="load"
      >
         <span>Повторить загрузку</span>
      </button>
      <p v-if="error && items.length">Показаны предыдущие результаты.</p>
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица сделок, прокрутка по горизонтали"
            tabindex="0"
         >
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
                        <small v-if="deal.archived_at">В архиве</small>
                        </RouterLink>
                     </td>
                     <td>{{ displayStageName(deal.stage_name) ?? '—' }}</td>
                     <td>{{ deal.pipeline_name ?? '—' }}</td>
                     <td>
                        <span
                           class="deals__status"
                           :class="`deals__status--${deal.status}`"
                        >
                           {{ DEAL_STATUS_LABELS[deal.status] }}
                        </span>
                     </td>
                     <td>{{ formatDealAmount(deal.amount) }}</td>
                     <td>{{ deal.company_name ?? '—' }}</td>
                     <td>{{ deal.owner_name ?? '—' }}</td>
                     <td>
                        <div class="deals__actions">
                           <button
                              class="button button--primary"
                              type="button"
                              :aria-label="`Удалить сделку ${deal.title}`"
                              @click="remove(deal)"
                           >
                              <span>Удалить</span>
                           </button>
                        </div>
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading && !error">
                     <td colspan="8">
                        <div class="workspace__empty" role="status">
                           <template v-if="hasAppliedFilters">
                              <span
                                 >Сделки не найдены. Измените условия или сбросьте
                                 фильтры.</span
                              >
                              <button
                                 type="button"
                                 class="button button--primary workspace__empty-action"
                                 @click="resetFilters"
                              >
                                 <span>Сбросить фильтры</span>
                              </button>
                           </template>
                           <template v-else>
                              <span>Сделок пока нет.</span>
                              <RouterLink
                                 class="workspace__empty-action"
                                 :to="{ name: 'deal-create' }"
                                 >Создать сделку
                              </RouterLink>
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
            :label="items.length ? 'Обновляем данные…' : 'Загрузка сделок…'"
         />
      </div>
      <footer class="deals__pagination">
         <button
            class="button button--primary"
            type="button"
            :disabled="loading || offset === 0"
            @click="prev"
         >
            <span>Назад</span>
         </button>
         <span>
            {{ total ? offset + 1 : 0 }}–{{
               Math.min(offset + limit, total)
            }}
            из {{ total }}
         </span>
         <button
            class="button button--primary"
            type="button"
            :disabled="loading || offset + limit >= total"
            @click="next"
         >
            <span>Вперёд</span>
         </button>
      </footer>
   </section>
</template>
