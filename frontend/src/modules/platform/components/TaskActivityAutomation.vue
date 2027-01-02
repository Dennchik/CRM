<script setup lang="ts">
import {
   computed,
   onMounted,
   onUnmounted,
   shallowRef,
   watch,
   useId,
} from 'vue';
import DataTable from '@/components/DataTable.vue';
import CustomSelect from '@/core/CustomSelect.vue';
import AutomationDesigner from './AutomationDesigner.vue';
import AutomationExecutionTrace from './AutomationExecutionTrace.vue';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import {
   useTaskActivityAutomation,
   type AutomationDelivery,
} from '@/modules/platform/composables/useTaskActivityAutomation';
import '@/scss/components/automation.scss';

import {
   TASK_AUTOMATION,
   type AutomationProfile,
} from '@/modules/platform/automationDesigner';
const emit = defineEmits<{
   changed: [];
   dirty: [value: boolean];
   working: [value: boolean];
}>();
const props = withDefaults(defineProps<{ profile?: AutomationProfile }>(), {
   profile: () => TASK_AUTOMATION,
});
const titleId = useId();
const auth = useAuthStore();
const {
   setting,
   settingScope,
   stats,
   rows,
   total,
   loading,
   busy,
   error,
   accessDenied,
   query,
   storageKey,
   load,
   configure,
   replay,
   refreshStatus,
   pauseRefresh,
   sort,
   next,
   previous,
   setSize,
   setStatus,
} = useTaskActivityAutomation(props.profile);
watch(
   () => [setting.value?.enabled, setting.value?.designer?.draft.name],
   () => {
      if (setting.value) emit('changed');
   }
);
const requestedEnabled = shallowRef(false);
const settingsOpen = shallowRef(false);
const designerBusy = shallowRef(false);
watch(
   () => busy.value || loading.value || designerBusy.value,
   (value) => emit('working', value),
   { immediate: true }
);
const traceDeliveryId = shallowRef<string | null>(null);
watch(
   designerBusy,
   (value) => {
      if (value) pauseRefresh();
   },
   { flush: 'sync' }
);
watch(
   () => setting.value?.enabled,
   (enabled) => {
      requestedEnabled.value = !!enabled;
   },
   { immediate: true }
);
const columns = [
   { key: 'occurred_at', label: 'Дата события', sortable: true, locked: true },
   { key: 'status', label: 'Состояние', sortable: true },
   { key: 'attempts', label: 'Попыток', sortable: true },
   { key: 'error', label: 'Результат проверки' },
   { key: 'actions', label: 'Действия' },
];
const statuses = [
   { value: '', label: 'Все сообщения' },
   { value: 'pending', label: 'Ожидают' },
   { value: 'processing', label: 'Выполняются' },
   { value: 'delivered', label: 'Обработаны' },
   { value: 'dead', label: 'С ошибкой' },
];
const sizes = [5, 10, 20, 50, 100].map((value) => ({
   value,
   label: String(value),
}));
const statusLabels: Record<string, string> = {
   pending: 'Ожидает',
   processing: 'Выполняется',
   delivered: 'Обработано',
   dead: 'Ошибка',
};
const metrics = computed(() => [
   { label: 'Ожидают', value: stats.value?.pending ?? '—' },
   { label: 'Из ожидающих — на паузе', value: stats.value?.deferred ?? '—' },
   { label: 'Обработано', value: stats.value?.delivered ?? '—' },
   { label: 'Ошибок', value: stats.value?.dead ?? '—' },
   { label: 'Повторных попыток', value: stats.value?.retry_attempts ?? '—' },
   {
      label: 'Самое долгое ожидание',
      value: stats.value?.oldest_pending_seconds
         ? new Intl.NumberFormat('ru-RU', {
              style: 'unit',
              unit: 'second',
              unitDisplay: 'long',
           }).format(stats.value.oldest_pending_seconds)
         : '—',
   },
]);
function resultLabel(row: AutomationDelivery) {
   if (row.last_error?.startsWith('Deferred:'))
      return 'Ожидает доступности продуктов';
   if (row.last_error === 'ValidationError' || row.last_error === 'ValueError')
      return 'Проверьте версию и данные сообщения';
   return row.last_error ? 'Не удалось обработать сообщение' : '—';
}
async function toggle() {
   await configure(requestedEnabled.value);
   requestedEnabled.value = setting.value?.enabled ?? false;
}
async function repeat(row: AutomationDelivery) {
   const tenant = auth.tenantId;
   const approved = await confirmAction(
      'Повторить обработку сообщения? Уже созданная активность повторно не появится.',
      { confirmLabel: 'Повторить' }
   );
   if (approved && tenant === auth.tenantId) await replay(row.id);
}
let timer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
   timer = setInterval(() => {
      if (document.visibilityState === 'visible' && !designerBusy.value)
         void refreshStatus();
   }, 10000);
});
onUnmounted(() => clearInterval(timer));
</script>

<template>
   <section class="automation" :aria-labelledby="titleId" data-automation-editor>
      <header class="automation__header">
         <div>
            <h2 :id="titleId">{{ profile.title }}</h2>
            <p>
               {{ setting?.description ?? profile.description }}
            </p>
         </div>
         <button
            class="button button--primary"
            type="button"
            :disabled="loading || busy || designerBusy"
            @click="load()"
         >
            Обновить
         </button>
      </header>
      <p
         v-if="error"
         class="products__notice products__notice--error"
         role="alert"
      >
         {{ error }}
      </p>
      <template v-if="!accessDenied">
         <label class="automation__toggle">
            <input
               v-model="requestedEnabled"
               type="checkbox"
               class="automation__checkbox"
               :disabled="
                  !setting ||
                  busy ||
                  designerBusy ||
                  loading ||
                  (!setting.available && !setting.enabled)
               "
               @change="toggle"
            />
            {{ profile.toggleLabel }}
         </label>
         <p class="automation__hint">
            {{ profile.hint }}
         </p>
         <AutomationDesigner
            v-if="setting"
            :setting="setting"
            :profile="profile"
            :scope-key="settingScope"
            :blocked="loading || busy"
            @updated="setting = $event"
            @dirty="emit('dirty', $event)"
            @busy="designerBusy = $event"
         />
         <p v-if="setting && !setting.available" class="automation__hint">
            Для работы нужны активные продукты управления клиентами и
            {{ profile.sourceLabel }}. Ожидание продукта не расходует лимит
            ошибок.
         </p>
         <dl class="automation__metrics">
            <div
               v-for="metric in metrics"
               :key="metric.label"
               class="automation__metric"
            >
               <dt class="automation__metric-label">{{ metric.label }}</dt>
               <dd class="automation__metric-value">{{ metric.value }}</dd>
            </div>
         </dl>
         <div class="automation__header">
            <h3>Журнал обработки</h3>
            <CustomSelect
               :model-value="query.status"
               :options="statuses"
               accessible-label="Фильтр обработки автоматизации"
               selection-style="check"
               :disabled="loading || busy"
               @update:model-value="setStatus"
            />
            <button type="button" class="button" @click="settingsOpen = true">
               Настроить таблицу
            </button>
         </div>
         <div class="automation__table">
            <DataTable
               v-model:settings-open="settingsOpen"
               :rows="rows"
               :columns="columns"
               :row-key="(row) => row.id"
               :storage-key="storageKey"
               settings-title="Журнал обработки автоматизации"
               table-label="Журнал обработки автоматизации"
               :loading="loading"
               :empty="!rows.length"
               :sort-field="query.field"
               :sort-direction="query.direction"
               @sort="sort"
            >
               <template #cell-occurred_at="{ row }">{{
                  new Date(row.occurred_at).toLocaleString('ru-RU')
               }}</template>
               <template #cell-status="{ row }">{{
                  row.last_error?.startsWith('Deferred:')
                     ? 'На паузе'
                     : statusLabels[row.status]
               }}</template>
               <template #cell-attempts="{ row }">{{ row.attempts }}</template>
               <template #cell-error="{ row }">{{ resultLabel(row) }}</template>
               <template #cell-actions="{ row }"
                  ><button
                     type="button"
                     class="button"
                     @click="traceDeliveryId = row.id"
                  >
                     <span>Ход выполнения</span></button
                  ><button
                     v-if="row.status === 'dead'"
                     type="button"
                     class="button"
                     :disabled="
                        busy ||
                        designerBusy ||
                        !setting?.enabled ||
                        !setting?.available
                     "
                     @click="repeat(row)"
                  >
                     <span>Повторить</span>
                  </button></template
               >
               <template #empty
                  >Сообщений пока нет. После включения здесь появятся новые
                  события этого сценария.</template
               >
            </DataTable>
         </div>
         <footer class="automation__pagination">
            <span>Всего: {{ total }}</span>
            <button
               type="button"
               class="button"
               :disabled="loading || query.page <= 1"
               @click="previous"
            >
               Предыдущая
            </button>
            <span
               >Страница {{ query.page }} из
               {{ Math.max(1, Math.ceil(total / query.size)) }}</span
            >
            <button
               type="button"
               class="button"
               :disabled="loading || query.page * query.size >= total"
               @click="next"
            >
               Следующая
            </button>
            <CustomSelect
               :model-value="query.size"
               :options="sizes"
               accessible-label="Количество записей автоматизации на странице"
               selection-style="check"
               :disabled="loading"
               @update:model-value="setSize"
            />
         </footer>
      </template>
      <AutomationExecutionTrace
         :delivery-id="traceDeliveryId"
         :profile="profile"
         @close="traceDeliveryId = null"
      />
   </section>
</template>
