<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputNumber from 'primevue/inputnumber';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type { Comment, CommentList } from '@/modules/activities/types';
import type { Company, CompanyList } from '@/modules/companies/types';
import type { Contact, ContactList } from '@/modules/contacts/types';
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
   PARTICIPANT_ROLE_LABELS,
   PARTICIPANT_ROLE_OPTIONS,
} from '@/modules/deals/types';
import type { Lead, LeadList } from '@/modules/leads/types';

const route = useRoute();
const router = useRouter();
const dealId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(dealId.value));

const title = ref('');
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
const companies = ref<Company[]>([]);
const contacts = ref<Contact[]>([]);
const leads = ref<Lead[]>([]);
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
const initialLoading = ref(isEdit.value);

const selectedPipeline = computed(
   () => pipelines.value.find((pipeline) => pipeline.id === pipelineId.value) ?? null,
);
const stageOptions = computed(() => selectedPipeline.value?.stages ?? []);

onMounted(async () => {
   try {
      const [pipelinesResponse, companiesResponse, contactsResponse, leadsResponse, membersResponse] =
         await Promise.all([
            api.get<PipelineList>('/pipelines', {
               params: { limit: 200, sort_by: 'created_at', order: 'asc' },
            }),
            api.get<CompanyList>('/companies', {
               params: { limit: 200, sort_by: 'name', order: 'asc' },
            }),
            api.get<ContactList>('/contacts', {
               params: { limit: 200, sort_by: 'full_name', order: 'asc' },
            }),
            api.get<LeadList>('/leads', {
               params: { limit: 200, sort_by: 'created_at', order: 'asc' },
            }),
            api.get<OrganizationMember[]>('/organizations/members'),
         ]);
      pipelines.value = pipelinesResponse.data.items;
      companies.value = companiesResponse.data.items;
      contacts.value = contactsResponse.data.items;
      leads.value = leadsResponse.data.items;
      members.value = membersResponse.data;
      if (pipelines.value.length && !pipelineId.value) {
         pipelineId.value = pipelines.value[0].id;
      }
      if (dealId.value) {
         const { data } = await api.get<Deal>(`/deals/${dealId.value}`);
         title.value = data.title;
         pipelineId.value = data.pipeline_id;
         stageId.value = data.stage_id;
         amount.value = data.amount === null ? null : Number(data.amount);
         expectedCloseDate.value = data.expected_close_date ?? '';
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         leadId.value = data.lead_id;
         comment.value = data.comment ?? '';
         ownerId.value = data.owner_id;
         status.value = data.status;
         const [historyResponse, participantsResponse, commentsResponse] = await Promise.all([
            api.get<DealTransitionList>(`/deals/${dealId.value}/history`, {
               params: { limit: 50, order: 'desc' },
            }),
            api.get<DealParticipant[]>(`/deals/${dealId.value}/participants`),
            api.get<CommentList>('/comments', {
               params: { deal_id: dealId.value, limit: 100, sort_by: 'created_at', order: 'desc' },
            }),
         ]);
         history.value = historyResponse.data.items;
         participants.value = participantsResponse.data;
         comments.value = commentsResponse.data.items;
      }
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
});

function onPipelineChange() {
   // При смене воронки этап из прежней воронки невалиден.
   stageId.value = null;
}

function formatDateTime(iso: string): string {
   return new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
}

async function addParticipant() {
   if (!dealId.value || !newParticipantUserId.value) return;
   participantSaving.value = true;
   try {
      await api.post(`/deals/${dealId.value}/participants`, {
         user_id: newParticipantUserId.value,
         role: newParticipantRole.value,
      });
      const { data } = await api.get<DealParticipant[]>(`/deals/${dealId.value}/participants`);
      participants.value = data;
      newParticipantUserId.value = null;
      newParticipantRole.value = 'participant';
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      participantSaving.value = false;
   }
}

async function removeParticipant(participantId: string) {
   if (!dealId.value) return;
   participantSaving.value = true;
   try {
      await api.delete(`/deals/${dealId.value}/participants/${participantId}`);
      participants.value = participants.value.filter((p) => p.id !== participantId);
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      participantSaving.value = false;
   }
}

async function addComment() {
   if (!dealId.value) return;
   const body = newCommentBody.value.trim();
   if (!body) return;
   commentSaving.value = true;
   try {
      await api.post('/comments', { body, deal_id: dealId.value });
      const { data } = await api.get<CommentList>('/comments', {
         params: { deal_id: dealId.value, limit: 100, sort_by: 'created_at', order: 'desc' },
      });
      comments.value = data.items;
      newCommentBody.value = '';
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      commentSaving.value = false;
   }
}

async function removeComment(commentId: string) {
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
   error.value = '';
   if (!stageId.value) {
      error.value = 'Выберите этап воронки.';
      return;
   }
   loading.value = true;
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
      router.push({ name: 'deals' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="deal-form">
      <h1 class="deal-form__title">{{ isEdit ? 'Карточка сделки' : 'Новая сделка' }}</h1>
      <p v-if="!initialLoading && !pipelines.length" class="deal-form__hint">
         Нет ни одной воронки. Сначала создайте воронку на странице
         <RouterLink class="deal-form__link" :to="{ name: 'pipelines' }">«Воронки продаж»</RouterLink>.
      </p>
      <form class="deal-form__form" @submit.prevent="submit">
         <p v-if="error" class="deal-form__error">{{ error }}</p>
         <label class="deal-form__field">
            <span class="deal-form__label">Название</span>
            <InputText v-model="title" required fluid />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Воронка</span>
            <Select
               v-model="pipelineId"
               :options="pipelines"
               option-label="name"
               option-value="id"
               placeholder="Выберите воронку"
               fluid
               @update:model-value="onPipelineChange"
            />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Этап</span>
            <Select
               v-model="stageId"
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
            <span class="deal-form__badge" :class="`deal-form__badge--${status}`">
               {{ DEAL_STATUS_LABELS[status as keyof typeof DEAL_STATUS_LABELS] ?? status }}
            </span>
            — определяется этапом (этапы «Выиграна» / «Проиграна» закрывают сделку).
         </p>
         <div class="deal-form__row">
            <label class="deal-form__field">
               <span class="deal-form__label">Сумма</span>
               <InputNumber v-model="amount" :min="0" :max-fraction-digits="2" fluid />
            </label>
            <label class="deal-form__field">
               <span class="deal-form__label">Ожидаемая дата закрытия</span>
               <InputText v-model="expectedCloseDate" type="date" fluid />
            </label>
         </div>
         <label class="deal-form__field">
            <span class="deal-form__label">Компания</span>
            <Select
               v-model="companyId"
               :options="companies"
               option-label="name"
               option-value="id"
               placeholder="Не выбрана"
               show-clear
               fluid
            />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Контакт</span>
            <Select
               v-model="contactId"
               :options="contacts"
               option-label="full_name"
               option-value="id"
               placeholder="Не выбран"
               show-clear
               fluid
            />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Лид</span>
            <Select
               v-model="leadId"
               :options="leads"
               option-label="title"
               option-value="id"
               placeholder="Не выбран"
               show-clear
               fluid
            />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Комментарий</span>
            <Textarea v-model="comment" rows="4" fluid />
         </label>
         <label class="deal-form__field">
            <span class="deal-form__label">Ответственный</span>
            <Select
               v-model="ownerId"
               :options="members"
               option-label="full_name"
               option-value="user_id"
               placeholder="Не назначен"
               show-clear
               fluid
            />
         </label>
         <div class="deal-form__actions">
            <Button
               type="submit"
               :label="isEdit ? 'Сохранить' : 'Создать'"
               :loading="loading || initialLoading"
               :disabled="!pipelines.length"
            />
            <Button
               type="button"
               label="Отмена"
               severity="secondary"
               text
               @click="router.push({ name: 'deals' })"
            />
         </div>
      </form>
      <section v-if="isEdit" class="deal-participants">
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
               <Button
                  label="Исключить"
                  severity="danger"
                  text
                  :disabled="participantSaving"
                  @click="removeParticipant(participant.id)"
               />
            </li>
         </ul>
         <p v-else class="deal-participants__empty">Пока нет участников и наблюдателей.</p>
         <div class="deal-participants__add">
            <Select
               v-model="newParticipantUserId"
               :options="members"
               option-label="full_name"
               option-value="user_id"
               placeholder="Сотрудник"
               fluid
            />
            <Select
               v-model="newParticipantRole"
               :options="PARTICIPANT_ROLE_OPTIONS"
               option-label="label"
               option-value="value"
               class="deal-participants__role-select"
            />
            <Button
               label="Добавить"
               severity="secondary"
               :disabled="!newParticipantUserId || participantSaving"
               :loading="participantSaving"
               @click="addParticipant"
            />
         </div>
      </section>
      <section v-if="isEdit" class="deal-comments">
         <h2 class="deal-comments__title">Обсуждение</h2>
         <ul v-if="comments.length" class="deal-comments__list">
            <li v-for="comment in comments" :key="comment.id" class="deal-comments__item">
               <p class="deal-comments__body">{{ comment.body }}</p>
               <p class="deal-comments__meta">
                  {{ formatDateTime(comment.created_at) }}
                  <template v-if="comment.author_name"> · {{ comment.author_name }}</template>
                  <Button
                     label="Удалить"
                     severity="danger"
                     text
                     class="deal-comments__delete"
                     :disabled="commentSaving"
                     @click="removeComment(comment.id)"
                  />
               </p>
            </li>
         </ul>
         <p v-else class="deal-comments__empty">Комментариев пока нет.</p>
         <div class="deal-comments__add">
            <Textarea v-model="newCommentBody" rows="2" placeholder="Новый комментарий…" fluid />
            <Button
               label="Отправить"
               :disabled="!newCommentBody.trim() || commentSaving"
               :loading="commentSaving"
               @click="addComment"
            />
         </div>
      </section>
      <section v-if="isEdit && history.length" class="deal-history">
         <h2 class="deal-history__title">История переходов</h2>
         <ol class="deal-history__list">
            <li v-for="item in history" :key="item.id" class="deal-history__item">
               <span class="deal-history__dot" :class="`deal-history__dot--${item.to_status}`" />
               <div class="deal-history__body">
                  <p class="deal-history__text">
                     <template v-if="item.from_stage_name">
                        «{{ item.from_stage_name }}» → «{{ item.to_stage_name }}»
                     </template>
                     <template v-else>Сделка создана на этапе «{{ item.to_stage_name }}»</template>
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
                     <template v-if="item.actor_name"> · {{ item.actor_name }}</template>
                  </p>
               </div>
            </li>
         </ol>
      </section>
   </section>
</template>
