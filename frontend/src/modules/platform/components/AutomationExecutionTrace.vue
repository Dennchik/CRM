<script setup lang="ts">
import {
   computed,
   nextTick,
   onScopeDispose,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import DataTable from '@/components/DataTable.vue';
import AutomationConditionResult from './AutomationConditionResult.vue';
import type { ConditionResult } from '@/modules/platform/automationDesigner';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import {
   TASK_AUTOMATION,
   type AutomationProfile,
} from '@/modules/platform/automationDesigner';
import '@/scss/components/automation-designer.scss';

interface Attempt {
   attempt_no: number;
   replay_count: number;
   outcome: string;
   error_type: string | null;
   started_at: string;
   finished_at: string;
}
interface Trace {
   event_id: string;
   status: string;
   revision_id: string | null;
   outcome: string | null;
   reason: string | null;
   activity_id: string | null;
   activity_ids?: string[];
   explanation?: ConditionResult | null;
   attempts: Attempt[];
}
const props = withDefaults(
   defineProps<{ deliveryId: string | null; profile?: AutomationProfile }>(),
   { profile: () => TASK_AUTOMATION }
);
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore(),
   dialog = useTemplateRef<HTMLDialogElement>('dialog'),
   titleId = useId();
const value = shallowRef<Trace | null>(null),
   loading = shallowRef(false),
   error = shallowRef('');
const identity = computed(() =>
   auth.token && auth.currentMembership?.is_active
      ? `${auth.user?.id}:${auth.tenantId}:${auth.currentMembership.role_code}`
      : ''
);
const storageKey = computed(
   () =>
      `automation-attempts:${props.profile.path.includes('/rules/') ? props.profile.path : props.profile.key}:${identity.value}`
);
const rows = computed(() => value.value?.attempts ?? []);
const columns = [
   { key: 'attempt_no', label: 'Попытка' },
   { key: 'started_at', label: 'Начало' },
   { key: 'outcome', label: 'Результат' },
   { key: 'error_type', label: 'Причина ошибки' },
];
const outcomes: Record<string, string> = {
   delivered: 'Обработано',
   duplicate: 'Повтор пропущен',
   retry: 'Будет повтор',
   dead: 'Остановлено с ошибкой',
   lease_expired: 'Исполнитель не подтвердил обработку',
};
const reasons: Record<string, string> = {
   conditions_not_met: 'Условия процесса не подошли',
   configuration_changed: 'Включённость или версия процесса изменились',
   no_available_targets: 'Доступных связанных объектов не осталось',
};
const result = computed(() =>
   value.value?.outcome === 'created'
      ? value.value.activity_ids && value.value.activity_ids.length > 1
         ? `Создано активностей: ${value.value.activity_ids.length}`
         : 'Активность создана'
      : value.value?.reason
        ? (reasons[value.value.reason] ?? 'Действие пропущено')
        : value.value?.status === 'dead'
          ? 'Выполнение завершилось ошибкой'
          : value.value?.status === 'delivered'
            ? 'Обработано до подключения подробной трассировки'
            : 'Ожидание обработки или повторной попытки'
);
let request: AbortController | undefined;
watch(
   () => [props.deliveryId, identity.value],
   async () => {
      request?.abort();
      value.value = null;
      error.value = '';
      loading.value = false;
      if (
         !props.deliveryId ||
         !identity.value ||
         !['owner', 'admin'].includes(auth.currentMembership?.role_code ?? '')
      ) {
         dialog.value?.close();
         return;
      }
      const controller = new AbortController(),
         scope = identity.value,
         id = props.deliveryId;
      request = controller;
      loading.value = true;
      await nextTick();
      if (controller.signal.aborted) return;
      dialog.value?.showModal();
      try {
         const { data } = await api.get<Trace>(
            `${props.profile.path}/deliveries/${id}/trace`,
            {
               headers: { 'X-Tenant-ID': auth.tenantId },
               signal: controller.signal,
            }
         );
         if (
            !controller.signal.aborted &&
            scope === identity.value &&
            id === props.deliveryId
         )
            value.value = data;
      } catch (failure) {
         if (!controller.signal.aborted && scope === identity.value)
            error.value = extractApiError(failure);
      } finally {
         if (request === controller) loading.value = false;
      }
   },
   { immediate: true, flush: 'sync' }
);
watch(
   identity,
   () => {
      request?.abort();
      dialog.value?.close();
      emit('close');
   },
   { flush: 'sync' }
);
onScopeDispose(() => {
   request?.abort();
   dialog.value?.close();
});
</script>
<template>
   <dialog
      ref="dialog"
      class="automation-designer__dialog"
      :aria-labelledby="titleId"
      @cancel.prevent="emit('close')"
   >
      <header class="automation-designer__header">
         <h3 :id="titleId">Ход выполнения процесса</h3>
         <button type="button" class="button" @click="emit('close')">
            <span>Закрыть</span>
         </button>
      </header>
      <p v-if="error" class="automation-designer__error" role="alert">
         {{ error }}
      </p>
      <template v-if="value"
         ><p>{{ result }}</p>
         <p>
            Версия:
            {{
               value.revision_id?.slice(0, 8) ??
               (value.reason === 'configuration_changed'
                  ? 'Прежняя конфигурация'
                  : 'Исходный сценарий')
            }}. Событие: {{ value.event_id }}
         </p>
         <ol>
            <li>Событие принято в очередь.</li>
            <li>
               {{
                  value.reason === 'conditions_not_met'
                     ? 'Условия не подошли.'
                     : value.reason === 'configuration_changed'
                       ? 'Действующая конфигурация изменилась.'
                       : value.outcome === 'created'
                         ? 'Условия подошли.'
                         : 'Результат проверки условий определяется итогом обработки.'
               }}
            </li>
            <li>{{ result }}</li>
         </ol></template
      >
      <template v-if="value"
         ><h4>Проверка условий</h4>
         <AutomationConditionResult
            v-if="value.explanation"
            :value="value.explanation"
         />
         <p v-else>
            {{
               value.reason === 'configuration_changed'
                  ? 'Условия не проверялись: конфигурация изменилась.'
                  : value.outcome
                    ? 'Подробное объяснение для этой обработки не сохранялось.'
                    : 'Сохранённого результата проверки условий пока нет.'
            }}
         </p>
      </template>
      <h4>История попыток</h4>
      <div class="automation__table">
         <DataTable
            :rows="rows"
            :columns="columns"
            :row-key="(row) => `${row.replay_count}:${row.attempt_no}`"
            :storage-key="storageKey"
            :settings-open="false"
            settings-title="Попытки выполнения"
            table-label="Попытки выполнения процесса"
            :loading="loading"
            :empty="!rows.length"
            ><template #cell-attempt_no="{ row }"
               >{{ row.replay_count + 1 }} / {{ row.attempt_no }}</template
            ><template #cell-started_at="{ row }">{{
               new Date(row.started_at).toLocaleString('ru-RU')
            }}</template
            ><template #cell-outcome="{ row }">{{
               outcomes[row.outcome] ?? row.outcome
            }}</template
            ><template #cell-error_type="{ row }">{{
               row.error_type ?? '—'
            }}</template
            ><template #empty>Попыток пока нет.</template></DataTable
         >
      </div>
   </dialog>
</template>
