<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';

import WarehouseTable from '../components/WarehouseTable.vue';
import WarehousePagination from '../components/WarehousePagination.vue';
import { useStockQuery } from '@/modules/warehouse/composables/useStockQuery';
import {
   formatStockQuantity,
   isStockUuid,
   movementLabel,
} from '@/modules/warehouse/stockPresentation';
import type { StockMovement } from '@/modules/warehouse/types';
import '@/scss/components/warehouse-stock.scss';

const route = useRoute();
const warehouseId = computed(() => String(route.params.warehouseId ?? ''));
const productId = computed(() => String(route.params.productId ?? ''));
const valid = computed(
   () => isStockUuid(warehouseId.value) && isStockUuid(productId.value)
);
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
} = useStockQuery<StockMovement>(() => ({
   resource: 'movements',
   params: { warehouse_id: warehouseId.value, product_id: productId.value },
   enabled: valid.value,
}));
const views = {
   resource: 'warehouse-movements' as const,
   capture: captureView,
   apply: (values: Record<string, string>) => applyView(values),
};
const columns = [
   { key: 'date', sortable: true, label: 'Дата и время', locked: true },
   { key: 'operation', sortable: false, label: 'Операция' },
   { key: 'quantity', sortable: true, label: 'Изменение количества' },
   { key: 'unit', sortable: true, label: 'Единица' },
];
const heading = computed(() => items.value[0]);

function formatDate(value: string) {
   const date = new Date(value);
   return Number.isNaN(date.valueOf()) ? '—' : date.toLocaleString('ru-RU');
}
</script>

<template>
   <section class="stock-page" :aria-busy="loading">
      <header class="stock-page__header">
         <div>
            <RouterLink :to="{ name: 'warehouse-stock' }"
               >← К остаткам</RouterLink
            >
            <h1 class="stock-page__title">
               {{ heading?.product_name ?? 'Движения товара' }}
            </h1>
            <p v-if="heading" class="stock-page__description">
               Артикул: {{ heading.product_sku }} ·
               {{ heading.warehouse_name }} · {{ heading.unit }}
            </p>
         </div>
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="loading || !valid"
            @click="load()"
         >
            <span>Обновить</span>
         </button>
      </header>
      <p v-if="!valid" class="stock-page__error" role="alert">
         Некорректная ссылка на склад или товар.
      </p>
      <p v-else-if="error" class="stock-page__error" role="alert">
         {{ error }}
      </p>
      <p class="stock-page__description">
         Движения показаны от ранних к поздним. Положительное количество
         увеличивает остаток, отрицательное уменьшает. Резервирование не меняет
         фактический остаток и в этот журнал не входит.
      </p>
      <WarehouseTable
         :views="views"
         :loading="loading"
         v-if="valid"
         v-model:selected="selected"
         :sort-field="sortField"
         :sort-direction="sortDirection"
         :disabled="loading"
         @sort="sort"
         :rows="items"
         :columns="columns"
         :row-key="(item) => item.id"
         table-key="movements"
         label="Движения товара"
      >
         <template #cell-date="{ row }"
            ><time :datetime="row.created_at">{{
               formatDate(row.created_at)
            }}</time></template
         >
         <template #cell-operation="{ row }">{{
            movementLabel(row.quantity, row.reverses_movement_id)
         }}</template>
         <template #cell-quantity="{ row }"
            >{{ row.quantity.startsWith('-') ? '' : '+'
            }}{{ formatStockQuantity(row.quantity) }}</template
         >
         <template #empty
            ><p class="stock-page__empty">
               {{
                  loading
                     ? 'Загрузка движений…'
                     : error
                       ? 'Не удалось загрузить движения.'
                       : 'Движений товара на этом складе пока нет.'
               }}
            </p></template
         >
      </WarehouseTable>
      <WarehousePagination
         v-if="valid"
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
