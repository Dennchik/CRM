<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Lead, LeadList, LeadStatus } from '@/modules/leads/types';
import { LEAD_STATUS_LABELS, LEAD_STATUS_OPTIONS } from '@/modules/leads/types';

const router = useRouter();
const items = ref<Lead[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const includeArchived = ref(false);
const statusFilter = ref<LeadStatus | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(search.value || statusFilter.value || includeArchived.value);
   error.value = '';
   try {
      const { data } = await api.get<LeadList>('/leads', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            status: statusFilter.value || undefined,
            sort_by: 'created_at',
            order: 'desc',
            include_archived: includeArchived.value,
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

const { sync } = useListQuery(offset, limit, () => ({ search: search.value, status: statusFilter.value }), (query) => { search.value = query.search ?? ''; statusFilter.value = (query.status as LeadStatus) || null; }, load);

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   void load();
}

function resetFilters() {
   search.value = "";
   statusFilter.value = null;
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

async function remove(lead: Lead) {
   if (!await confirmAction(`Удалить лид «${lead.title}»?`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
   try {
      await api.delete(`/leads/${lead.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="leads">
      <header class="leads__header">
         <h1 class="leads__title">Лиды</h1>
         <button class="button button--primary" type="button" @click="toggleArchived">{{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}</button>
         <button class="button button--primary" type="button" @click="router.push({ name: 'lead-create' })"><span>Создать лид</span></button>
      </header>
      <form class="leads__filters" @submit.prevent="applyFilters">
         <InputText v-model="search" aria-label="Поиск лидов по названию" placeholder="Поиск по названию" fluid />
         <CustomSelect
            v-model="statusFilter"
            accessible-label="Фильтр лидов по статусу"
            :options="LEAD_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <button class="button button--primary" type="submit"><span>Найти</span></button>
      </form>
      <p v-if="error" role="alert" class="leads__error">{{ error }}</p>
      <button class="button button--primary" v-if="error" type="button" @click="load"><span>Повторить загрузку</span></button>
      <p v-if="error && items.length" role="status">Показаны предыдущие результаты.</p>
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица лидов, прокрутка по горизонтали"
            tabindex="0"
         >
            <table class="leads__table">
               <thead>
                  <tr>
                     <th>Название</th>
                     <th>Статус</th>
                     <th>Компания</th>
                     <th>Контакт</th>
                     <th>Источник</th>
                     <th>Действия</th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="lead in items" :key="lead.id">
                     <td>
                        <RouterLink
                           class="leads__link"
                           :to="{ name: 'lead-edit', params: { id: lead.id } }"
                        >
                           {{ lead.title }}
                        <small v-if="lead.archived_at">В архиве</small>
                        </RouterLink>
                     </td>
                     <td>
                        <span class="leads__status" :class="`leads__status--${lead.status}`">
                           {{ LEAD_STATUS_LABELS[lead.status] }}
                        </span>
                     </td>
                     <td>{{ lead.company_name ?? '—' }}</td>
                     <td>{{ lead.contact_name ?? '—' }}</td>
                     <td>{{ lead.source ?? '—' }}</td>
                     <td>
                        <div class="leads__actions">
                           <button class="button button--primary" type="button" :aria-label="`Удалить лид ${lead.title}`" @click="remove(lead)"><span>Удалить</span></button>
                        </div>
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading && !error">
                     <td colspan="6">
                        <div class="workspace__empty" role="status">
                           <template v-if="hasAppliedFilters">
                              <span>Лиды не найдены. Измените условия или сбросьте фильтры.</span>
                              <button type="button" class="button button--primary workspace__empty-action" @click="resetFilters"><span>Сбросить фильтры</span></button>
                           </template>
                           <template v-else>
                              <span>Лидов пока нет.</span>
                              <RouterLink class="workspace__empty-action" :to="{ name: 'lead-create' }">Создать лид</RouterLink>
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
            :label="items.length ? 'Обновляем данные…' : 'Загрузка лидов…'"
         />
      </div>
      <footer class="leads__pagination">
         <button class="button button--primary" type="button" :disabled="loading || offset === 0" @click="prev"><span>Назад</span></button>
         <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
         <button class="button button--primary" type="button" :disabled="loading || offset + limit >= total" @click="next"><span>Вперёд</span></button>
      </footer>
   </section>
</template>
