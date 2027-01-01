<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import DataTable from '@/components/DataTable.vue';
import SavedListViews from '@/components/SavedListViews.vue';
import type { DataTableColumn } from '@/components/data-table.types';
import { useAuthStore } from '@/stores/auth';
import ListPagination from '@/core/ListPagination.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Company, CompanyList } from '@/modules/companies/types';

const TABLE_COLUMNS: DataTableColumn[] = [
   { key: 'name', label: 'Название' },
   { key: 'phone', label: 'Телефон' },
   { key: 'email', label: 'Email' },
   { key: 'updated_at', label: 'Обновлена' },
   { key: 'actions', label: 'Действия' },
];
const auth = useAuthStore();
const tableStorageKey = computed(
   () =>
      `companies:CompaniesPage:${auth.user?.id ?? 'guest'}:${auth.tenantId ?? 'no-tenant'}`
);
const rowKey = (company: Company) => company.id;

const router = useRouter();
const items = ref<Company[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const includeArchived = ref(false);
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
   const filtered = Boolean(search.value || includeArchived.value);
   error.value = '';
   try {
      const { data } = await api.get<CompanyList>('/companies', {
         signal: controller.signal,
         headers: { 'X-Tenant-ID': tenantId },
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            sort_by: 'name',
            order: 'asc',
            include_archived: includeArchived.value,
         },
      });
      if (request !== loadSequence || controller.signal.aborted) return;
      items.value = data.items;
      hasAppliedFilters.value = filtered;
      total.value = data.total;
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
   () => ({
      search: search.value,
      archived: includeArchived.value ? 'true' : null,
   }),
   (query) => {
      search.value = query.search ?? '';
      includeArchived.value = query.archived === 'true';
   },
   load
);

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   sync();
}

function resetFilters() {
   search.value = '';
   applySearch();
}

function applySearch() {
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

async function remove(company: Company) {
   if (
      !(await confirmAction(`Удалить компанию «${company.name}»?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
   try {
      await api.delete(`/companies/${company.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="companies">
      <header class="companies__header">
         <h1 class="companies__title">Компании</h1>
         <button
            class="button button--primary"
            type="button"
            @click="toggleArchived"
         >
            {{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}
         </button>
         <button
            class="button button--primary"
            type="button"
            @click="router.push({ name: 'company-create' })"
         >
            <span>Создать компанию</span>
         </button>
      </header>
      <form class="companies__search" @submit.prevent="applySearch">
         <InputText
            v-model="search"
            aria-label="Поиск компаний по названию"
            placeholder="Поиск по названию"
            fluid
         />
         <button class="button button--primary" type="submit">
            <span>Найти</span>
         </button>
      </form>
      <p v-if="error" role="alert" class="companies__error">{{ error }}</p>
      <button
         class="button button--primary"
         v-if="error"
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
            aria-label="Таблица компаний, прокрутка по горизонтали"
            tabindex="0"
         >
            <DataTable
               :rows="items"
               :columns="TABLE_COLUMNS"
               :row-key="rowKey"
               :loading="loading"
               :storage-key="tableStorageKey"
               :settings-open="false"
               settings-title="Настройка списка «Компании»"
               table-label="Компании"
               table-class="companies__table"
               :empty="!items.length && !loading && !error"
            >
               <template #toolbar="{ columns, applyColumns }">
                  <SavedListViews
                     resource="companies"
                     :columns="columns"
                     :apply-columns="applyColumns"
                  />
               </template>
               <template #cell-name="{ row: company }">
                  <RouterLink
                     class="companies__link"
                     :to="{
                        name: 'company-edit',
                        params: { id: company.id },
                     }"
                  >
                     {{ company.name }}
                     <small v-if="company.archived_at">В архиве</small>
                  </RouterLink>
               </template>
               <template #cell-phone="{ row: company }">{{
                  company.phone ?? '—'
               }}</template>
               <template #cell-email="{ row: company }">{{
                  company.email ?? '—'
               }}</template>
               <template #cell-updated_at="{ row: company }">
                  {{ new Date(company.updated_at).toLocaleDateString('ru-RU') }}
               </template>
               <template #cell-actions="{ row: company }">
                  <div class="companies__actions">
                     <button
                        class="button button--primary"
                        type="button"
                        :aria-label="`Удалить компанию ${company.name}`"
                        @click="remove(company)"
                     >
                        <span>Удалить</span>
                     </button>
                  </div>
               </template>
               <template #empty>
                  <div class="workspace__empty" role="status">
                     <template v-if="hasAppliedFilters">
                        <span
                           >Компании не найдены. Измените условия или сбросьте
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
                        <span>Компаний пока нет.</span>
                        <RouterLink
                           class="workspace__empty-action"
                           :to="{ name: 'company-create' }"
                           >Создать компанию</RouterLink
                        >
                     </template>
                  </div>
               </template>
            </DataTable>
         </div>
      </div>
      <ListPagination
         class="companies__pagination"
         :offset="offset"
         :limit="limit"
         :total="total"
         :loading="loading"
         @prev="prev"
         @next="next"
      />
   </section>
</template>
