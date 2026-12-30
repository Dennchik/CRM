<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import CustomSelect from '@/core/CustomSelect.vue';
import { formatTdmDate, isTdmUuid } from '../types/tdmGovernance';
import type { TdmOperation } from '../types/tdmOverview';

const props = defineProps<{
   tenantId: string;
   kind: 'backup' | 'move';
   modelValue: string;
   label: string;
   disabled?: boolean;
}>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
const items = shallowRef<TdmOperation[]>([]);
const loading = shallowRef(false);
const error = shallowRef('');
const more = shallowRef(false);
let controller: AbortController | undefined;
let offset = 0;
const options = computed(() =>
   items.value.map((item) => ({
      value: item.id,
      label: `${props.kind === 'backup' ? 'Копия' : 'Перенос'} от ${formatTdmDate(item.completed_at || item.created_at)} · ${item.id.slice(-8)}`,
   }))
);
async function load(append = false) {
   controller?.abort();
   if (!isTdmUuid(props.tenantId)) return;
   const request = new AbortController();
   controller = request;
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<TdmOperation[]>(
         '/platform/tdm/operations',
         {
            signal: request.signal,
            params: {
               tenant_id: props.tenantId,
               status: 'succeeded',
               operation_type: props.kind,
               limit: 51,
               offset: append ? offset : 0,
            },
         }
      );
      if (request.signal.aborted) return;
      const page = data.slice(0, 50);
      items.value = append ? [...items.value, ...page] : page;
      if (
         props.modelValue &&
         !items.value.some((item) => item.id === props.modelValue)
      )
         emit('update:modelValue', '');
      offset = append ? offset + page.length : page.length;
      more.value = data.length > 50;
   } catch (failure) {
      if (!request.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (controller === request) loading.value = false;
   }
}
watch(
   () => [props.tenantId, props.kind],
   () => {
      controller?.abort();
      items.value = [];
      more.value = false;
      loading.value = false;
      error.value = '';
      offset = 0;
      void load();
   },
   { immediate: true, flush: 'sync' }
);
onBeforeUnmount(() => controller?.abort());
</script>

<template>
   <div class="tdm-admin__field">
      <span>{{ label }}</span>
      <CustomSelect
         :model-value="modelValue"
         :options="options"
         :accessible-label="label"
         :disabled="disabled || loading"
         :loading="loading"
         placeholder="Выберите завершённое задание"
         filter
         fluid
         @update:model-value="emit('update:modelValue', $event)"
      />
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-else-if="!loading && !items.length">
         {{
            kind === 'backup'
               ? 'Успешных резервных копий нет. Сначала создайте копию в разделе «Обслуживание» и дождитесь завершения.'
               : 'Успешных переносов нет. Исходную базу можно удалять только после завершённого переноса.'
         }}
      </p>
      <div class="tdm-admin__actions">
         <button
            class="button tdm-admin__button tdm-admin__button--secondary"
            type="button"
            :disabled="loading || disabled"
            @click="load()"
         >
            <span>Обновить список</span>
         </button>
         <button
            v-if="more"
            class="button tdm-admin__button tdm-admin__button--secondary"
            type="button"
            :disabled="loading || disabled"
            @click="load(true)"
         >
            <span>Показать более ранние</span>
         </button>
      </div>
   </div>
</template>
