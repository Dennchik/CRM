<script setup lang="ts">
import { useId } from 'vue';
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
const titleId = useId();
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
   <section class="warehouse-editor__section" :aria-labelledby="titleId">
      <header class="warehouse-editor__lines-header">
         <h2 :id="titleId" class="warehouse-editor__subtitle">
            Товары
            <span class="warehouse-editor__count"
               >{{ modelValue.length }} / 200</span
            >
         </h2>
         <button
            class="button warehouse-editor__add"
            type="button"
            :disabled="disabled || modelValue.length >= 200"
            @click="add"
         >
            <span aria-hidden="true">＋</span><span>Добавить строку</span>
         </button>
      </header>
      <p class="warehouse-editor__hint">
         {{
            adjustment
               ? 'Укажите фактически пересчитанное количество, а не разницу с остатком. Нулевое количество допустимо.'
               : 'Укажите положительное количество в базовой единице товара.'
         }}
      </p>
      <table class="warehouse-editor__lines">
         <caption class="warehouse-register__caption">
            Товары складского документа
         </caption>
         <thead>
            <tr>
               <th scope="col">№</th>
               <th scope="col">Товар</th>
               <th scope="col">
                  {{ adjustment ? 'Пересчитано' : 'Количество' }}
               </th>
               <th scope="col">Единица измерения</th>
               <th scope="col">
                  <span class="warehouse-register__caption">Действия</span>
               </th>
            </tr>
         </thead>
         <tbody>
            <tr v-for="(line, index) in modelValue" :key="line.key">
               <td class="warehouse-editor__line-index">{{ index + 1 }}</td>
               <td class="warehouse-editor__product">
                  <WarehouseEntitySelect
                     :model-value="line.product_id"
                     entity-type="product"
                     :accessible-label="`Товар в строке ${index + 1}`"
                     :selected-label="
                        [line.sku, line.name].filter(Boolean).join(' · ')
                     "
                     :disabled="disabled"
                     @update:model-value="
                        update(line.key, { product_id: $event })
                     "
                     @selected="selectProduct(line.key, $event)"
                  />
               </td>
               <td class="warehouse-editor__quantity">
                  <label class="warehouse-editor__field"
                     ><span class="warehouse-editor__mobile-label">{{
                        adjustment ? 'Пересчитано' : 'Количество'
                     }}</span
                     ><input
                        :value="line.quantity"
                        :aria-label="`Количество в строке ${index + 1}`"
                        inputmode="decimal"
                        maxlength="40"
                        :disabled="disabled"
                        required
                        placeholder="0"
                        @input="
                           update(line.key, {
                              quantity: ($event.target as HTMLInputElement)
                                 .value,
                           })
                        "
                  /></label>
               </td>
               <td class="warehouse-editor__unit">
                  <span class="warehouse-editor__mobile-label">Единица</span
                  >{{ line.unit || '—' }}
               </td>
               <td class="warehouse-editor__remove-cell">
                  <button
                     class="button warehouse-editor__remove"
                     type="button"
                     :disabled="disabled"
                     :aria-label="`Убрать строку ${index + 1}`"
                     @click="remove(line.key)"
                  >
                     <span aria-hidden="true">×</span>
                  </button>
               </td>
            </tr>
         </tbody>
      </table>
      <div v-if="!modelValue.length" class="warehouse-editor__empty">
         <p>Добавьте товары в документ</p>
         <button
            class="button warehouse-register__text-button"
            type="button"
            :disabled="disabled"
            @click="add"
         >
            <span>Добавить первую строку</span>
         </button>
      </div>
   </section>
</template>
