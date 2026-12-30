<script setup lang="ts">
import WarehouseTable from './WarehouseTable.vue';
import WarehousePagination from './WarehousePagination.vue';
import { useStockHistory } from '../composables/useStockHistory';
import { isStockUuid } from '../stockPresentation';
import { useAuthStore } from '@/stores/auth';
import type { StockHistoryEntry } from '../types';

const props = defineProps<{ documentId: string; version: number }>();
const auth = useAuthStore();
const {
   items,
   loading,
   error,
   pageSize,
   hasMore,
   page,
   load,
   previous,
   next,
   setPageSize,
} = useStockHistory(
   () => props.documentId,
   () => props.version
);
const labels: Record<string, string> = {
   'document.created': 'Черновик создан',
   'document.updated': 'Черновик изменён',
   'document.posted': 'Документ проведён',
   'document.cancelled': 'Черновик отменён',
   'document.reversed': 'Документ сторнирован',
};
const columns = [
   { key: 'created_at', label: 'Дата и время' },
   { key: 'action', label: 'Событие', locked: true },
   { key: 'actor', label: 'Кто выполнил' },
   { key: 'details', label: 'Подробности' },
];
const rowKey = (row: StockHistoryEntry) =>
   `${row.created_at}:${row.actor_id}:${row.action}`;
const actor = (id: string) =>
   id === auth.user?.id ? auth.user.full_name : `Пользователь ${id}`;
function detailText(row: StockHistoryEntry) {
   if (typeof row.details.reason === 'string') return row.details.reason;
   if (typeof row.details.version === 'number')
      return `Версия ${row.details.version}`;
   return '—';
}
function linkedDocument(row: StockHistoryEntry) {
   const id = row.details.reversal_id ?? row.details.original_id;
   return typeof id === 'string' && isStockUuid(id) ? id : '';
}
</script>

<template>
   <section
      class="warehouse-editor__section"
      aria-label="История складского документа"
   >
      <div class="stock-document__commands">
         <h2 class="warehouse-editor__subtitle">История документа</h2>
         <button
            class="button warehouse-register__text-button"
            type="button"
            :disabled="loading"
            @click="load()"
         >
            <span>Обновить историю</span>
         </button>
      </div>
      <p v-if="error" class="warehouse-register__error" role="alert">
         {{ error
         }}<template v-if="items.length">
            Показана ранее загруженная история.</template
         >
      </p>
      <WarehouseTable
         :rows="items"
         :columns="columns"
         :row-key="rowKey"
         :loading="loading"
         table-key="document-history"
         label="История складского документа"
      >
         <template #cell-created_at="{ row }">{{
            new Date(row.created_at).toLocaleString('ru-RU')
         }}</template>
         <template #cell-action="{ row }">{{
            labels[row.action] || row.action
         }}</template>
         <template #cell-actor="{ row }">{{ actor(row.actor_id) }}</template>
         <template #cell-details="{ row }"
            >{{ detailText(row) }}
            <RouterLink
               v-if="linkedDocument(row)"
               class="warehouse-register__link"
               :to="{
                  name: 'warehouse-document-edit',
                  params: { id: linkedDocument(row) },
               }"
            >
               {{
                  row.details.reversal_id
                     ? 'Открыть документ сторно'
                     : 'Открыть исходный документ'
               }}
            </RouterLink>
         </template>
         <template #empty
            ><p class="warehouse-editor__hint">
               {{
                  error
                     ? 'Не удалось загрузить историю.'
                     : 'Записей в истории пока нет.'
               }}
            </p></template
         >
      </WarehouseTable>
      <WarehousePagination
         :page="page"
         :page-size="pageSize"
         :total="null"
         :loading="loading"
         :has-more="hasMore"
         @previous="previous"
         @next="next"
         @size="setPageSize"
      />
   </section>
</template>
