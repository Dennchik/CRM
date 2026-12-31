<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputNumber from 'primevue/inputnumber';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import EntityActivitiesPanel from '@/modules/activities/components/EntityActivitiesPanel.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import CreateLinkedStockDocument from '@/modules/warehouse/components/CreateLinkedStockDocument.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import { confirmAction } from '@/core/confirmation';
import type { Comment, CommentList } from '@/modules/activities/types';
import type {
   Deal,
   DealParticipant,
   DealPayload,
   DealTransition,
   DealTransitionList,
   OrganizationMember,
   ParticipantRole,
   Pipeline,
   PipelineList,
} from '@/modules/deals/types';
import {
   DEAL_STATUS_LABELS,
   displayStageName,
   PARTICIPANT_ROLE_LABELS,
   PARTICIPANT_ROLE_OPTIONS,
} from '@/modules/deals/types';

const route = useRoute();
const router = useRouter();
const dealId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(dealId.value));

const title = ref('');
const archivedAt = ref<string | null>(null);
const isArchived = computed(() => archivedAt.value !== null);
const pipelineId = ref<string | null>(null);
const stageId = ref<string | null>(null);
const amount = ref<number | null>(null);
const expectedCloseDate = ref('');
const companyId = ref<string | null>(null);
const contactId = ref<string | null>(null);
const leadId = ref<string | null>(null);
const comment = ref('');
const ownerId = ref<string | null>(null);
const status = ref<string>('open');
const pipelines = ref<Pipeline[]>([]);
const history = ref<DealTransition[]>([]);
const members = ref<OrganizationMember[]>([]);
const participants = ref<DealParticipant[]>([]);
const comments = ref<Comment[]>([]);
const newCommentBody = ref('');
const commentSaving = ref(false);
const newParticipantUserId = ref<string | null>(null);
const newParticipantRole = ref<ParticipantRole>('participant');
const participantSaving = ref(false);
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(true);
const loadError = ref('');
const currentValues = computed(() =>
   JSON.stringify([
      title.value,
      pipelineId.value,
      stageId.value,
      amount.value,
      expectedCloseDate.value,
      companyId.value,
      contactId.value,
      leadId.value,
      comment.value,
      ownerId.value,
   ])
);
const savedValues = ref(currentValues.value);
useUnsavedChanges(
   () =>
      !initialLoading.value &&
      !loadError.value &&
      (currentValues.value !== savedValues.value ||
         Boolean(newCommentBody.value.trim() || newParticipantUserId.value) ||
         newParticipantRole.value !== 'participant')
);

const selectedPipeline = computed(
   () =>
      pipelines.value.find((pipeline) => pipeline.id === pipelineId.value) ??
      null
);
const stageOptions = computed(
   () =>
      selectedPipeline.value?.stages.map((stage) => ({
         ...stage,
         name: displayStageName(stage.name) ?? stage.name,
      })) ?? []
);

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   try {
      const [pipelinesResponse, membersResponse] = await Promise.all([
         api.get<PipelineList>('/pipelines', {
            params: { limit: 200, sort_by: 'created_at', order: 'asc' },
         }),
         api.get<OrganizationMember[]>('/organizations/members'),
      ]);
      pipelines.value = pipelinesResponse.data.items;
      members.value = membersResponse.data;
      if (pipelines.value.length && !pipelineId.value) {
         pipelineId.value = pipelines.value[0].id;
      }
      if (dealId.value) {
         const { data } = await api.get<Deal>(`/deals/${dealId.value}`);
         title.value = data.title;
         archivedAt.value = data.archived_at;
         pipelineId.value = data.pipeline_id;
         if (
            !pipelines.value.some(
               (pipeline) => pipeline.id === data.pipeline_id
            )
         ) {
            const response = await api.get<Pipeline>(
               `/pipelines/${data.pipeline_id}`
            );
            pipelines.value.push(response.data);
         }
         stageId.value = data.stage_id;
         amount.value = data.amount === null ? null : Number(data.amount);
         expectedCloseDate.value = data.expected_close_date ?? '';
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         leadId.value = data.lead_id;
         comment.value = data.comment ?? '';
         ownerId.value = data.owner_id;
         status.value = data.status;
         const [historyResponse, participantsResponse, commentsResponse] =
            await Promise.all([
               api.get<DealTransitionList>(`/deals/${dealId.value}/history`, {
                  params: { limit: 50, order: 'desc' },
               }),
               api.get<DealParticipant[]>(
                  `/deals/${dealId.value}/participants`
               ),
               api.get<CommentList>('/comments', {
                  params: {
                     deal_id: dealId.value,
                     limit: 100,
                     sort_by: 'created_at',
                     order: 'desc',
                  },
               }),
            ]);
         history.value = historyResponse.data.items;
         participants.value = participantsResponse.data;
         comments.value = commentsResponse.data.items;
      }
      savedValues.value = currentValues.value;
   } catch (e) {
      loadError.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
}

onMounted(loadCard);

async function onPipelineChange() {
   // При смене воронки этап из прежней воронки невалиден.
   stageId.value = null;
   if (
      pipelineId.value &&
      !pipelines.value.some((pipeline) => pipeline.id === pipelineId.value)
   ) {
      try {
         const { data } = await api.get<Pipeline>(
            `/pipelines/${pipelineId.value}`
         );
         pipelines.value.push(data);
      } catch (e) {
         error.value = extractApiError(e);
      }
   }
}

function formatDateTime(iso: string): string {
   return new Date(iso).toLocaleString('ru-RU', {
      dateStyle: 'short',
      timeStyle: 'short',
   });
}

async function addParticipant() {
   if (!dealId.value || !newParticipantUserId.value) return;
   const submittedUserId = newParticipantUserId.value;
   const submittedRole = newParticipantRole.value;
   participantSaving.value = true;
   try {
      await api.post(`/deals/${dealId.value}/participants`, {
         user_id: submittedUserId,
         role: submittedRole,
      });
      const { data } = await api.get<DealParticipant[]>(
         `/deals/${dealId.value}/participants`
      );
      participants.value = data;
      if (
         newParticipantUserId.value === submittedUserId &&
         newParticipantRole.value === submittedRole
      ) {
         newParticipantUserId.value = null;
         newParticipantRole.value = 'participant';
      }
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      participantSaving.value = false;
   }
}

async function removeParticipant(participantId: string) {
   if (!dealId.value) return;
   const participant = participants.value.find(
      (item) => item.id === participantId
   );
   if (
      !(await confirmAction(
         `Исключить ${participant?.user_name ?? 'сотрудника'} из команды сделки?`,
         { confirmLabel: 'Исключить', tone: 'danger' }
      ))
   )
      return;
   participantSaving.value = true;
   try {
      await api.delete(`/deals/${dealId.value}/participants/${participantId}`);
      participants.value = participants.value.filter(
         (p) => p.id !== participantId
      );
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      participantSaving.value = false;
   }
}

async function addComment() {
   if (!dealId.value) return;
   const submittedBody = newCommentBody.value;
   const body = submittedBody.trim();
   if (!body) return;
   commentSaving.value = true;
   try {
      await api.post('/comments', { body, deal_id: dealId.value });
      const { data } = await api.get<CommentList>('/comments', {
         params: {
            deal_id: dealId.value,
            limit: 100,
            sort_by: 'created_at',
            order: 'desc',
         },
      });
      comments.value = data.items;
      if (newCommentBody.value === submittedBody) newCommentBody.value = '';
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      commentSaving.value = false;
   }
}

async function removeComment(commentId: string) {
   if (
      !(await confirmAction('Удалить комментарий?', {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
   commentSaving.value = true;
   try {
      await api.delete(`/comments/${commentId}`);
      comments.value = comments.value.filter((c) => c.id !== commentId);
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      commentSaving.value = false;
   }
}

async function submit() {
   if (initialLoading.value || loadError.value || isArchived.value) return;
   error.value = '';
   if (!stageId.value) {
      error.value = 'Выберите этап воронки.';
      return;
   }
   loading.value = true;
   const submittedValues = currentValues.value;
   const payload: DealPayload = {
      title: title.value,
      stage_id: stageId.value,
      amount: amount.value === null ? null : String(amount.value),
      expected_close_date: expectedCloseDate.value || null,
      company_id: companyId.value,
      contact_id: contactId.value,
      lead_id: leadId.value,
      comment: comment.value || null,
      owner_id: ownerId.value,
   };
   try {
      if (dealId.value) {
         await api.patch(`/deals/${dealId.value}`, payload);
      } else {
         await api.post('/deals', payload);
      }
      savedValues.value = submittedValues;
      await router.push({ name: 'deals' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="deal-form">
      <h1 class="deal-form__title">
         {{ isEdit ? 'Карточка сделки' : 'Новая сделка' }}
      </h1>
      <div class="deal-form__body" :aria-busy="initialLoading">
         <p
            v-if="!initialLoading && !loadError && !pipelines.length"
            class="deal-form__hint"
         >
            Нет ни одной воронки. Сначала создайте воронку на странице
            <RouterLink class="deal-form__link" :to="{ name: 'pipelines' }"
               >«Воронки продаж»</RouterLink
            >.
         </p>
         <div v-if="loadError" role="alert">
            <p>{{ loadError }}</p>
            <button
               class="button button--primary"
               type="button"
               @click="loadCard"
            >
               <span>Повторить загрузку</span>
            </button>
         </div>
         <form
            v-else-if="!initialLoading"
            class="deal-form__form"
            @submit.prevent="submit"
         >
            <p v-if="error" role="alert" class="deal-form__error">
               {{ error }}
            </p>
            <label class="deal-form__field">
               <span class="deal-form__label">Название *</span>
               <InputText v-model="title" required fluid />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Воронка</span>
               <EntitySelect
                  v-model="pipelineId"
                  endpoint="/pipelines"
                  label-field="name"
                  sort-by="created_at"
                  accessible-label="Воронка сделки"
                  placeholder="Выберите воронку"
                  @update:model-value="onPipelineChange"
               />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Этап *</span>
               <CustomSelect
                  v-model="stageId"
                  accessible-label="Этап сделки"
                  required
                  :options="stageOptions"
                  option-label="name"
                  option-value="id"
                  :disabled="!pipelineId"
                  placeholder="Выберите этап"
                  fluid
               />
            </label>
            <p v-if="isEdit" class="deal-form__status">
               Статус:
               <span
                  class="deal-form__badge"
                  :class="`deal-form__badge--${status}`"
               >
                  {{
                     DEAL_STATUS_LABELS[
                        status as keyof typeof DEAL_STATUS_LABELS
                     ] ?? status
                  }}
               </span>
               — определяется этапом (этапы «Закрыта успешно» / «Закрыта без
               сделки» закрывают сделку).
            </p>
            <div class="deal-form__row">
               <label class="deal-form__field">
                  <span class="deal-form__label">Сумма</span>
                  <InputNumber
                     v-model="amount"
                     :min="0"
                     :max-fraction-digits="2"
                     fluid
                  />
               </label>
               <label class="deal-form__field">
                  <span class="deal-form__label">Ожидаемая дата закрытия</span>
                  <InputText v-model="expectedCloseDate" type="date" fluid />
               </label>
            </div>
            <label class="deal-form__field">
               <span class="deal-form__label">Компания</span>
               <EntitySelect
                  v-model="companyId"
                  endpoint="/companies"
                  label-field="name"
                  sort-by="name"
                  accessible-label="Компания сделки"
                  placeholder="Не выбрана"
                  show-clear
               />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Контакт</span>
               <EntitySelect
                  v-model="contactId"
                  endpoint="/contacts"
                  label-field="full_name"
                  sort-by="full_name"
                  accessible-label="Контакт сделки"
                  placeholder="Не выбран"
                  show-clear
               />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Лид</span>
               <EntitySelect
                  v-model="leadId"
                  endpoint="/leads"
                  label-field="title"
                  sort-by="created_at"
                  accessible-label="Лид сделки"
                  placeholder="Не выбран"
                  show-clear
               />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Комментарий</span>
               <Textarea v-model="comment" rows="4" fluid />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Ответственный</span>
               <CustomSelect
                  v-model="ownerId"
                  accessible-label="Ответственный за сделку"
                  :options="members"
                  option-label="full_name"
                  option-value="user_id"
                  placeholder="Не назначен"
                  show-clear
                  fluid
               />
            </label>
            <div class="deal-form__actions">
               <button
                  class="button button--primary"
                  type="submit"
                  :disabled="
                     !pipelines.length ||
                     loading ||
                     initialLoading ||
                     isArchived
                  "
                  :aria-busy="loading || initialLoading"
               >
                  <span>{{ isEdit ? 'Сохранить' : 'Создать' }}</span>
                  <i
                     v-if="loading || initialLoading"
                     class="pi pi-spin pi-spinner"
                     aria-hidden="true"
                  ></i>
               </button>
               <ArchiveRestoreAction
                  v-if="isEdit"
                  v-model:archived-at="archivedAt"
                  endpoint="/deals"
                  :entity-id="dealId"
                  entity-name="сделку"
               />
               <button
                  class="button button--primary"
                  type="button"
                  @click="router.push({ name: 'deals' })"
               >
                  <span>Отмена</span>
               </button>
            </div>
         </form>
         <ContentPreloader
            :loading="initialLoading"
            overlay
            label="Загрузка карточки…"
         />
      </div>
      <section
         v-if="isEdit && !initialLoading && !loadError"
         class="deal-participants"
      >
         <h2 class="deal-participants__title">Команда сделки</h2>
         <ul v-if="participants.length" class="deal-participants__list">
            <li
               v-for="participant in participants"
               :key="participant.id"
               class="deal-participants__item"
            >
               <span class="deal-participants__name">
                  {{ participant.user_name ?? 'Сотрудник' }}
               </span>
               <span
                  class="deal-participants__role"
                  :class="`deal-participants__role--${participant.role}`"
               >
                  {{ PARTICIPANT_ROLE_LABELS[participant.role] }}
               </span>
               <button
                  class="button button--primary"
                  type="button"
                  :aria-label="`Исключить ${participant.user_name ?? 'сотрудника'} из команды сделки`"
                  :disabled="participantSaving"
                  @click="removeParticipant(participant.id)"
               >
                  <span>Исключить</span>
               </button>
            </li>
         </ul>
         <p v-else class="deal-participants__empty">
            Пока нет участников и наблюдателей.
         </p>
         <div class="deal-participants__add">
            <CustomSelect
               v-model="newParticipantUserId"
               accessible-label="Сотрудник для команды сделки"
               :options="members"
               option-label="full_name"
               option-value="user_id"
               placeholder="Сотрудник"
               fluid
            />
            <CustomSelect
               v-model="newParticipantRole"
               accessible-label="Роль сотрудника в сделке"
               :options="PARTICIPANT_ROLE_OPTIONS"
               option-label="label"
               option-value="value"
               class="deal-participants__role-select"
            />
            <button
               class="button button--primary"
               type="button"
               @click="addParticipant"
               :disabled="
                  !newParticipantUserId ||
                  participantSaving ||
                  participantSaving
               "
               :aria-busy="participantSaving"
            >
               <span>Добавить</span>
               <i
                  v-if="participantSaving"
                  class="pi pi-spin pi-spinner"
                  aria-hidden="true"
               ></i>
            </button>
         </div>
      </section>
      <section
         v-if="isEdit && !initialLoading && !loadError"
         class="deal-comments"
      >
         <h2 class="deal-comments__title">Обсуждение</h2>
         <ul v-if="comments.length" class="deal-comments__list">
            <li
               v-for="comment in comments"
               :key="comment.id"
               class="deal-comments__item"
            >
               <p class="deal-comments__body">{{ comment.body }}</p>
               <p class="deal-comments__meta">
                  {{ formatDateTime(comment.created_at) }}
                  <template v-if="comment.author_name">
                     · {{ comment.author_name }}</template
                  >
                  <button
                     class="button button--primary deal-comments__delete"
                     type="button"
                     :aria-label="`Удалить комментарий ${comment.author_name ?? ''} от ${formatDateTime(comment.created_at)}`"
                     :disabled="commentSaving"
                     @click="removeComment(comment.id)"
                  >
                     <span>Удалить</span>
                  </button>
               </p>
            </li>
         </ul>
         <p v-else class="deal-comments__empty">Комментариев пока нет.</p>
         <div class="deal-comments__add">
            <Textarea
               v-model="newCommentBody"
               aria-label="Новый комментарий к сделке"
               rows="2"
               placeholder="Новый комментарий…"
               fluid
            />
            <button
               class="button button--primary"
               type="button"
               @click="addComment"
               :disabled="
                  !newCommentBody.trim() || commentSaving || commentSaving
               "
               :aria-busy="commentSaving"
            >
               <span>Отправить</span>
               <i
                  v-if="commentSaving"
                  class="pi pi-spin pi-spinner"
                  aria-hidden="true"
               ></i>
            </button>
         </div>
      </section>
      <CreateLinkedStockDocument
         v-if="isEdit && !initialLoading && !loadError && dealId"
         entity-type="deal"
         :entity-id="dealId"
         :archived="isArchived"
         :disabled="loading || currentValues !== savedValues"
      />
      <RelationshipPanel
         v-if="isEdit && !initialLoading && !loadError"
         product-code="crm"
         entity-type="deal"
         :entity-id="dealId"
         :is-archived="isArchived"
      />
      <EntityActivitiesPanel v-if="isEdit && !initialLoading && !loadError" entity-type="deal" :entity-id="dealId" />
      <section
         v-if="isEdit && !initialLoading && !loadError && history.length"
         class="deal-history"
      >
         <h2 class="deal-history__title">История переходов</h2>
         <ol class="deal-history__list">
            <li
               v-for="item in history"
               :key="item.id"
               class="deal-history__item"
            >
               <span
                  class="deal-history__dot"
                  :class="`deal-history__dot--${item.to_status}`"
               />
               <div class="deal-history__body">
                  <p class="deal-history__text">
                     <template v-if="item.from_stage_name">
                        «{{ displayStageName(item.from_stage_name) }}» → «{{
                           displayStageName(item.to_stage_name)
                        }}»
                     </template>
                     <template v-else
                        >Сделка создана на этапе «{{
                           displayStageName(item.to_stage_name)
                        }}»</template
                     >
                     <span
                        v-if="item.to_status !== 'open'"
                        class="deal-history__badge"
                        :class="`deal-history__badge--${item.to_status}`"
                     >
                        {{ DEAL_STATUS_LABELS[item.to_status] }}
                     </span>
                  </p>
                  <p class="deal-history__meta">
                     {{ formatDateTime(item.created_at) }}
                     <template v-if="item.actor_name">
                        · {{ item.actor_name }}</template
                     >
                  </p>
               </div>
            </li>
         </ol>
      </section>
   </section>
</template>
