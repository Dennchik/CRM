<script setup lang="ts">
import { onBeforeUnmount, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import CustomSelect from '@/core/CustomSelect.vue';
import TdmDisclosure from './TdmDisclosure.vue';
import { formatTdmDate } from '../types/tdmGovernance';
import {
   operationExplanation,
   TDM_OPERATION_LABELS,
   TDM_STATUS_LABELS,
   type TdmOperation,
} from '../types/tdmOverview';

const props = defineProps<{ tenantId: string; refreshKey: number }>();
const emit = defineEmits<{ changed: [] }>();
const items = shallowRef<TdmOperation[]>([]);
const status = shallowRef('');
const loading = shallowRef(false);
const error = shallowRef('');
const busy = shallowRef(false);
const more = shallowRef(false);
const success = shallowRef('');
const statusOptions = [
   { value: '', label: 'Все состояния' },
   ...Object.entries(TDM_STATUS_LABELS).map(([value, label]) => ({
      value,
      label,
   })),
];
let controller: AbortController | undefined;
let action: AbortController | undefined;
let offset = 0;
async function load(append = false) {
   controller?.abort();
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
               tenant_id: props.tenantId || undefined,
               status: status.value || undefined,
               limit: 51,
               offset: append ? offset : 0,
            },
         }
      );
      if (request.signal.aborted) return;
      const page = data.slice(0, 50);
      items.value = append ? [...items.value, ...page] : page;
      offset = append ? offset + page.length : page.length;
      more.value = data.length > 50;
   } catch (failure) {
      if (!request.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (controller === request) loading.value = false;
   }
}
async function manage(operation: TdmOperation, command: 'retry' | 'cancel') {
   if (busy.value) return;
   const target = props.tenantId;
   if (
      !(await confirmAction(
         command === 'retry'
            ? 'Повторно поставить это задание в очередь? Убедитесь, что причина ошибки устранена.'
            : 'Отменить ожидающее задание? Отмена не откатывает уже выполненные изменения.',
         { title: command === 'retry' ? 'Повтор задания' : 'Отмена задания' }
      ))
   )
      return;
   if (target !== props.tenantId || busy.value) return;
   action = new AbortController();
   const request = action;
   busy.value = true;
   success.value = '';
   error.value = '';
   try {
      await api.post(
         `/platform/tdm/operations/${operation.id}/${command}`,
         {},
         { signal: request.signal }
      );
      if (request.signal.aborted) return;
      success.value =
         command === 'retry'
            ? 'Задание повторно поставлено в очередь.'
            : 'Ожидающее задание отменено.';
      emit('changed');
      await load();
   } catch (failure) {
      if (!request.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (action === request) busy.value = false;
   }
}
watch(
   () => [props.tenantId, status.value, props.refreshKey],
   () => {
      controller?.abort();
      action?.abort();
      items.value = [];
      more.value = false;
      busy.value = false;
      success.value = '';
      offset = 0;
      void load();
   },
   { immediate: true, flush: 'sync' }
);
onBeforeUnmount(() => {
   controller?.abort();
   action?.abort();
});
</script>

<template>
   <section class="tdm-admin__panel" aria-labelledby="tdm-journal-title">
      <header class="tdm-admin__journal-heading">
         <div>
            <h2 id="tdm-journal-title">История заданий</h2>
            <p>
               {{
                  tenantId
                     ? 'Задания выбранной организации.'
                     : 'Задания всех организаций. Выберите организацию выше, чтобы сузить список.'
               }}
            </p>
         </div>
         <button
            class="button tdm-admin__button tdm-admin__button--secondary"
            type="button"
            :disabled="loading"
            @click="load()"
         >
            <span>Обновить историю</span>
         </button>
      </header>
      <p>
         Постановка в очередь ещё не означает выполнение. Если задание долго
         ожидает запуска, проверьте отдельную службу обслуживания баз. Её
         текущее состояние на этом экране не отслеживается.
      </p>
      <div class="tdm-admin__filter">
         <span>Состояние задания</span
         ><CustomSelect
            v-model="status"
            :options="statusOptions"
            accessible-label="Состояние заданий"
         />
      </div>
      <p
         v-if="error"
         class="tdm-admin__notice tdm-admin__notice--error"
         role="alert"
      >
         {{ error }}
      </p>
      <p v-if="success" role="status">{{ success }}</p>
      <p v-if="loading" role="status">Загрузка истории…</p>
      <p v-else-if="!items.length">
         По выбранным условиям заданий нет. Здесь появятся результаты проверок,
         копирования и других действий.
      </p>
      <article
         v-for="operation in items"
         :key="operation.id"
         class="tdm-admin__governance-record"
      >
         <header class="tdm-admin__panel-heading">
            <div>
               <h3>
                  {{
                     TDM_OPERATION_LABELS[operation.operation_type] ||
                     'Служебное задание'
                  }}
               </h3>
               <p>
                  {{
                     operation.organization_name ||
                     'Название организации недоступно'
                  }}
               </p>
            </div>
            <span
               class="tdm-admin__status"
               :class="`tdm-admin__status--${operation.status}`"
               >{{
                  TDM_STATUS_LABELS[operation.status] || 'Неизвестное состояние'
               }}</span
            >
         </header>
         <p>{{ operationExplanation(operation) }}</p>
         <p>
            Создано: {{ formatTdmDate(operation.created_at) }} · Завершено:
            {{ formatTdmDate(operation.completed_at) }}
         </p>
         <TdmDisclosure title="Технические сведения задания"
            ><p>Номер задания: {{ operation.id }}</p>
            <p>Идентификатор организации: {{ operation.tenant_id }}</p>
            <p>
               Тип: {{ operation.operation_type }} · Состояние:
               {{ operation.status }}
            </p>
            <p>
               Попытки: {{ operation.attempt_count }} из
               {{ operation.max_attempts }}
            </p>
            <p v-if="operation.error_code">
               Код ошибки: {{ operation.error_code }}
            </p>
            <p v-if="operation.error_message">
               Сообщение службы: {{ operation.error_message }}
            </p>
            <p v-if="operation.correlation_id">
               Номер цепочки действий: {{ operation.correlation_id }}
            </p></TdmDisclosure
         >
         <div class="tdm-admin__row-actions">
            <button
               v-if="operation.status === 'failed'"
               class="button tdm-admin__button tdm-admin__button--secondary"
               type="button"
               :disabled="busy"
               @click="manage(operation, 'retry')"
            >
               <span>Повторить после исправления</span></button
            ><button
               v-if="['queued', 'retry'].includes(operation.status)"
               class="button tdm-admin__button tdm-admin__button--secondary"
               type="button"
               :disabled="busy"
               @click="manage(operation, 'cancel')"
            >
               <span>Отменить ожидающее задание</span>
            </button>
         </div>
      </article>
      <button
         v-if="more"
         class="button tdm-admin__button tdm-admin__button--secondary"
         type="button"
         :disabled="loading"
         @click="load(true)"
      >
         <span>Показать ещё 50 заданий</span>
      </button>
   </section>
</template>
