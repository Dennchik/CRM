<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';

import { useStockQuery } from '@/modules/warehouse/composables/useStockQuery';
import { formatStockQuantity, isStockUuid, movementLabel } from '@/modules/warehouse/stockPresentation';
import type { StockMovement } from '@/modules/warehouse/types';
import '@/scss/components/warehouse-stock.scss';

const route = useRoute();
const warehouseId = computed(() => String(route.params.warehouseId ?? ''));
const productId = computed(() => String(route.params.productId ?? ''));
const valid = computed(() => isStockUuid(warehouseId.value) && isStockUuid(productId.value));
const { items, loading, error, page, hasMore, load, next, previous } =
   useStockQuery<StockMovement>(() => ({
      resource: 'movements',
      params: { warehouse_id: warehouseId.value, product_id: productId.value },
      enabled: valid.value,
   }));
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
            <RouterLink :to="{ name: 'warehouse-stock' }">← К остаткам</RouterLink>
            <h1 class="stock-page__title">{{ heading?.product_name ?? 'Движения товара' }}</h1>
            <p v-if="heading" class="stock-page__description">Артикул: {{ heading.product_sku }} · {{ heading.warehouse_name }} · {{ heading.unit }}</p>
         </div>
         <button class="button stock-page__secondary" type="button" :disabled="loading || !valid" @click="load()"><span>Обновить</span></button>
      </header>
      <p v-if="!valid" class="stock-page__error" role="alert">Некорректная ссылка на склад или товар.</p>
      <p v-else-if="error" class="stock-page__error" role="alert">{{ error }}</p>
      <p class="stock-page__description">Движения показаны от ранних к поздним. Положительное количество увеличивает остаток, отрицательное уменьшает. Резервирование не меняет фактический остаток и в этот журнал не входит.</p>
      <div v-if="valid" class="stock-page__scroll">
         <table class="stock-page__table">
            <caption class="stock-page__caption">Неизменяемый журнал движений товара на складе</caption>
            <thead><tr><th scope="col">Дата и время</th><th scope="col">Операция</th><th scope="col">Изменение количества</th><th scope="col">Единица</th></tr></thead>
            <tbody>
               <tr v-for="item in items" :key="item.id">
                  <th scope="row"><time :datetime="item.created_at">{{ formatDate(item.created_at) }}</time></th>
                  <td>{{ movementLabel(item.quantity, item.reverses_movement_id) }}</td>
                  <td class="stock-page__quantity">{{ item.quantity.startsWith('-') ? '' : '+' }}{{ formatStockQuantity(item.quantity) }}</td>
                  <td>{{ item.unit }}</td>
               </tr>
               <tr v-if="!items.length"><td colspan="4" class="stock-page__empty">{{ loading ? 'Загрузка движений…' : error ? 'Не удалось загрузить движения.' : 'Движений товара на этом складе пока нет.' }}</td></tr>
            </tbody>
         </table>
      </div>
      <footer v-if="valid" class="stock-page__pagination" aria-label="Страницы движений">
         <button class="button stock-page__secondary" type="button" :disabled="loading || page === 1" @click="previous"><span>Назад</span></button>
         <span role="status">Страница {{ page }}</span>
         <button class="button stock-page__secondary" type="button" :disabled="loading || !hasMore" @click="next"><span>Далее</span></button>
      </footer>
   </section>
</template>
