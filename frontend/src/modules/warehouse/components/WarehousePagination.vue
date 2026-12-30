<script setup lang="ts">
import CustomSelect from '@/core/CustomSelect.vue';
import { WAREHOUSE_PAGE_SIZES } from '../composables/useStockQuery';
defineProps<{
   page: number;
   pageSize: number;
   total: number | null;
   loading: boolean;
   hasMore: boolean;
   selectedCount?: number;
   rowCount?: number;
}>();
const emit = defineEmits<{ previous: []; next: []; size: [value: number] }>();
const options = WAREHOUSE_PAGE_SIZES.map((value) => ({
   value,
   label: String(value),
}));
const pageCount = (total: number, size: number) =>
   Math.max(1, Math.ceil(total / size));
</script>

<template>
   <footer class="warehouse-register__footer" aria-label="Страницы списка">
      <slot name="actions" />
      <span v-if="selectedCount !== undefined"
         >Отмечено: {{ selectedCount }} / {{ rowCount ?? 0 }}</span
      >
      <span v-if="total !== null" role="status">Всего: {{ total }}</span>
      <div class="warehouse-register__paging">
         <button
            class="button warehouse-register__text-button"
            type="button"
            :disabled="loading || page === 1"
            @click="emit('previous')"
         >
            <span>Предыдущая</span>
         </button>
         <span role="status"
            >Страница {{ page
            }}<template v-if="total !== null">
               из {{ pageCount(total, pageSize) }}</template
            ></span
         >
         <button
            class="button warehouse-register__text-button"
            type="button"
            :disabled="loading || !hasMore"
            @click="emit('next')"
         >
            <span>Следующая</span>
         </button>
      </div>
      <div class="warehouse-register__page-size">
         <span>На странице:</span
         ><CustomSelect
            :model-value="pageSize"
            :options="options"
            accessible-label="Количество записей на странице"
            :disabled="loading"
            @update:model-value="emit('size', $event)"
         />
      </div>
   </footer>
</template>
