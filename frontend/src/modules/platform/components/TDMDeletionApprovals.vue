<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import TdmDisclosure from './TdmDisclosure.vue';
import { useAuthStore } from '@/stores/auth';
import { useTdmRegistryList } from '../composables/useTdmRegistryList';
import {
   formatTdmDate,
   isTdmUuid,
   type DeletionApproval,
} from '../types/tdmGovernance';

const props = defineProps<{
   tenantId: string;
   backupOperationId: string;
   sourceDatabase: boolean;
   refreshKey: number;
   requestDisabled?: boolean;
}>();
const emit = defineEmits<{
   select: [approval: DeletionApproval];
   changed: [];
}>();
const auth = useAuthStore();
const { items, loading, error, hasMore, load, loadMore } =
   useTdmRegistryList<DeletionApproval>(
      () => props.tenantId,
      'deletion-approvals'
   );
const reference = ref('');
const reason = ref('');
const localNow = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
   .toISOString()
   .slice(0, 16);
const retentionNotBefore = ref(localNow);
const busy = ref(false);
const success = ref('');
const canRequest = computed(
   () =>
      !props.requestDisabled &&
      isTdmUuid(props.tenantId) &&
      isTdmUuid(props.backupOperationId) &&
      reference.value.trim().length >= 8 &&
      reason.value.trim().length >= 8 &&
      Number.isFinite(new Date(retentionNotBefore.value).getTime())
);
const labels: Record<DeletionApproval['status'], string> = {
   pending: 'Ожидает решения',
   approved: 'Согласована',
   rejected: 'Отклонена',
   revoked: 'Отозвана',
   executing: 'Удаление начато',
   executed: 'Исполнена',
};
watch(
   () => props.tenantId,
   () => {
      success.value = '';
      reference.value = '';
      reason.value = '';
      emit('changed');
   }
);
watch(
   () => props.refreshKey,
   () => {
      void load();
   }
);

function selectApproval(approval: DeletionApproval) {
   emit('select', approval);
   success.value =
      'Заявка выбрана. Проверьте название базы в разделе запуска удаления ниже.';
}

function canSelect(approval: DeletionApproval) {
   return (
      approval.status === 'approved' &&
      approval.requested_by === auth.user?.id &&
      !approval.operation_id &&
      new Date(approval.expires_at).getTime() > Date.now()
   );
}

async function act(
   approval?: DeletionApproval,
   decision?: 'approve' | 'reject' | 'revoke'
) {
   if (
      busy.value ||
      reason.value.trim().length < 8 ||
      (!approval && !canRequest.value)
   )
      return;
   const target = props.tenantId;
   busy.value = true;
   error.value = '';
   success.value = '';
   try {
      const base = `/platform/tdm/tenants/${target}/deletion-approvals`;
      if (approval && decision) {
         await api.post(`${base}/${approval.id}/decision`, {
            decision,
            reason: reason.value.trim(),
         });
      } else {
         await api.post(
            base,
            {
               reference: reference.value.trim(),
               reason: reason.value.trim(),
               backup_operation_id: props.backupOperationId,
               source_database: props.sourceDatabase,
               retention_not_before: new Date(
                  retentionNotBefore.value
               ).toISOString(),
            },
            { headers: { 'Idempotency-Key': crypto.randomUUID() } }
         );
      }
      if (target === props.tenantId) {
         success.value = approval
            ? 'Решение сохранено.'
            : 'Заявка создана. Требуется решение другого оператора.';
         emit('changed');
         await load();
      }
   } catch (failure) {
      if (target === props.tenantId) error.value = extractApiError(failure);
   } finally {
      busy.value = false;
   }
}
</script>

<template>
   <section class="tdm-admin__panel" aria-labelledby="tdm-approvals-title">
      <div class="tdm-admin__panel-heading">
         <div>
            <h2 id="tdm-approvals-title">Согласования удаления</h2>
            <p>
               Заявка действует 24 часа и закрепляет конкретную базу и копию.
               Каждый оператор входит под своей учётной записью.
            </p>
         </div>
         <button
            type="button"
            class="button tdm-admin__button tdm-admin__button--secondary"
            :disabled="loading || !isTdmUuid(tenantId)"
            @click="load"
         >
            <span>Обновить заявки</span>
         </button>
      </div>
      <p v-if="!isTdmUuid(tenantId)">Выберите организацию в начале страницы.</p>
      <template v-else>
         <p v-if="error" role="alert">{{ error }}</p>
         <p v-if="success" role="status">{{ success }}</p>
         <p>
            Для новой заявки используются выбранные выше база и подтверждающая
            копия. Создание заявки само по себе ничего не удаляет.
         </p>
         <div class="tdm-admin__form-grid">
            <label class="tdm-admin__field">
               <span>Номер основания</span>
               <input
                  v-model="reference"
                  type="text"
                  minlength="8"
                  maxlength="160"
                  :disabled="busy"
               />
            </label>
            <label class="tdm-admin__field">
               <span>Разрешить удаление не ранее (ваш часовой пояс)</span>
               <input
                  v-model="retentionNotBefore"
                  type="datetime-local"
                  :disabled="busy"
               />
            </label>
            <label class="tdm-admin__field">
               <span
                  >Обоснование заявки или текущего решения — минимум 8
                  символов</span
               >
               <input
                  v-model="reason"
                  type="text"
                  minlength="8"
                  maxlength="1000"
                  :disabled="busy"
               />
            </label>
         </div>
         <button
            type="button"
            class="button button--primary"
            :disabled="busy || !canRequest"
            @click="act()"
         >
            <span>Создать заявку на согласование</span>
         </button>
         <p v-if="loading" role="status">Загрузка заявок…</p>
         <p v-else-if="!items.length">Заявок пока нет.</p>
         <article
            v-for="approval in items"
            :key="approval.id"
            class="tdm-admin__governance-record"
         >
            <h3>{{ approval.reference }} — {{ labels[approval.status] }}</h3>
            <p>{{ approval.reason }}</p>
            <p>
               База: {{ approval.target.database_name }} ·
               {{
                  approval.target.source_database
                     ? 'исходная после переноса'
                     : 'текущая'
               }}
            </p>
            <p>
               Инициатор:
               {{
                  approval.requested_by === auth.user?.id
                     ? 'Вы'
                     : 'Другой оператор'
               }}
               · Согласование:
               {{
                  approval.approved_by ? 'решение записано' : 'ещё не получено'
               }}
            </p>
            <p>
               Удаление не ранее
               {{ formatTdmDate(approval.retention_not_before) }} · Срок заявки
               до {{ formatTdmDate(approval.expires_at) }}
            </p>
            <p v-if="approval.approved_reason">
               Решение: {{ approval.approved_reason }}
            </p>
            <p v-if="approval.close_reason">
               Причина закрытия: {{ approval.close_reason }}
            </p>
            <p v-if="approval.operation_id">
               Задание удаления уже создано. Его состояние, повтор и отмена
               доступны в истории заданий.
            </p>
            <TdmDisclosure title="Технические сведения согласования"
               ><p>Копия: {{ approval.target.backup_operation_id }}</p>
               <p>Инициатор: {{ approval.requested_by }}</p>
               <p>
                  Согласовавший оператор:
                  {{ approval.approved_by || 'Не назначен' }}
               </p>
               <p v-if="approval.operation_id">
                  Задание: {{ approval.operation_id }}
               </p></TdmDisclosure
            >
            <div class="tdm-admin__governance-actions">
               <template
                  v-if="
                     approval.status === 'pending' &&
                     approval.requested_by !== auth.user?.id
                  "
               >
                  <button
                     type="button"
                     class="button button--primary"
                     :disabled="busy || reason.trim().length < 8"
                     @click="act(approval, 'approve')"
                  >
                     <span>Согласовать от своего имени</span>
                  </button>
                  <button
                     type="button"
                     class="button tdm-admin__button tdm-admin__button--secondary"
                     :disabled="busy || reason.trim().length < 8"
                     @click="act(approval, 'reject')"
                  >
                     <span>Отклонить</span>
                  </button>
               </template>
               <button
                  v-if="
                     approval.status === 'pending' ||
                     approval.status === 'approved'
                  "
                  type="button"
                  class="button tdm-admin__button tdm-admin__button--secondary"
                  :disabled="busy || reason.trim().length < 8"
                  @click="act(approval, 'revoke')"
               >
                  <span>Отозвать</span>
               </button>
               <button
                  v-if="canSelect(approval)"
                  type="button"
                  class="button tdm-admin__button tdm-admin__button--secondary"
                  :disabled="busy"
                  @click="selectApproval(approval)"
               >
                  <span>Выбрать для запуска</span>
               </button>
            </div>
         </article>
         <button
            v-if="hasMore"
            type="button"
            class="button tdm-admin__button tdm-admin__button--secondary"
            :disabled="loading"
            @click="loadMore"
         >
            <span>Показать ещё заявки</span>
         </button>
      </template>
   </section>
</template>
