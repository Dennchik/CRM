<script setup lang="ts">
import { shallowRef } from 'vue';

import WarehouseTable from '../components/WarehouseTable.vue';
import WarehousePagination from '../components/WarehousePagination.vue';
import { useStockQuery } from '@/modules/warehouse/composables/useStockQuery';
import { formatStockQuantity } from '@/modules/warehouse/stockPresentation';
import type { StockBalance } from '@/modules/warehouse/types';
import '@/scss/components/warehouse-stock.scss';

const searchInput = shallowRef('');
const search = shallowRef('');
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
} = useStockQuery<StockBalance>(() => ({
   resource: 'balances',
   params: { search: search.value || undefined },
}));

const views = {
   resource: 'warehouse-balances' as const,
   capture: captureView,
   apply: (values: Record<string, string>) =>
      applyView(values, () => {
         searchInput.value = search.value = values.search ?? '';
      }),
};

const columns = [
   { key: 'product', sortable: true, label: 'Товар', locked: true },
   { key: 'warehouse_name', sortable: true, label: 'Склад' },
   { key: 'unit', sortable: true, label: 'Единица' },
   { key: 'on_hand', sortable: true, label: 'Фактически' },
   { key: 'reserved', sortable: true, label: 'В резерве' },
   { key: 'available', sortable: true, label: 'Доступно' },
];
function applySearch() {
   const value = searchInput.value.trim();
   if (search.value === value) void load(0);
   else search.value = value;
}
</script>

<template>
   <section class="stock-page" :aria-busy="loading">
      <header class="stock-page__header">
         <div>
            <p class="stock-page__eyebrow">Складской учёт</p>
            <h1 class="stock-page__title">Остатки товаров</h1>
            <p class="stock-page__description">
               Фактическое, зарезервированное и доступное количество по каждому
               складу.
            </p>
         </div>
      </header>

      <form
         class="stock-page__toolbar"
         role="search"
         @submit.prevent="applySearch"
      >
         <label class="stock-page__search">
            <span>Поиск по товару, артикулу или складу</span>
            <input
               v-model="searchInput"
               type="search"
               maxlength="200"
               placeholder="Название, артикул или код склада"
            />
         </label>
         <button
            class="button button--primary"
            type="submit"
            :disabled="loading"
         >
            <span>Найти</span>
         </button>
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="loading"
            @click="load()"
         >
            <span>Обновить</span>
         </button>
      </form>

      <p v-if="error" class="stock-page__error" role="alert">{{ error }}</p>
      <p class="stock-page__description">
         Доступно = фактический остаток − резерв. Откройте товар, чтобы
         посмотреть движения. Товары без складских операций могут отсутствовать
         в списке.
      </p>
      <WarehouseTable
         :views="views"
         :loading="loading"
         :row-link="
            (row) => ({
               name: 'warehouse-stock-movements',
               params: {
                  warehouseId: row.warehouse_id,
                  productId: row.product_id,
               },
            })
         "
         v-model:selected="selected"
         :sort-field="sortField"
         :sort-direction="sortDirection"
         :disabled="loading"
         @sort="sort"
         :rows="items"
         :columns="columns"
         :row-key="(item) => `${item.warehouse_id}:${item.product_id}`"
         table-key="balances"
         label="Остатки товаров"
      >
         <template #cell-product="{ row }"
            ><RouterLink
               :to="{
                  name: 'warehouse-stock-movements',
                  params: {
                     warehouseId: row.warehouse_id,
                     productId: row.product_id,
                  },
               }"
               >{{ row.product_name }}</RouterLink
            ><small class="stock-page__muted">{{
               row.product_sku
            }}</small></template
         >
         <template
            v-for="field in ['on_hand', 'reserved', 'available'] as const"
            :key="field"
            #[`cell-${field}`]="{ row }"
            >{{ formatStockQuantity(row[field]) }}</template
         >
         <template #empty
            ><p class="stock-page__empty">
               {{
                  loading
                     ? 'Загрузка остатков…'
                     : error
                       ? 'Не удалось загрузить остатки.'
                       : search
                         ? 'По запросу ничего не найдено.'
                         : 'Складских остатков пока нет.'
               }}
            </p></template
         >
      </WarehouseTable>
      <WarehousePagination
         :selected-count="selected.length"
         :row-count="items.length"
         :page="page"
         :page-size="pageSize"
         :total="total"
         :has-more="hasMore"
         :loading="loading"
         @previous="previous"
         @next="next"
         @size="setPageSize"
      />
   </section>
</template>
