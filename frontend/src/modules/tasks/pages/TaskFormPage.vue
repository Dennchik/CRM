<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type { OrganizationMember } from '@/modules/deals/types';
import type { Deal, DealList } from '@/modules/deals/types';
import type { Task, TaskPayload, TaskPriority, TaskStatus } from '@/modules/tasks/types';
import { TASK_PRIORITY_OPTIONS, TASK_STATUS_OPTIONS } from '@/modules/tasks/types';
import type { Company, CompanyList } from '@/modules/companies/types';
import type { Contact, ContactList } from '@/modules/contacts/types';
import type { Lead, LeadList } from '@/modules/leads/types';

const route = useRoute();
const router = useRouter();
const taskId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(taskId.value));

const title = ref('');
const description = ref('');
const status = ref<TaskStatus>('open');
const priority = ref<TaskPriority>('normal');
const dueDate = ref('');
const ownerId = ref<string | null>(null);
const dealId = ref<string | null>(null);
const companyId = ref<string | null>(null);
const contactId = ref<string | null>(null);
const leadId = ref<string | null>(null);
const members = ref<OrganizationMember[]>([]);
const deals = ref<Deal[]>([]);
const companies = ref<Company[]>([]);
const contacts = ref<Contact[]>([]);
const leads = ref<Lead[]>([]);
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);

onMounted(async () => {
   try {
      const [membersResponse, dealsResponse, companiesResponse, contactsResponse, leadsResponse] =
         await Promise.all([
            api.get<OrganizationMember[]>('/organizations/members'),
            api.get<DealList>('/deals', {
               params: { limit: 200, sort_by: 'created_at', order: 'desc' },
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
         ]);
      members.value = membersResponse.data;
      deals.value = dealsResponse.data.items;
      companies.value = companiesResponse.data.items;
      contacts.value = contactsResponse.data.items;
      leads.value = leadsResponse.data.items;
      if (taskId.value) {
         const { data } = await api.get<Task>(`/tasks/${taskId.value}`);
         title.value = data.title;
         description.value = data.description ?? '';
         status.value = data.status;
         priority.value = data.priority;
         dueDate.value = data.due_date ?? '';
         ownerId.value = data.owner_id;
         dealId.value = data.deal_id;
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         leadId.value = data.lead_id;
      }
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
});

async function submit() {
   error.value = '';
   loading.value = true;
   const payload: TaskPayload = {
      title: title.value,
      description: description.value || null,
      status: status.value,
      priority: priority.value,
      due_date: dueDate.value || null,
      owner_id: ownerId.value,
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
      router.push({ name: 'tasks' });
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
      <form class="task-form__form" @submit.prevent="submit">
         <p v-if="error" class="task-form__error">{{ error }}</p>
         <label class="task-form__field">
            <span class="task-form__label">Название</span>
            <InputText v-model="title" required fluid />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Описание</span>
            <Textarea v-model="description" rows="3" fluid />
         </label>
         <div class="task-form__row">
            <label class="task-form__field">
               <span class="task-form__label">Статус</span>
               <Select
                  v-model="status"
                  :options="TASK_STATUS_OPTIONS"
                  option-label="label"
                  option-value="value"
                  fluid
               />
            </label>
            <label class="task-form__field">
               <span class="task-form__label">Приоритет</span>
               <Select
                  v-model="priority"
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
               <span class="task-form__label">Исполнитель</span>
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
         </div>
         <label class="task-form__field">
            <span class="task-form__label">Сделка</span>
            <Select
               v-model="dealId"
               :options="deals"
               option-label="title"
               option-value="id"
               placeholder="Не выбрана"
               show-clear
               fluid
            />
         </label>
         <label class="task-form__field">
            <span class="task-form__label">Компания</span>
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
         <label class="task-form__field">
            <span class="task-form__label">Контакт</span>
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
         <label class="task-form__field">
            <span class="task-form__label">Лид</span>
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
         <div class="task-form__actions">
            <Button
               type="submit"
               :label="isEdit ? 'Сохранить' : 'Создать'"
               :loading="loading || initialLoading"
            />
            <Button
               type="button"
               label="Отмена"
               severity="secondary"
               text
               @click="router.push({ name: 'tasks' })"
            />
         </div>
      </form>
   </section>
</template>
