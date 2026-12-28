<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';

import { api, extractApiError } from '@/core/api';
import '@/scss/components/TDMAdminPage.scss';

type OperationStatus =
   'queued' | 'running' | 'retry' | 'succeeded' | 'failed' | 'cancelled';
type OperationType =
   'validate' | 'backup' | 'restore' | 'move' | 'decommission';

interface TDMOperation {
   id: string;
   tenant_id: string;
   placement_id: string;
   operation_type: string;
   status: OperationStatus;
   attempt_count: number;
   max_attempts: number;
   requested_by: string | null;
   correlation_id: string | null;
   error_code: string | null;
   error_message: string | null;
   created_at: string;
   started_at: string | null;
   completed_at: string | null;
}

const operations = ref<TDMOperation[]>([]);
const tenantId = ref('');
const backupOperationId = ref('');
const targetClusterId = ref('');
const approvalReference = ref('');
const approverToken = ref('');
const sourceDatabase = ref(false);
const statusFilter = ref<OperationStatus | ''>('');
const loading = ref(false);
const busyAction = ref('');
const errorMessage = ref('');
const successMessage = ref('');

const statusOptions: { value: OperationStatus | ''; label: string }[] = [
   { value: '', label: 'Все состояния' },
   { value: 'queued', label: 'В очереди' },
   { value: 'running', label: 'Выполняется' },
   { value: 'retry', label: 'Повтор' },
   { value: 'succeeded', label: 'Успешно' },
   { value: 'failed', label: 'Ошибка' },
   { value: 'cancelled', label: 'Отменено' },
];

const canSubmitTenantOperation = computed(() =>
   /^[0-9a-f-]{36}$/i.test(tenantId.value.trim())
);
const canRestore = computed(
   () =>
      canSubmitTenantOperation.value &&
      /^[0-9a-f-]{36}$/i.test(backupOperationId.value.trim())
);
const canMove = computed(
   () =>
      canSubmitTenantOperation.value &&
      /^[0-9a-f-]{36}$/i.test(targetClusterId.value.trim())
);
const canDecommission = computed(
   () =>
      canRestore.value &&
      approvalReference.value.trim().length >= 8 &&
      approverToken.value.trim().length > 20
);

function clearMessages() {
   errorMessage.value = '';
   successMessage.value = '';
}

function formatDate(value: string | null) {
   return value ? new Date(value).toLocaleString('ru-RU') : '—';
}

function statusLabel(value: OperationStatus) {
   return statusOptions.find((item) => item.value === value)?.label ?? value;
}

function operationLabel(value: string) {
   const labels: Record<string, string> = {
      provision: 'Создание БД',
      migrate: 'Миграция',
      validate: 'Проверка',
      backup: 'Резервная копия',
      restore: 'Восстановление',
      move: 'Перенос',
      decommission: 'Вывод из эксплуатации',
      deactivate_membership: 'Деактивация участника',
   };
   return labels[value] ?? value;
}

async function loadOperations() {
   loading.value = true;
   try {
      const { data } = await api.get<TDMOperation[]>(
         '/platform/tdm/operations',
         {
            params: {
               limit: 100,
               ...(statusFilter.value ? { status: statusFilter.value } : {}),
            },
         }
      );
      operations.value = data;
   } catch (error) {
      errorMessage.value = extractApiError(error);
   } finally {
      loading.value = false;
   }
}

async function enqueueOperation(type: OperationType) {
   if (!canSubmitTenantOperation.value) return;
   if (
      type === 'decommission' &&
      !window.confirm(
         'Операция необратимо удалит текущую Tenant DB после проверки резервной копии. Продолжить?'
      )
   )
      return;
   if (busyAction.value) return;
   clearMessages();
   busyAction.value = type;
   const headers: Record<string, string> = {
      'Idempotency-Key': crypto.randomUUID(),
   };
   let body: Record<string, unknown> = {};

   if (type === 'restore') {
      body = { backup_operation_id: backupOperationId.value.trim() };
   } else if (type === 'move') {
      body = { target_cluster_id: targetClusterId.value.trim() };
   } else if (type === 'decommission') {
      body = {
         backup_operation_id: backupOperationId.value.trim(),
         approval_reference: approvalReference.value.trim(),
         retention_confirmed: true,
         legal_hold_cleared: true,
         source_database: sourceDatabase.value,
      };
      headers['X-TDM-Approver-Authorization'] =
         `Bearer ${approverToken.value.trim()}`;
   }

   try {
      await api.post(
         `/platform/tdm/tenants/${tenantId.value.trim()}/${type}`,
         body,
         { headers }
      );
      successMessage.value = `Операция «${operationLabel(type)}» поставлена в очередь.`;
      await loadOperations();
   } catch (error) {
      errorMessage.value = extractApiError(error);
   } finally {
      busyAction.value = '';
   }
}

async function retryOperation(operation: TDMOperation) {
   if (busyAction.value) return;
   clearMessages();
   busyAction.value = operation.id;
   try {
      await api.post(`/platform/tdm/operations/${operation.id}/retry`);
      successMessage.value = 'Операция повторно поставлена в очередь.';
      await loadOperations();
   } catch (error) {
      errorMessage.value = extractApiError(error);
   } finally {
      busyAction.value = '';
   }
}

async function cancelOperation(operation: TDMOperation) {
   if (busyAction.value || !window.confirm('Отменить ожидающую операцию?'))
      return;
   clearMessages();
   busyAction.value = operation.id;
   try {
      await api.post(`/platform/tdm/operations/${operation.id}/cancel`);
      successMessage.value = 'Операция отменена.';
      await loadOperations();
   } catch (error) {
      errorMessage.value = extractApiError(error);
   } finally {
      busyAction.value = '';
   }
}

onMounted(loadOperations);
</script>

<template>
   <section
      class="tdm-admin"
      aria-label="Администрирование Tenant Database Manager"
   >
      <header class="tdm-admin__header">
         <div>
            <p class="tdm-admin__eyebrow">PLATFORM CORE / CONTROL PLANE</p>
            <h1>Tenant Database Manager</h1>
            <p class="tdm-admin__description">
               Управление жизненным циклом баз организаций и журналом фоновых
               операций.
            </p>
         </div>
         <button
            class="tdm-admin__button tdm-admin__button--secondary"
            type="button"
            :disabled="loading"
            @click="loadOperations"
         >
            <i class="pi pi-refresh" aria-hidden="true" />
            Обновить журнал
         </button>
      </header>

      <p
         v-if="errorMessage"
         class="tdm-admin__notice tdm-admin__notice--error"
         role="alert"
      >
         {{ errorMessage }}
      </p>
      <p
         v-if="successMessage"
         class="tdm-admin__notice tdm-admin__notice--success"
         role="status"
      >
         {{ successMessage }}
      </p>

      <section class="tdm-admin__panel" aria-labelledby="tdm-create-title">
         <div class="tdm-admin__panel-heading">
            <div>
               <h2 id="tdm-create-title">Новая операция</h2>
               <p>
                  Операции выполняются Worker асинхронно. Все запросы защищены
                  Idempotency-Key.
               </p>
            </div>
         </div>

         <div class="tdm-admin__form-grid">
            <label class="tdm-admin__field tdm-admin__field--wide">
               <span>UUID организации (Tenant ID)</span>
               <input
                  v-model="tenantId"
                  type="text"
                  autocomplete="off"
                  placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
               />
            </label>
            <label class="tdm-admin__field">
               <span>UUID успешной backup или move operation</span>
               <input
                  v-model="backupOperationId"
                  type="text"
                  autocomplete="off"
                  placeholder="Для restore / decommission"
               />
            </label>
            <label class="tdm-admin__field">
               <span>UUID целевого кластера</span>
               <input
                  v-model="targetClusterId"
                  type="text"
                  autocomplete="off"
                  placeholder="Для move"
               />
            </label>
         </div>

         <div class="tdm-admin__actions">
            <button
               class="tdm-admin__button"
               type="button"
               :disabled="!canSubmitTenantOperation || !!busyAction"
               @click="enqueueOperation('validate')"
            >
               Проверить БД
            </button>
            <button
               class="tdm-admin__button"
               type="button"
               :disabled="!canSubmitTenantOperation || !!busyAction"
               @click="enqueueOperation('backup')"
            >
               Создать backup
            </button>
            <button
               class="tdm-admin__button"
               type="button"
               :disabled="!canRestore || !!busyAction"
               @click="enqueueOperation('restore')"
            >
               Восстановить
            </button>
            <button
               class="tdm-admin__button"
               type="button"
               :disabled="!canMove || !!busyAction"
               @click="enqueueOperation('move')"
            >
               Перенести
            </button>
         </div>

         <div class="tdm-admin__danger-zone">
            <h3>Вывод базы из эксплуатации</h3>
            <p v-if="sourceDatabase">
               Для исходной БД укажите успешную move operation. Текущая БД и
               активность организации не меняются.
            </p>
            <p v-else>
               Организация должна быть деактивирована. Текущая Tenant DB будет
               удалена после проверок.
            </p>
            <p>
               В обоих сценариях требуется отдельное подтверждение второго
               Platform Operator.
            </p>
            <label class="tdm-admin__field tdm-admin__source-toggle">
               <input v-model="sourceDatabase" type="checkbox" />
               <span
                  >Удалить исходную БД после успешного переноса (UUID выше
                  должен ссылаться на move operation)</span
               >
            </label>
            <div class="tdm-admin__form-grid">
               <label class="tdm-admin__field">
                  <span>Ссылка на согласование</span>
                  <input
                     v-model="approvalReference"
                     type="text"
                     autocomplete="off"
                     placeholder="Номер заявки / approval reference"
                  />
               </label>
               <label class="tdm-admin__field">
                  <span>Access token второго оператора</span>
                  <input
                     v-model="approverToken"
                     type="password"
                     autocomplete="off"
                     placeholder="JWT без префикса Bearer"
                  />
               </label>
            </div>
            <button
               class="tdm-admin__button tdm-admin__button--danger"
               type="button"
               :disabled="!canDecommission || !!busyAction"
               @click="enqueueOperation('decommission')"
            >
               Запросить decommission
            </button>
         </div>
      </section>

      <section class="tdm-admin__panel" aria-labelledby="tdm-journal-title">
         <div class="tdm-admin__journal-heading">
            <div>
               <h2 id="tdm-journal-title">Журнал операций</h2>
               <p>{{ operations.length }} записей в текущей выборке</p>
            </div>
            <label class="tdm-admin__filter">
               <span>Состояние</span>
               <select v-model="statusFilter" @change="loadOperations">
                  <option
                     v-for="option in statusOptions"
                     :key="option.value"
                     :value="option.value"
                  >
                     {{ option.label }}
                  </option>
               </select>
            </label>
         </div>

         <div v-if="loading" class="tdm-admin__empty">Загрузка журнала…</div>
         <div v-else-if="!operations.length" class="tdm-admin__empty">
            Операций пока нет.
         </div>
         <div v-else class="tdm-admin__table-wrap">
            <table class="tdm-admin__table">
               <thead>
                  <tr>
                     <th>Операция</th>
                     <th>Tenant</th>
                     <th>Состояние</th>
                     <th>Попытки</th>
                     <th>Создана</th>
                     <th>Завершена</th>
                     <th>Действия</th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="operation in operations" :key="operation.id">
                     <td>
                        <strong>{{
                           operationLabel(operation.operation_type)
                        }}</strong>
                        <small>{{ operation.id }}</small>
                        <small
                           v-if="operation.error_code"
                           class="tdm-admin__error-code"
                           >{{ operation.error_code }}</small
                        >
                        <small
                           v-if="operation.error_message"
                           class="tdm-admin__error-message"
                           >{{ operation.error_message }}</small
                        >
                     </td>
                     <td>
                        <code>{{ operation.tenant_id }}</code>
                     </td>
                     <td>
                        <span
                           class="tdm-admin__status"
                           :class="`tdm-admin__status--${operation.status}`"
                           >{{ statusLabel(operation.status) }}</span
                        >
                     </td>
                     <td>
                        {{ operation.attempt_count }} /
                        {{ operation.max_attempts }}
                     </td>
                     <td>{{ formatDate(operation.created_at) }}</td>
                     <td>{{ formatDate(operation.completed_at) }}</td>
                     <td>
                        <div class="tdm-admin__row-actions">
                           <button
                              v-if="operation.status === 'failed'"
                              class="tdm-admin__text-button"
                              type="button"
                              :disabled="!!busyAction"
                              @click="retryOperation(operation)"
                           >
                              Повторить
                           </button>
                           <button
                              v-if="
                                 ['queued', 'retry'].includes(operation.status)
                              "
                              class="tdm-admin__text-button tdm-admin__text-button--danger"
                              type="button"
                              :disabled="!!busyAction"
                              @click="cancelOperation(operation)"
                           >
                              Отменить
                           </button>
                        </div>
                     </td>
                  </tr>
               </tbody>
            </table>
         </div>
      </section>
   </section>
</template>
