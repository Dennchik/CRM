<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';

import { api, extractApiError } from '@/core/api';
import type { Lead, LeadList, LeadStatus } from '@/modules/leads/types';
import { LEAD_STATUS_LABELS, LEAD_STATUS_OPTIONS } from '@/modules/leads/types';

const router = useRouter();
const items = ref<Lead[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const statusFilter = ref<LeadStatus | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);
const confirmId = ref<string | null>(null);

async function load() {
   loading.value = true;
   const filtered = Boolean(search.value || statusFilter.value);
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

async function remove(lead: Lead) {
   if (confirmId.value !== lead.id) {
      confirmId.value = lead.id;
      return;
   }
   confirmId.value = null;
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
         <Button label="Создать лид" @click="router.push({ name: 'lead-create' })" />
      </header>
      <form class="leads__filters" @submit.prevent="applyFilters">
         <InputText v-model="search" aria-label="Поиск лидов по названию" placeholder="Поиск по названию" fluid />
         <Select
            v-model="statusFilter"
            aria-label="Фильтр лидов по статусу"
            :options="LEAD_STATUS_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все статусы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Button type="submit" label="Найти" severity="secondary" />
      </form>
      <p v-if="error" class="leads__error">{{ error }}</p>
      <div class="workspace__table-scroll" role="region" aria-label="Таблица лидов, прокрутка по горизонтали" tabindex="0">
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
                        <Button
                           :label="confirmId === lead.id ? 'Подтвердить' : 'Удалить'"
                           severity="danger"
                           text
                           @click="remove(lead)"
                        />
                        <span v-if="confirmId === lead.id" class="leads__confirm">
                           Точно удалить?
                        </span>
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="6">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Лиды не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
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
      <footer class="leads__pagination">
         <Button label="Назад" severity="secondary" text :disabled="offset === 0" @click="prev" />
         <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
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
