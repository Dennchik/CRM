<script setup lang="ts">
import { shallowRef } from 'vue';
import { useRouter } from 'vue-router';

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
const router = useRouter();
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
const { items, loading, error, total, page, hasMore, load, next, previous } =
   useStockQuery<StockDocument>(() => ({
      resource: 'documents',
      params: {
         search: filters.value.search || undefined,
         kind: filters.value.kind || undefined,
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

const formatDate = (value: string) => new Date(value).toLocaleString('ru-RU');
</script>

<template>
   <section class="stock-page" :aria-busy="loading">
      <header class="stock-page__header">
         <div>
            <p class="stock-page__eyebrow">Складской учёт</p>
            <h1 class="stock-page__title">Складские документы</h1>
            <p class="stock-page__description">
               Приходы, расходы, перемещения и инвентаризационные корректировки.
            </p>
         </div>
         <button
            class="button button--primary"
            type="button"
            @click="router.push({ name: 'warehouse-document-create' })"
         >
            <span>Создать документ</span>
         </button>
      </header>

      <form class="stock-document__filters" @submit.prevent="applyFilters">
         <label class="stock-document__field"
            ><span>Номер или комментарий</span
            ><input
               v-model="searchInput"
               type="search"
               maxlength="200"
               placeholder="Поиск документов"
         /></label>
         <div class="stock-document__field">
            <span>Вид документа</span
            ><CustomSelect
               v-model="kind"
               :options="kindOptions"
               accessible-label="Фильтр по виду документа"
               fluid
            />
         </div>
         <div class="stock-document__field">
            <span>Состояние</span
            ><CustomSelect
               v-model="status"
               :options="statusOptions"
               accessible-label="Фильтр по состоянию документа"
               fluid
            />
         </div>
         <button
            class="button button--primary"
            type="submit"
            :disabled="loading"
         >
            <span>Применить</span>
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
      <div class="stock-page__scroll">
         <table class="stock-page__table">
            <caption class="stock-page__caption">
               Документы выбранной организации · от новых к старым
            </caption>
            <thead>
               <tr>
                  <th scope="col">Документ</th>
                  <th scope="col">Дата</th>
                  <th scope="col">Состояние</th>
                  <th scope="col">Склад</th>
                  <th scope="col">Строк</th>
                  <th scope="col">Комментарий</th>
               </tr>
            </thead>
            <tbody>
               <tr v-for="item in items" :key="item.id">
                  <th scope="row">
                     <RouterLink
                        :to="{
                           name: 'warehouse-document-edit',
                           params: { id: item.id },
                        }"
                        >{{ DOCUMENT_KIND_LABELS[item.kind]
                        }}<small class="stock-document__number"
                           >№ {{ item.number }}</small
                        ></RouterLink
                     >
                  </th>
                  <td>{{ formatDate(item.document_at) }}</td>
                  <td>{{ DOCUMENT_STATUS_LABELS[item.status] }}</td>
                  <td>
                     {{ item.warehouse_name || item.warehouse_id
                     }}<template v-if="item.target_warehouse_id">
                        →
                        {{
                           item.target_warehouse_name ||
                           item.target_warehouse_id
                        }}</template
                     >
                  </td>
                  <td>{{ item.lines.length }}</td>
                  <td class="stock-document__comment">
                     {{ item.comment || '—' }}
                  </td>
               </tr>
               <tr v-if="!items.length">
                  <td colspan="6" class="stock-page__empty">
                     {{
                        loading
                           ? 'Загрузка документов…'
                           : error
                             ? 'Не удалось загрузить документы.'
                             : 'Документов по выбранным условиям нет.'
                     }}
                  </td>
               </tr>
            </tbody>
         </table>
      </div>
      <footer class="stock-page__pagination" aria-label="Страницы документов">
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="loading || page === 1"
            @click="previous"
         >
            <span>Назад</span>
         </button>
         <span role="status"
            >Страница {{ page
            }}<template v-if="total !== null">
               · Документов: {{ total }}</template
            ></span
         >
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="loading || !hasMore"
            @click="next"
         >
            <span>Далее</span>
         </button>
      </footer>
   </section>
</template>
