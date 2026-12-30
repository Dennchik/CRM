<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import CustomSelect from '@/core/CustomSelect.vue';
import type {
   Warehouse,
   WarehouseList,
   WarehouseProduct,
} from '@/modules/warehouse/types';
import { useAuthStore } from '@/stores/auth';

const props = defineProps<{
   modelValue: string;
   entityType: 'warehouse' | 'product';
   accessibleLabel: string;
   selectedLabel?: string;
   disabled?: boolean;
}>();
const emit = defineEmits<{
   'update:modelValue': [value: string];
   selected: [item: Warehouse | WarehouseProduct];
}>();
const auth = useAuthStore();
const items = shallowRef<(Warehouse | WarehouseProduct)[]>([]);
const selected = shallowRef<Warehouse | WarehouseProduct | null>(null);
const loading = shallowRef(false);
const error = shallowRef('');
const more = shallowRef(false);
let controller: AbortController | undefined;
let timer: ReturnType<typeof setTimeout> | undefined;

const label = (item: Warehouse | WarehouseProduct) =>
   `${'sku' in item ? item.sku : item.code} · ${item.name}`;
const options = computed(() => {
   const result = items.value.map((item) => ({
      value: item.id,
      label: label(item),
   }));
   if (
      props.modelValue &&
      !result.some((item) => item.value === props.modelValue)
   ) {
      result.unshift({
         value: props.modelValue,
         label:
            selected.value?.id === props.modelValue
               ? label(selected.value)
               : props.selectedLabel || props.modelValue,
      });
   }
   return result;
});

async function load(search = '') {
   clearTimeout(timer);
   controller?.abort();
   const tenantId = auth.tenantId;
   if (!tenantId || props.disabled) return;
   const request = new AbortController();
   controller = request;
   loading.value = true;
   error.value = '';
   more.value = false;
   items.value = [];
   try {
      const { data } = await api.get<
         WarehouseList<Warehouse | WarehouseProduct>
      >(
         `/warehouse/${props.entityType === 'warehouse' ? 'warehouses' : 'products'}`,
         {
            signal: request.signal,
            headers: { 'X-Tenant-ID': tenantId },
            params: {
               search: search || undefined,
               limit: 50,
               offset: 0,
               sort_by: 'name',
               order: 'asc',
            },
         }
      );
      if (request.signal.aborted) return;
      items.value = data.items;
      more.value = data.total > data.items.length;
   } catch (failure) {
      if (!request.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (controller === request) loading.value = false;
   }
}

function search(event: { value: string }) {
   clearTimeout(timer);
   controller?.abort();
   items.value = [];
   timer = setTimeout(() => {
      void load(event.value);
   }, 200);
}

function select(value: string) {
   const item = items.value.find((item) => item.id === value);
   if (item) selected.value = item;
   emit('update:modelValue', value);
   if (item) emit('selected', item);
}

watch(
   () => auth.tenantId,
   () => {
      clearTimeout(timer);
      controller?.abort();
      items.value = [];
      selected.value = null;
      error.value = '';
      loading.value = false;
      more.value = false;
   },
   { flush: 'sync' }
);
watch(
   () => props.modelValue,
   (value) => {
      if (selected.value?.id !== value) selected.value = null;
   }
);
onBeforeUnmount(() => {
   clearTimeout(timer);
   controller?.abort();
});
</script>

<template>
   <div class="stock-document__lookup">
      <CustomSelect
         :model-value="modelValue"
         :options="options"
         :accessible-label="accessibleLabel"
         :disabled="disabled"
         :loading="loading"
         :empty-message="error || 'Нет доступных вариантов'"
         :empty-filter-message="error || 'По запросу ничего не найдено'"
         placeholder="Выберите или найдите…"
         filter
         remote-filter
         required
         fluid
         @show="load()"
         @filter="search"
         @update:model-value="select"
      />
      <small v-if="error" class="stock-page__error" role="alert"
         >{{ error }} Откройте список повторно для загрузки.</small
      >
      <small v-else-if="more" class="stock-page__description"
         >Первые 50 вариантов. Уточните поиск.</small
      >
   </div>
</template>
