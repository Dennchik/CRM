<script setup lang="ts">
import {
   newDraftLine,
   type DraftLine,
} from '@/modules/warehouse/stockDocuments';
import type { Warehouse, WarehouseProduct } from '@/modules/warehouse/types';
import WarehouseEntitySelect from './WarehouseEntitySelect.vue';

const props = defineProps<{
   modelValue: DraftLine[];
   adjustment: boolean;
   disabled: boolean;
}>();
const emit = defineEmits<{ 'update:modelValue': [value: DraftLine[]] }>();

function update(key: string, patch: Partial<DraftLine>) {
   emit(
      'update:modelValue',
      props.modelValue.map((line) =>
         line.key === key ? { ...line, ...patch } : line
      )
   );
}

function selectProduct(key: string, item: Warehouse | WarehouseProduct) {
   if ('sku' in item)
      update(key, {
         product_id: item.id,
         name: item.name,
         sku: item.sku,
         unit: item.unit,
      });
}

function add() {
   if (!props.disabled && props.modelValue.length < 200)
      emit('update:modelValue', [...props.modelValue, newDraftLine()]);
}

function remove(key: string) {
   if (!props.disabled)
      emit(
         'update:modelValue',
         props.modelValue.filter((line) => line.key !== key)
      );
}
</script>

<template>
   <section class="stock-document__lines" aria-labelledby="stock-lines-title">
      <header class="stock-page__header">
         <h2 id="stock-lines-title" class="stock-document__subtitle">
            Товары · {{ modelValue.length }} / 200
         </h2>
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="disabled || modelValue.length >= 200"
            @click="add"
         >
            <span>Добавить строку</span>
         </button>
      </header>
      <p class="stock-page__description">
         {{
            adjustment
               ? 'Укажите фактически пересчитанное количество, а не разницу с остатком. Нулевое количество допустимо.'
               : 'Укажите положительное количество в базовой единице товара.'
         }}
         Точность единицы дополнительно проверяется сервером.
      </p>
      <div
         v-for="(line, index) in modelValue"
         :key="line.key"
         class="stock-document__line"
      >
         <div class="stock-document__field">
            <span>Товар · строка {{ index + 1 }}</span>
            <WarehouseEntitySelect
               :model-value="line.product_id"
               entity-type="product"
               :accessible-label="`Товар в строке ${index + 1}`"
               :selected-label="
                  [line.sku, line.name].filter(Boolean).join(' · ')
               "
               :disabled="disabled"
               @update:model-value="update(line.key, { product_id: $event })"
               @selected="selectProduct(line.key, $event)"
            />
         </div>
         <label class="stock-document__field">
            <span>{{ adjustment ? 'Пересчитано' : 'Количество' }}</span>
            <input
               :value="line.quantity"
               :aria-label="`Количество в строке ${index + 1}`"
               inputmode="decimal"
               maxlength="40"
               :disabled="disabled"
               required
               @input="
                  update(line.key, {
                     quantity: ($event.target as HTMLInputElement).value,
                  })
               "
            />
         </label>
         <div class="stock-document__field">
            <span>Единица</span><strong>{{ line.unit || '—' }}</strong>
         </div>
         <button
            class="button stock-page__secondary"
            type="button"
            :disabled="disabled"
            :aria-label="`Убрать строку ${index + 1}`"
            @click="remove(line.key)"
         >
            <span>Убрать</span>
         </button>
      </div>
      <p v-if="!modelValue.length" class="stock-page__description">
         Добавьте хотя бы один товар.
      </p>
   </section>
</template>
