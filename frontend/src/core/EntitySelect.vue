<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import CustomSelect from '@/core/CustomSelect.vue';
import { api, extractApiError } from '@/core/api';

const props = defineProps<{
   modelValue: string | null;
   endpoint: string;
   labelField: string;
   sortBy: string;
   accessibleLabel: string;
   placeholder: string;
   showClear?: boolean;
}>();
const emit = defineEmits<{ 'update:modelValue': [value: string | null] }>();
type Entity = { id: string; [key: string]: unknown };
const items = ref<Entity[]>([]);
const selected = ref<Entity | null>(null);
const search = ref('');
const total = ref(0);
const loading = ref(false);
const error = ref('');
const selectedError = ref('');
const loaded = ref(false);
let sequence = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
const options = computed(() =>
   selected.value && !items.value.some((item) => item.id === selected.value?.id)
      ? [selected.value, ...items.value]
      : items.value
);

async function load(append = false) {
   const request = ++sequence;
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<{ items: Entity[]; total: number }>(
         props.endpoint,
         {
            params: {
               limit: 50,
               offset: append ? items.value.length : 0,
               search: search.value || undefined,
               sort_by: props.sortBy,
               order: 'asc',
            },
         }
      );
      if (request !== sequence) return;
      items.value = append ? [...items.value, ...data.items] : data.items;
      total.value = data.total;
      loaded.value = true;
   } catch (e) {
      if (request === sequence) error.value = extractApiError(e);
   } finally {
      if (request === sequence) loading.value = false;
   }
}

function filter(event: { value: string }) {
   search.value = event.value;
   clearTimeout(timer);
   sequence++;
   loading.value = true;
   timer = setTimeout(() => {
      void load();
   }, 250);
}

function close() {
   clearTimeout(timer);
   sequence++;
   search.value = '';
   items.value = [];
   total.value = 0;
   loading.value = false;
   loaded.value = false;
}

function chooseEntity(value: string | null) {
   selected.value = value
      ? (options.value.find((item) => item.id === value) ?? null)
      : null;
   selectedError.value = '';
   emit('update:modelValue', value);
}

async function loadSelected(id: string | null) {
   selectedError.value = '';
   if (!id) {
      selected.value = null;
      return;
   }
   if (selected.value?.id === id) return;
   selected.value = null;
   const found = items.value.find((item) => item.id === id);
   if (found) {
      selected.value = found;
      return;
   }
   try {
      const { data } = await api.get<Entity>(
         `${props.endpoint}/${encodeURIComponent(id)}`
      );
      if (props.modelValue === id) selected.value = data;
   } catch (e) {
      if (props.modelValue === id) selectedError.value = extractApiError(e);
   }
}

watch(() => props.modelValue, loadSelected, { immediate: true });
onBeforeUnmount(() => {
   clearTimeout(timer);
   sequence++;
});
</script>

<template>
   <CustomSelect
      :model-value="modelValue"
      :accessible-label="accessibleLabel"
      :options="options"
      :option-label="labelField"
      option-value="id"
      :placeholder="
         selectedError
            ? 'Не удалось загрузить выбранную запись'
            : modelValue && selected?.id !== modelValue
              ? 'Загрузка выбранной записи…'
              : placeholder
      "
      :show-clear="showClear"
      :loading="loading"
      filter
      remote-filter
      fluid
      filter-placeholder="Поиск…"
      empty-filter-message="Ничего не найдено"
      empty-message="Нет доступных записей"
      @show="!loaded && load()"
      @hide="close"
      @filter="filter"
      @update:model-value="chooseEntity"
   >
      <template #footer>
         <div v-if="selectedError" role="alert">
            {{ selectedError }}
            <button
               class="button button--primary"
               type="button"
               @click="loadSelected(modelValue)"
            >
               <span>Повторить загрузку выбранной записи</span>
            </button>
         </div>
         <div v-else-if="error" role="alert">
            {{ error }}
            <button
               class="button button--primary"
               type="button"
               @click="load()"
            >
               <span>Повторить</span>
            </button>
         </div>
         <button
            class="button button--primary"
            v-else-if="items.length < total"
            type="button"
            @click="load(true)"
            :disabled="loading"
            :aria-busy="loading"
         >
            <span>Загрузить ещё</span>
            <i
               v-if="loading"
               class="pi pi-spin pi-spinner"
               aria-hidden="true"
            ></i>
         </button>
      </template>
   </CustomSelect>
</template>
