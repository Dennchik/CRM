<script setup lang="ts">
import { shallowRef } from 'vue';

import { useStockQuery } from '@/modules/warehouse/composables/useStockQuery';
import { formatStockQuantity } from '@/modules/warehouse/stockPresentation';
import type { StockBalance } from '@/modules/warehouse/types';
import '@/scss/components/warehouse-stock.scss';

const searchInput = shallowRef('');
const search = shallowRef('');
const { items, loading, error, total, page, hasMore, load, next, previous } =
   useStockQuery<StockBalance>(() => ({
      resource: 'balances', params: { search: search.value || undefined },
   }));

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
            <p class="stock-page__description">Фактическое, зарезервированное и доступное количество по каждому складу.</p>
         </div>

      </header>

      <form class="stock-page__toolbar" role="search" @submit.prevent="applySearch">
         <label class="stock-page__search">
            <span>Поиск по товару, артикулу или складу</span>
            <input v-model="searchInput" type="search" maxlength="200" placeholder="Название, артикул или код склада" />
         </label>
         <button class="button button--primary" type="submit" :disabled="loading"><span>Найти</span></button>
         <button class="button stock-page__secondary" type="button" :disabled="loading" @click="load()"><span>Обновить</span></button>
      </form>

      <p v-if="error" class="stock-page__error" role="alert">{{ error }}</p>
      <p class="stock-page__description">Доступно = фактический остаток − резерв. Откройте товар, чтобы посмотреть движения. Товары без складских операций могут отсутствовать в списке.</p>
      <div class="stock-page__scroll">
         <table class="stock-page__table">
            <caption class="stock-page__caption">Остатки выбранной организации</caption>
            <thead><tr><th scope="col">Товар</th><th scope="col">Склад</th><th scope="col">Единица</th><th scope="col">Фактически</th><th scope="col">В резерве</th><th scope="col">Доступно</th></tr></thead>
            <tbody>
               <tr v-for="item in items" :key="`${item.warehouse_id}:${item.product_id}`">
                  <th scope="row">
                     <RouterLink :to="{ name: 'warehouse-stock-movements', params: { warehouseId: item.warehouse_id, productId: item.product_id } }">{{ item.product_name }}</RouterLink>
                     <small class="stock-page__muted">{{ item.product_sku }}</small>
                  </th>
                  <td>{{ item.warehouse_name }}</td><td>{{ item.unit }}</td>
                  <td class="stock-page__quantity">{{ formatStockQuantity(item.on_hand) }}</td>
                  <td class="stock-page__quantity">{{ formatStockQuantity(item.reserved) }}</td>
                  <td class="stock-page__quantity">{{ formatStockQuantity(item.available) }}</td>
               </tr>
               <tr v-if="!items.length"><td colspan="6" class="stock-page__empty">{{ loading ? 'Загрузка остатков…' : error ? 'Не удалось загрузить остатки.' : search ? 'По запросу ничего не найдено.' : 'Складских остатков пока нет.' }}</td></tr>
            </tbody>
         </table>
      </div>
      <footer class="stock-page__pagination" aria-label="Страницы остатков">
         <button class="button stock-page__secondary" type="button" :disabled="loading || page === 1" @click="previous"><span>Назад</span></button>
         <span role="status">Страница {{ page }}<template v-if="total !== null"> · Позиций: {{ total }}</template></span>
         <button class="button stock-page__secondary" type="button" :disabled="loading || !hasMore" @click="next"><span>Далее</span></button>
      </footer>
   </section>
</template>
