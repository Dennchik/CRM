<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type { Company, CompanyList } from '@/modules/companies/types';
import type { Contact, ContactList } from '@/modules/contacts/types';
import type { Lead, LeadPayload, LeadStatus } from '@/modules/leads/types';
import { LEAD_STATUS_OPTIONS } from '@/modules/leads/types';

const route = useRoute();
const router = useRouter();
const leadId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(leadId.value));

const title = ref('');
const status = ref<LeadStatus>('new');
const companyId = ref<string | null>(null);
const contactId = ref<string | null>(null);
const source = ref('');
const comment = ref('');
const companies = ref<Company[]>([]);
const contacts = ref<Contact[]>([]);
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);

onMounted(async () => {
   try {
      const [companiesResponse, contactsResponse] = await Promise.all([
         api.get<CompanyList>('/companies', { params: { limit: 200, sort_by: 'name', order: 'asc' } }),
         api.get<ContactList>('/contacts', {
            params: { limit: 200, sort_by: 'full_name', order: 'asc' },
         }),
      ]);
      companies.value = companiesResponse.data.items;
      contacts.value = contactsResponse.data.items;
      if (leadId.value) {
         const { data } = await api.get<Lead>(`/leads/${leadId.value}`);
         title.value = data.title;
         status.value = data.status;
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         source.value = data.source ?? '';
         comment.value = data.comment ?? '';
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
   const payload: LeadPayload = {
      title: title.value,
      status: status.value,
      company_id: companyId.value,
      contact_id: contactId.value,
      source: source.value || null,
      comment: comment.value || null,
   };
   try {
      if (leadId.value) {
         await api.patch(`/leads/${leadId.value}`, payload);
      } else {
         await api.post('/leads', payload);
      }
      router.push({ name: 'leads' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="lead-form">
      <h1 class="lead-form__title">{{ isEdit ? 'Карточка лида' : 'Новый лид' }}</h1>
      <form class="lead-form__form" @submit.prevent="submit">
         <p v-if="error" class="lead-form__error">{{ error }}</p>
         <label class="lead-form__field">
            <span class="lead-form__label">Название</span>
            <InputText v-model="title" required fluid />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Статус</span>
            <Select
               v-model="status"
               :options="LEAD_STATUS_OPTIONS"
               option-label="label"
               option-value="value"
               fluid
            />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Компания</span>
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
         <label class="lead-form__field">
            <span class="lead-form__label">Контакт</span>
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
         <label class="lead-form__field">
            <span class="lead-form__label">Источник</span>
            <InputText v-model="source" placeholder="Сайт, звонок, выставка…" fluid />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Комментарий</span>
            <Textarea v-model="comment" rows="4" fluid />
         </label>
         <div class="lead-form__actions">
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
               @click="router.push({ name: 'leads' })"
            />
         </div>
      </form>
   </section>
</template>
