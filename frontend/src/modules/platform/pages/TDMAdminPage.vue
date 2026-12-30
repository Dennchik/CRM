<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, shallowRef, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import CustomSelect from '@/core/CustomSelect.vue';
import TDMLegalHolds from '../components/TDMLegalHolds.vue';
import TDMDeletionApprovals from '../components/TDMDeletionApprovals.vue';
import TdmDisclosure from '../components/TdmDisclosure.vue';
import TdmOperationJournal from '../components/TdmOperationJournal.vue';
import TdmOperationPicker from '../components/TdmOperationPicker.vue';
import { useTdmOrganizations } from '../composables/useTdmOrganizations';
import {
   formatTdmDate,
   isTdmUuid,
   type DeletionApproval,
} from '../types/tdmGovernance';
import {
   maintenanceAllowed,
   placementLabel,
   TDM_OPERATION_LABELS,
} from '../types/tdmOverview';
import '@/scss/components/TDMAdminPage.scss';

type Section = 'maintenance' | 'recovery' | 'protection' | 'history';
type Command = 'validate' | 'backup' | 'restore' | 'move' | 'decommission';
interface Cluster {
   id: string;
   code: string;
   is_active: boolean;
}
const sections: { value: Section; label: string }[] = [
   { value: 'maintenance', label: 'Обслуживание' },
   { value: 'recovery', label: 'Восстановление и перенос' },
   { value: 'protection', label: 'Защита и удаление' },
   { value: 'history', label: 'История заданий' },
];
const section = shallowRef<Section>('maintenance');
const {
   selected,
   tenantId,
   options: organizationOptions,
   loading: organizationsLoading,
   error: organizationsError,
   more: moreOrganizations,
   load: loadOrganizations,
   filter,
   choose,
} = useTdmOrganizations();
const clusters = shallowRef<Cluster[]>([]);
const clusterError = shallowRef('');
const restoreBackupId = shallowRef('');
const deletionBackupId = shallowRef('');
const targetClusterId = shallowRef('');
const sourceDatabase = shallowRef(false);
const selectedApproval = shallowRef<DeletionApproval | null>(null);
const refreshKey = shallowRef(0);
const approvalRefresh = shallowRef(0);
const busy = shallowRef(false);
const error = shallowRef('');
const success = shallowRef('');
let request: AbortController | undefined;
const clusterRequest = new AbortController();
const canMaintain = computed(
   () =>
      maintenanceAllowed(selected.value) &&
      !organizationsLoading.value &&
      !organizationsError.value
);
const clusterOptions = computed(() =>
   clusters.value.map((cluster) => ({
      value: cluster.id,
      label:
         cluster.code +
         (!cluster.is_active
            ? ' (недоступна)'
            : cluster.id === selected.value?.cluster_id
              ? ' (текущее размещение)'
              : ''),
      disabled: !cluster.is_active || cluster.id === selected.value?.cluster_id,
   }))
);
const canMove = computed(
   () =>
      canMaintain.value &&
      clusters.value.some(
         (cluster) =>
            cluster.id === targetClusterId.value &&
            cluster.is_active &&
            cluster.id !== selected.value?.cluster_id
      )
);
const canDelete = computed(
   () =>
      !!selectedApproval.value &&
      selectedApproval.value.tenant_id === tenantId.value &&
      selectedApproval.value.status === 'approved' &&
      !selectedApproval.value.operation_id &&
      Date.parse(selectedApproval.value.expires_at) > Date.now()
);
watch(
   tenantId,
   () => {
      request?.abort();
      busy.value = false;
      error.value = '';
      success.value = '';
      restoreBackupId.value = '';
      deletionBackupId.value = '';
      targetClusterId.value = '';
      selectedApproval.value = null;
      sourceDatabase.value = false;
   },
   { flush: 'sync' }
);
watch([deletionBackupId, sourceDatabase], () => {
   selectedApproval.value = null;
});

async function loadClusters() {
   clusterError.value = '';
   try {
      const { data } = await api.get<Cluster[]>('/platform/tdm/clusters', {
         signal: clusterRequest.signal,
      });
      if (!clusterRequest.signal.aborted) clusters.value = data;
   } catch (failure) {
      if (!clusterRequest.signal.aborted)
         clusterError.value = extractApiError(failure);
   }
}
async function enqueue(type: Command) {
   if (busy.value || !selected.value) return;
   if (type !== 'decommission' && !canMaintain.value) return;
   const target = tenantId.value;
   const name = selected.value.organization_name;
   const approval = selectedApproval.value;
   let body: Record<string, unknown> = {};
   let question = '';
   if (type === 'restore') {
      if (!isTdmUuid(restoreBackupId.value)) return;
      body = { backup_operation_id: restoreBackupId.value };
      question = `Восстановить организацию «${name}» из выбранной копии? Организация будет переключена на восстановленную базу. Изменения после создания копии в неё не попадут. Доступ на время работ может быть приостановлен.`;
   } else if (type === 'move') {
      if (!canMove.value) return;
      body = { target_cluster_id: targetClusterId.value };
      question = `Перенести базу организации «${name}» в серверную группу «${clusters.value.find((item) => item.id === targetClusterId.value)?.code}»? Доступ на время переноса может быть приостановлен.`;
   } else if (type === 'decommission') {
      if (
         !approval ||
         !canDelete.value ||
         Date.parse(approval.expires_at) <= Date.now()
      )
         return;
      body = { approval_id: approval.id };
      question = `Необратимо удалить базу «${approval.target.database_name}» организации «${name}» по согласованной заявке «${approval.reference}»? Проверьте, что выбрана именно нужная база.`;
   }
   if (
      question &&
      !(await confirmAction(question, {
         title: TDM_OPERATION_LABELS[type],
         confirmLabel:
            type === 'decommission'
               ? 'Удалить согласованную базу'
               : 'Поставить задание в очередь',
         tone: type === 'decommission' ? 'danger' : 'default',
      }))
   )
      return;
   if (target !== tenantId.value || busy.value) return;
   if (
      type === 'decommission' &&
      (selectedApproval.value?.id !== approval?.id ||
         !canDelete.value ||
         Date.parse(approval!.expires_at) <= Date.now())
   )
      return;
   request = new AbortController();
   const current = request;
   busy.value = true;
   error.value = '';
   success.value = '';
   try {
      await api.post(`/platform/tdm/tenants/${target}/${type}`, body, {
         signal: current.signal,
         headers: { 'Idempotency-Key': crypto.randomUUID() },
      });
      if (current.signal.aborted) return;
      success.value = `Задание «${TDM_OPERATION_LABELS[type]}» принято. Следите за его выполнением в истории.`;
      selectedApproval.value = null;
      approvalRefresh.value += 1;
      refreshKey.value += 1;
      section.value = 'history';
      void loadOrganizations();
   } catch (failure) {
      if (!current.signal.aborted)
         error.value = `${extractApiError(failure)} Перед повторной отправкой проверьте историю заданий.`;
   } finally {
      if (request === current) busy.value = false;
   }
}
function journalChanged() {
   selectedApproval.value = null;
   approvalRefresh.value += 1;
   void loadOrganizations();
}
onMounted(() => {
   void loadOrganizations();
   void loadClusters();
});
onBeforeUnmount(() => {
   request?.abort();
   clusterRequest.abort();
});
</script>

<template>
   <section class="tdm-admin" aria-label="Базы организаций">
      <header class="tdm-admin__header">
         <div>
            <p class="tdm-admin__eyebrow">Администрирование платформы</p>
            <h1>Базы организаций</h1>
            <p class="tdm-admin__description">
               У каждой организации своя база с рабочими данными. Здесь оператор
               платформы обслуживает эти базы, создаёт копии и разбирает ошибки.
            </p>
         </div>
      </header>
      <section class="tdm-admin__panel" aria-labelledby="tdm-context-title">
         <header class="tdm-admin__panel-heading">
            <div>
               <h2 id="tdm-context-title">С какой организацией работаем?</h2>
               <p>
                  Выберите организацию по названию. Все действия ниже относятся
                  только к ней.
               </p>
            </div>
            <button
               class="button tdm-admin__button tdm-admin__button--secondary"
               type="button"
               :disabled="organizationsLoading || busy"
               @click="loadOrganizations"
            >
               <span>Обновить сведения</span>
            </button>
         </header>
         <div class="tdm-admin__field">
            <span>Организация для обслуживания</span
            ><CustomSelect
               :model-value="tenantId"
               :options="organizationOptions"
               accessible-label="Организация для обслуживания"
               placeholder="Найдите организацию по названию…"
               filter
               remote-filter
               show-clear
               :loading="organizationsLoading"
               :disabled="busy"
               fluid
               @filter="filter"
               @update:model-value="choose"
            />
         </div>
         <p
            v-if="organizationsError"
            class="tdm-admin__notice tdm-admin__notice--error"
            role="alert"
         >
            {{ organizationsError }}
         </p>
         <p v-if="moreOrganizations">
            Показаны первые 50 организаций. Уточните название в поиске.
         </p>
         <div v-if="selected" class="tdm-admin__context">
            <div>
               <h3>{{ selected.organization_name }}</h3>
               <p>
                  {{
                     selected.organization_active
                        ? 'Организация активна'
                        : 'Организация деактивирована'
                  }}
                  · {{ placementLabel(selected.placement_status) }}
               </p>
               <p
                  v-if="selected.cluster_active === false"
                  class="tdm-admin__notice tdm-admin__notice--error"
               >
                  Серверная группа отключена. Обслуживание сейчас недоступно.
               </p>
               <p>
                  Состояние взято из реестра размещений. Для проверки
                  фактического подключения запустите «Проверить базу».
               </p>
            </div>
            <TdmDisclosure title="Технические сведения размещения"
               ><p>Идентификатор организации: {{ tenantId }}</p>
               <p>
                  База данных: {{ selected.database_name || 'Не назначена' }}
               </p>
               <p>
                  Серверная группа:
                  {{ selected.cluster_code || 'Не назначена' }}
               </p>
               <p>
                  Состояние в реестре:
                  {{ selected.placement_status || 'Нет размещения' }}
               </p>
               <p>
                  Изменено в реестре: {{ formatTdmDate(selected.updated_at) }}
               </p></TdmDisclosure
            >
         </div>
         <p v-else-if="!organizationsLoading && !organizationsError">
            Организация ещё не выбрана. Можно посмотреть общую историю заданий;
            для обслуживания сначала выберите организацию.
         </p>
      </section>
      <nav class="tdm-admin__sections" aria-label="Разделы управления базами">
         <button
            v-for="item in sections"
            :key="item.value"
            class="button tdm-admin__section"
            :class="{ 'tdm-admin__section--active': section === item.value }"
            type="button"
            :aria-pressed="section === item.value"
            :disabled="busy"
            @click="section = item.value"
         >
            <span>{{ item.label }}</span>
         </button>
      </nav>
      <p
         v-if="error"
         class="tdm-admin__notice tdm-admin__notice--error"
         role="alert"
      >
         {{ error }}
      </p>
      <p
         v-if="success"
         class="tdm-admin__notice tdm-admin__notice--success"
         role="status"
      >
         {{ success }}
      </p>
      <template v-if="section === 'maintenance'">
         <section class="tdm-admin__panel">
            <h2>Проверка и резервные копии</h2>
            <p>
               Эти действия нужны для проверки настроек и подготовки к
               восстановлению. Обычным сотрудникам организации заходить сюда не
               требуется.
            </p>
            <p v-if="selected && !canMaintain">
               Дождитесь готовности базы и доступности серверной группы. При
               ошибке откройте историю заданий.
            </p>
            <div class="tdm-admin__action-list">
               <article>
                  <h3>Проверить базу</h3>
                  <p>
                     Проверяет подключение, структуру базы и настройки доступа.
                     Результат появится в истории заданий.
                  </p>
                  <button
                     class="button button--primary"
                     type="button"
                     :disabled="!canMaintain || busy"
                     @click="enqueue('validate')"
                  >
                     <span>Проверить базу</span>
                  </button>
               </article>
               <article>
                  <h3>Создать резервную копию</h3>
                  <p>
                     Сохраняет копию данных для последующего восстановления. Для
                     выполнения должно быть настроено хранилище копий.
                  </p>
                  <button
                     class="button tdm-admin__button tdm-admin__button--secondary"
                     type="button"
                     :disabled="!canMaintain || busy"
                     @click="enqueue('backup')"
                  >
                     <span>Создать резервную копию</span>
                  </button>
               </article>
            </div>
         </section>
      </template>
      <template v-else-if="section === 'recovery'">
         <section class="tdm-admin__panel">
            <h2>Восстановить данные из копии</h2>
            <p>
               Организация переключится на базу из выбранной копии. Изменения
               после создания копии в восстановленную базу не попадут. Доступ на
               время работ может быть приостановлен.
            </p>
            <template v-if="selected"
               ><TdmOperationPicker
                  v-model="restoreBackupId"
                  :tenant-id="tenantId"
                  kind="backup"
                  label="Резервная копия для восстановления"
                  :disabled="busy"
               /><button
                  class="button tdm-admin__button"
                  type="button"
                  :disabled="
                     !canMaintain || !isTdmUuid(restoreBackupId) || busy
                  "
                  @click="enqueue('restore')"
               >
                  <span>Восстановить из выбранной копии</span>
               </button></template
            >
            <p v-else>Сначала выберите организацию.</p>
         </section>
         <section class="tdm-admin__panel">
            <h2>Перенести базу на другой сервер</h2>
            <p>
               Перенос меняет место хранения данных организации. Это техническая
               работа оператора; она не объединяет организации. Во время
               переноса доступ может быть приостановлен.
            </p>
            <template v-if="selected"
               ><div class="tdm-admin__field">
                  <span>Куда перенести</span
                  ><CustomSelect
                     v-model="targetClusterId"
                     :options="clusterOptions"
                     accessible-label="Серверная группа назначения"
                     placeholder="Выберите другую серверную группу"
                     :disabled="busy"
                     fluid
                  />
               </div>
               <p v-if="clusterError" role="alert">{{ clusterError }}</p>
               <p
                  v-else-if="
                     !clusters.some(
                        (item) =>
                           item.is_active && item.id !== selected?.cluster_id
                     )
                  "
               >
                  Другой доступной серверной группы нет. Сначала подготовьте её
                  в настройках инфраструктуры.
               </p>
               <button
                  class="button tdm-admin__button"
                  type="button"
                  :disabled="!canMove || busy"
                  @click="enqueue('move')"
               >
                  <span>Перенести базу</span>
               </button></template
            >
            <p v-else>Сначала выберите организацию.</p>
         </section>
      </template>
      <template v-else-if="section === 'protection'">
         <section class="tdm-admin__panel">
            <h2>Защита данных и удаление</h2>
            <p>
               Запрет защищает базу от физического удаления. Удаление
               выполняется отдельно, после заявки и согласования другим
               оператором. Отключение продукта не требует удаления базы.
            </p>
            <ol class="tdm-admin__steps">
               <li>
                  Проверьте действующие запреты и выберите, какую базу нужно
                  удалить.
               </li>
               <li>
                  Выберите завершённую резервную копию или перенос и создайте
                  заявку с основанием.
               </li>
               <li>
                  Другой оператор проверяет и согласовывает заявку под своей
                  учётной записью.
               </li>
               <li>
                  Инициатор выбирает согласованную заявку и отдельно запускает
                  удаление.
               </li>
            </ol>
            <p v-if="!selected">
               Для просмотра запретов и заявок выберите организацию.
            </p>
         </section>
         <template v-if="selected">
            <TDMLegalHolds
               :tenant-id="tenantId"
               @changed="selectedApproval = null"
            />
            <section class="tdm-admin__panel">
               <h2>Какую базу готовим к удалению?</h2>
               <label class="tdm-admin__field tdm-admin__source-toggle"
                  ><input
                     v-model="sourceDatabase"
                     type="checkbox"
                     :disabled="busy"
                  /><span
                     >Старую базу, оставшуюся после успешного переноса</span
                  ></label
               >
               <p>
                  {{
                     sourceDatabase
                        ? 'Рабочая база организации остаётся на новом месте. Удаляется только прежняя база, указанная в завершённом переносе.'
                        : 'Будет удалена текущая база организации. Для этого организация должна быть деактивирована.'
                  }}
               </p>
               <p
                  v-if="!sourceDatabase && selected.organization_active"
                  class="tdm-admin__notice tdm-admin__notice--error"
               >
                  Организация активна. Подготовка заявки на удаление текущей
                  базы сейчас недоступна.
               </p>
               <TdmOperationPicker
                  v-model="deletionBackupId"
                  :tenant-id="tenantId"
                  :kind="sourceDatabase ? 'move' : 'backup'"
                  :label="
                     sourceDatabase
                        ? 'Завершённый перенос старой базы'
                        : 'Резервная копия удаляемой базы'
                  "
                  :disabled="busy"
               />
            </section>
            <TDMDeletionApprovals
               :tenant-id="tenantId"
               :backup-operation-id="deletionBackupId"
               :source-database="sourceDatabase"
               :refresh-key="approvalRefresh"
               :request-disabled="
                  !sourceDatabase && selected.organization_active
               "
               @select="selectedApproval = $event"
               @changed="selectedApproval = null"
            />
            <section class="tdm-admin__panel tdm-admin__panel--danger">
               <h2>Запустить согласованное удаление</h2>
               <p>
                  Это необратимое действие. Наличие резервной копии и
                  согласования не запускает его автоматически.
               </p>
               <div
                  v-if="selectedApproval"
                  class="tdm-admin__governance-record"
               >
                  <strong>Заявка {{ selectedApproval.reference }}</strong>
                  <p>
                     Будет удалена база:
                     {{ selectedApproval.target.database_name }}
                  </p>
                  <p>
                     {{
                        selectedApproval.target.source_database
                           ? 'Старая база после переноса'
                           : 'Текущая база организации'
                     }}
                  </p>
               </div>
               <p v-else>
                  Сначала выберите согласованную заявку в списке выше.
               </p>
               <button
                  class="button tdm-admin__button tdm-admin__button--danger"
                  type="button"
                  :disabled="!canDelete || busy"
                  @click="enqueue('decommission')"
               >
                  <span>Удалить базу по согласованной заявке</span>
               </button>
            </section>
         </template>
      </template>
      <TdmOperationJournal
         v-else
         :tenant-id="tenantId"
         :refresh-key="refreshKey"
         @changed="journalChanged"
      />
   </section>
</template>
