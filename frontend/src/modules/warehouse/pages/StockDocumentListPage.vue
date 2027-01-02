<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import {
   documentSection,
   documentSections,
} from '@/modules/warehouse/warehouseNavigation';
import '@/scss/components/warehouse-register.scss';
import type { ListViewBinding } from '@/components/list-views';
import { documentColumns } from '../warehouseColumns';
import { useAuthStore } from '@/stores/auth';
import WarehouseDocumentActions from '../components/WarehouseDocumentActions.vue';
import WarehouseTable from '../components/WarehouseTable.vue';
import WarehousePagination from '../components/WarehousePagination.vue';
import CustomSelect from '@/core/CustomSelect.vue';
import { useStockQuery } from '@/modules/warehouse/composables/useStockQuery';
import {
   DOCUMENT_KIND_LABELS,
   DOCUMENT_STATUS_LABELS,
} from '@/modules/warehouse/stockDocuments';
import type { StockDocument } from '@/modules/warehouse/types';
import '@/scss/components/warehouse-stock.scss';
import '@/scss/components/stock-document.scss';

const searchInput = shallowRef('');
const bulkBusy = shallowRef(false);
const router = useRouter();
const route = useRoute();
const section = computed(() => documentSection(route.query.kind));
const content = computed(() =>
   section.value
      ? documentSections[section.value]
      : {
           title: 'Складские документы',
           empty: 'Создайте первый складской документ',
           description:
              'Приход, расход, перемещение и корректировка — вся история движения товаров в одном месте.',
        }
);
watch(
   section,
   () => {
      kind.value = '';
   },
   { flush: 'sync' }
);
const filters = shallowRef({ search: '', kind: '', status: '' });
const kind = shallowRef('');
const status = shallowRef('');
const kindOptions = [
   { value: '', label: 'Все виды' },
   ...Object.entries(DOCUMENT_KIND_LABELS).map(([value, label]) => ({
      value,
      label,
   })),
];
const statusOptions = [
   { value: '', label: 'Все состояния' },
   ...Object.entries(DOCUMENT_STATUS_LABELS).map(([value, label]) => ({
      value,
      label,
   })),
];
const {
   items,
   loading,
   error,
   total,
   page,
   pageSize,
   selected,
   sortField,
   sortDirection,
   sort,
   setPageSize,
   hasMore,
   load,
   next,
   previous,
   captureView,
   applyView,
} = useStockQuery<StockDocument>(() => ({
   resource: 'documents',
   params: {
      search: filters.value.search || undefined,
      kind: section.value || filters.value.kind || undefined,
      status: filters.value.status || undefined,
   },
}));

function applyFilters() {
   const nextFilters = {
      search: searchInput.value.trim(),
      kind: kind.value,
      status: status.value,
   };
   if (JSON.stringify(filters.value) === JSON.stringify(nextFilters))
      void load(0);
   else filters.value = nextFilters;
}

let restoringView = false;
watch(
   [kind, status],
   () => {
      if (!restoringView) applyFilters();
   },
   { flush: 'sync' }
);
const views = computed<ListViewBinding>(() => ({
   resource: `warehouse-documents-${section.value || 'all'}`,
   capture: captureView,
   apply: (values) =>
      applyView(values, () => {
         restoringView = true;
         try {
            searchInput.value = values.search ?? '';
            kind.value = section.value ? '' : (values.kind ?? '');
            status.value = values.status ?? '';
            filters.value = {
               search: searchInput.value,
               kind: kind.value,
               status: status.value,
            };
         } finally {
            restoringView = false;
         }
      }),
}));
watch(section, () => {
   filters.value = {
      search: searchInput.value.trim(),
      kind: '',
      status: status.value,
   };
});
const filtered = computed(
   () =>
      !!(
         filters.value.search ||
         filters.value.status ||
         (!section.value && filters.value.kind)
      )
);
const columns = computed(() => documentColumns(section.value));
const auth = useAuthStore();
const actorLabel = (id: string | null | undefined) =>
   !id
      ? '—'
      : auth.user?.id === id
        ? auth.user.full_name
        : `Пользователь ${id}`;
const formatDate = (value: string | null | undefined) =>
   value ? new Date(value).toLocaleString('ru-RU') : '—';
</script>

<template>
   <section class="warehouse-register" :aria-busy="loading">
      <header class="warehouse-register__header">
         <h1 class="warehouse-register__title">{{ content.title }}</h1>
         <button
            class="button button--primary warehouse-register__create"
            type="button"
            @click="
               router.push({
                  name: 'warehouse-document-create',
                  query: { kind: section || undefined },
               })
            "
         >
            <span aria-hidden="true">＋</span><span>Создать</span>
         </button>
         <form
            class="warehouse-register__search"
            role="search"
            @submit.prevent="applyFilters"
         >
            <input
               v-model="searchInput"
               type="search"
               maxlength="200"
               aria-label="Поиск по номеру или комментарию"
               placeholder="Номер или комментарий"
            />
            <button
               type="submit"
               class="button warehouse-register__search-button"
               aria-label="Найти документы"
            >
               <span aria-hidden="true">⌕</span>
            </button>
         </form>
      </header>
      <div class="warehouse-register__panel">
         <div class="warehouse-register__toolbar">
            <div v-if="!section" class="warehouse-register__filter">
               <CustomSelect
                  v-model="kind"
                  :options="kindOptions"
                  accessible-label="Фильтр по виду документа"
                  fluid
               />
            </div>
            <div class="warehouse-register__filter">
               <CustomSelect
                  v-model="status"
                  :options="statusOptions"
                  accessible-label="Фильтр по состоянию документа"
                  fluid
               />
            </div>
            <button
               type="button"
               class="button warehouse-register__refresh"
               :disabled="loading"
               @click="load()"
            >
               <span>Обновить</span>
            </button>
         </div>
         <p v-if="error" class="warehouse-register__error" role="alert">
            {{ error }}
         </p>
         <WarehouseTable
            :views="views"
            :loading="loading"
            :row-link="
               (row) => ({
                  name: 'warehouse-document-edit',
                  params: { id: row.id },
                  query: { kind: section || undefined },
               })
            "
            v-model:selected="selected"
            :sort-field="sortField"
            :sort-direction="sortDirection"
            :disabled="loading || bulkBusy"
            @sort="sort"
            :rows="items"
            :columns="columns"
            :row-key="(item) => item.id"
            :table-key="`documents-${section || 'all'}`"
            :label="content.title"
         >
            <template #cell-name="{ row }"
               ><RouterLink
                  :to="{
                     name: 'warehouse-document-edit',
                     params: { id: row.id },
                     query: { kind: section || undefined },
                  }"
                  >{{ DOCUMENT_KIND_LABELS[row.kind] }} №
                  {{ row.number }}</RouterLink
               ></template
            >
            <template #cell-status="{ row }"
               ><span
                  class="warehouse-register__status"
                  :class="{
                     'warehouse-register__status--posted':
                        row.status === 'posted',
                  }"
                  >{{ DOCUMENT_STATUS_LABELS[row.status] }}</span
               ></template
            >
            <template #cell-date="{ row }">{{
               formatDate(row.document_at)
            }}</template>
            <template #cell-warehouse="{ row }">{{
               row.warehouse_name || row.warehouse_id
            }}</template>
            <template #cell-target_warehouse="{ row }">{{
               row.target_warehouse_name || row.target_warehouse_id || '—'
            }}</template>
            <template #cell-kind="{ row }">{{
               DOCUMENT_KIND_LABELS[row.kind]
            }}</template>
            <template #cell-created_at="{ row }">{{
               formatDate(row.created_at)
            }}</template>
            <template #cell-posted_at="{ row }">{{
               formatDate(row.posted_at)
            }}</template>
            <template #cell-actor_id="{ row }">{{
               actorLabel(row.actor_id)
            }}</template>
            <template #cell-posted_by="{ row }">{{
               actorLabel(row.posted_by)
            }}</template>
            <template #cell-lines="{ row }">{{ row.lines.length }}</template>
            <template #cell-comment="{ row }">{{
               row.comment || '—'
            }}</template>
            <template #empty>
               <div class="warehouse-register__empty" role="status">
                  <template v-if="error"
                     ><h2>Не удалось загрузить документы</h2>
                     <p>Попробуйте обновить список.</p></template
                  >
                  <template v-else-if="filtered"
                     ><h2>Документы не найдены</h2>
                     <p>
                        Измените поисковый запрос или выбранные фильтры.
                     </p></template
                  >
                  <template v-else
                     ><h2>{{ content.empty }}</h2>
                     <p>{{ content.description }}</p>
                     <p>
                        Черновик можно редактировать. Остатки изменяются только
                        после проведения документа.
                     </p>
                     <button
                        class="button warehouse-register__text-button"
                        type="button"
                        @click="
                           router.push({
                              name: 'warehouse-document-create',
                              query: { kind: section || undefined },
                           })
                        "
                     >
                        <span>Создать документ</span>
                     </button></template
                  >
               </div>
            </template>
         </WarehouseTable>
         <WarehousePagination
            :selected-count="selected.length"
            :row-count="items.length"
            :page="page"
            :page-size="pageSize"
            :total="total"
            :has-more="hasMore"
            :loading="loading || bulkBusy"
            @previous="previous"
            @next="next"
            @size="setPageSize"
         >
            <template #actions
               ><WarehouseDocumentActions
                  :documents="
                     items.filter((item) => selected.includes(item.id))
                  "
                  :disabled="loading"
                  @busy="bulkBusy = $event"
                  @refresh="load()"
            /></template>
         </WarehousePagination>
      </div>
   </section>
</template>
