<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputNumber from 'primevue/inputnumber';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import type { OrganizationMember } from '@/modules/deals/types';
import type { Task, TaskPayload, TaskPriority, TaskStatus, TaskTemplate } from '@/modules/tasks/types';
import { TASK_PRIORITY_OPTIONS, TASK_STATUS_OPTIONS } from '@/modules/tasks/types';

const route = useRoute();
const router = useRouter();
const taskId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(taskId.value));
const templateId = computed(() => {
   const value = route.query.template;
   return typeof value === 'string' && value ? value : undefined;
});
const templateName = ref('');

const title = ref('');
const archivedAt = ref<string | null>(null);
const isArchived = computed(() => archivedAt.value !== null);
const description = ref('');
const status = ref<TaskStatus>('open');
const priority = ref<TaskPriority>('normal');
const dueDate = ref('');
const timeSpent = ref<number | null>(0);
const ownerId = ref<string | null>(null);
const helperIds = ref<string[]>([]);
const observerIds = ref<string[]>([]);
const dealId = ref<string | null>(null);
const companyId = ref<string | null>(null);
const contactId = ref<string | null>(null);
const leadId = ref<string | null>(null);
const members = ref<OrganizationMember[]>([]);
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(true);
const loadError = ref('');
const currentValues = computed(() => JSON.stringify([title.value, description.value, status.value, priority.value, dueDate.value, timeSpent.value, ownerId.value, helperIds.value, observerIds.value, dealId.value, companyId.value, contactId.value, leadId.value]));
const savedValues = ref(currentValues.value);
useUnsavedChanges(() => !initialLoading.value && !loadError.value && currentValues.value !== savedValues.value);

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   try {
      const membersResponse = await api.get<OrganizationMember[]>('/organizations/members');
      members.value = membersResponse.data;
      if (taskId.value) {
         const { data } = await api.get<Task>(`/tasks/${taskId.value}`);
         title.value = data.title;
         archivedAt.value = data.archived_at;
         description.value = data.description ?? '';
         status.value = data.status;
         priority.value = data.priority;
         dueDate.value = data.due_date ?? '';
         timeSpent.value = data.time_spent_minutes;
         ownerId.value = data.owner_id;
         helperIds.value = data.helper_ids;
         observerIds.value = data.observer_ids;
         dealId.value = data.deal_id;
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         leadId.value = data.lead_id;
      } else if (templateId.value) {
         const { data } = await api.get<TaskTemplate>(
            `/task-templates/${templateId.value}`
         );
         title.value = data.title;
         description.value = data.description ?? '';
         status.value = data.status;
         priority.value = data.priority;
         templateName.value = data.name;
      }
      savedValues.value = currentValues.value;
   } catch (e) {
      loadError.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
}

onMounted(loadCard);

async function submit() {
   if (initialLoading.value || loadError.value || isArchived.value) return;
   error.value = '';
   loading.value = true;
   const submittedValues = currentValues.value;
   const payload: TaskPayload = {
      title: title.value,
      description: description.value || null,
      status: status.value,
      priority: priority.value,
      due_date: dueDate.value || null,
      time_spent_minutes: timeSpent.value ?? 0,
      owner_id: ownerId.value,
      helper_ids: helperIds.value,
      observer_ids: observerIds.value,
      deal_id: dealId.value,
      company_id: companyId.value,
      contact_id: contactId.value,
      lead_id: leadId.value,
   };
   try {
      if (taskId.value) {
         await api.patch(`/tasks/${taskId.value}`, payload);
      } else {
         await api.post('/tasks', payload);
      }
      savedValues.value = submittedValues;
      await router.push({ name: 'tasks' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="task-form">
      <h1 class="task-form__title">{{ isEdit ? 'Карточка задачи' : 'Новая задача' }}</h1>
      <div class="task-form__body" :aria-busy="initialLoading">
         <div v-if="loadError" role="alert">
            <p>{{ loadError }}</p>
            <button class="button button--primary" type="button" @click="loadCard"><span>Повторить загрузку</span></button>
         </div>
         <form v-else-if="!initialLoading" class="task-form__form" @submit.prevent="submit">
         <p v-if="error" role="alert" class="task-form__error">{{ error }}</p>
         <p v-if="templateName" class="task-form__hint" role="status">
            Поля заполнены по шаблону «{{ templateName }}».
         </p>
         <label class="task-form__field">
            <span class="task-form__label">Название *</span>
            <InputText v-model="title" required fluid />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Описание</span>
            <Textarea v-model="description" rows="3" fluid />
         </label>
         <div class="task-form__row">
            <label class="task-form__field">
               <span class="task-form__label">Статус</span>
               <CustomSelect
                  v-model="status" accessible-label="Статус задачи"
                  :options="TASK_STATUS_OPTIONS"
                  option-label="label"
                  option-value="value"
                  fluid
               />
            </label>
            <label class="task-form__field">
               <span class="task-form__label">Приоритет</span>
               <CustomSelect
                  v-model="priority" accessible-label="Приоритет задачи"
                  :options="TASK_PRIORITY_OPTIONS"
                  option-label="label"
                  option-value="value"
                  fluid
               />
            </label>
         </div>
         <div class="task-form__row">
            <label class="task-form__field">
               <span class="task-form__label">Срок</span>
               <InputText v-model="dueDate" type="date" fluid />
            </label>
            <label class="task-form__field">
               <span class="task-form__label">Затрачено, минут</span>
               <InputNumber v-model="timeSpent" :min="0" :max="1000000" :show-buttons="true" fluid />
            </label>
         </div>
         <label class="task-form__field">
            <span class="task-form__label">Исполнитель</span>
            <CustomSelect
               v-model="ownerId" accessible-label="Исполнитель задачи"
               :options="members"
               option-label="full_name"
               option-value="user_id"
               placeholder="Не назначен"
               show-clear
               fluid
            />
         </label>
         <div class="task-form__row">
            <fieldset class="task-form__participants">
               <legend class="task-form__label">Помогают</legend>
               <label v-for="member in members" :key="member.user_id" class="task-form__participant"><input v-model="helperIds" type="checkbox" :value="member.user_id" /> <span>{{ member.full_name }}</span></label>
            </fieldset>
            <fieldset class="task-form__participants">
               <legend class="task-form__label">Наблюдают</legend>
               <label v-for="member in members" :key="member.user_id" class="task-form__participant"><input v-model="observerIds" type="checkbox" :value="member.user_id" /> <span>{{ member.full_name }}</span></label>
            </fieldset>
         </div>
         <label class="task-form__field">
            <span class="task-form__label">Сделка</span>
            <EntitySelect v-model="dealId" endpoint="/deals" label-field="title" sort-by="created_at" accessible-label="Связанная сделка" placeholder="Не выбрана" show-clear />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Компания</span>
            <EntitySelect v-model="companyId" endpoint="/companies" label-field="name" sort-by="name" accessible-label="Связанная компания" placeholder="Не выбрана" show-clear />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Контакт</span>
            <EntitySelect v-model="contactId" endpoint="/contacts" label-field="full_name" sort-by="full_name" accessible-label="Связанный контакт" placeholder="Не выбран" show-clear />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Лид</span>
            <EntitySelect v-model="leadId" endpoint="/leads" label-field="title" sort-by="created_at" accessible-label="Связанный лид" placeholder="Не выбран" show-clear />
         </label>
         <RelationshipPanel
            v-if="taskId"
            product-code="tasks"
            entity-type="task"
            :entity-id="taskId"
            :is-archived="isArchived"
         />
         <div class="task-form__actions">
            <button class="button button--primary" type="submit" :disabled="(loading || initialLoading || isArchived)" :aria-busy="loading || initialLoading"><span>{{ isEdit ? 'Сохранить' : 'Создать' }}</span> <i v-if="loading || initialLoading" class="pi pi-spin pi-spinner" aria-hidden="true"></i></button>
            <ArchiveRestoreAction v-if="isEdit" v-model:archived-at="archivedAt" endpoint="/tasks" :entity-id="taskId" entity-name="задачу" />
            <button class="button button--primary" type="button" @click="router.push({ name: 'tasks' })"><span>Отмена</span></button>
         </div>
         </form>
         <ContentPreloader :loading="initialLoading" overlay label="Загрузка карточки…" />
      </div>
   </section>
</template>
