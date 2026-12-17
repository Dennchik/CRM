<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type { Company, CompanyList } from '@/modules/companies/types';
import type { Contact, ContactCompanyLink, ContactPayload } from '@/modules/contacts/types';

const route = useRoute();
const router = useRouter();
const contactId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(contactId.value));

const fullName = ref('');
const position = ref('');
const phone = ref('');
const email = ref('');
const comment = ref('');
const links = ref<ContactCompanyLink[]>([]);
const companies = ref<Company[]>([]);
const linkCompanyId = ref<string | null>(null);
const linkRole = ref('');
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);

async function loadLinks() {
   if (!contactId.value) {
      return;
   }
   const { data } = await api.get<Contact>(`/contacts/${contactId.value}`);
   links.value = data.companies;
}

onMounted(async () => {
   if (!contactId.value) {
      return;
   }
   try {
      const { data } = await api.get<Contact>(`/contacts/${contactId.value}`);
      fullName.value = data.full_name;
      position.value = data.position ?? '';
      phone.value = data.phone ?? '';
      email.value = data.email ?? '';
      comment.value = data.comment ?? '';
      links.value = data.companies;
      const companiesResponse = await api.get<CompanyList>('/companies', {
         params: { limit: 200, sort_by: 'name', order: 'asc' },
      });
      companies.value = companiesResponse.data.items;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
});

async function submit() {
   error.value = '';
   loading.value = true;
   const payload: ContactPayload = {
      full_name: fullName.value,
      position: position.value || null,
      phone: phone.value || null,
      email: email.value || null,
      comment: comment.value || null,
   };
   try {
      if (contactId.value) {
         await api.patch(`/contacts/${contactId.value}`, payload);
      } else {
         await api.post('/contacts', payload);
      }
      router.push({ name: 'contacts' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

async function addLink() {
   if (!contactId.value || !linkCompanyId.value) {
      return;
   }
   error.value = '';
   try {
      await api.post(`/contacts/${contactId.value}/companies`, {
         company_id: linkCompanyId.value,
         role: linkRole.value || null,
      });
      linkCompanyId.value = null;
      linkRole.value = '';
      await loadLinks();
   } catch (e) {
      error.value = extractApiError(e);
   }
}

async function removeLink(link: ContactCompanyLink) {
   if (!contactId.value) {
      return;
   }
   error.value = '';
   try {
      await api.delete(`/contacts/${contactId.value}/companies/${link.id}`);
      await loadLinks();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="contact-form">
      <h1 class="contact-form__title">{{ isEdit ? 'Карточка контакта' : 'Новый контакт' }}</h1>
      <form class="contact-form__form" @submit.prevent="submit">
         <p v-if="error" class="contact-form__error">{{ error }}</p>
         <label class="contact-form__field">
            <span class="contact-form__label">Имя</span>
            <InputText v-model="fullName" required fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Должность</span>
            <InputText v-model="position" fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Телефон</span>
            <InputText v-model="phone" fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Email</span>
            <InputText v-model="email" type="email" fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Комментарий</span>
            <Textarea v-model="comment" rows="4" fluid />
         </label>
         <div class="contact-form__actions">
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
               @click="router.push({ name: 'contacts' })"
            />
         </div>
      </form>

      <section v-if="isEdit" class="contact-links">
         <h2 class="contact-links__title">Компании контакта</h2>
         <ul class="contact-links__list">
            <li v-for="link in links" :key="link.id" class="contact-links__item">
               <RouterLink
                  class="contact-links__name"
                  :to="{ name: 'company-edit', params: { id: link.company_id } }"
               >
                  {{ link.company_name }}
               </RouterLink>
               <span class="contact-links__role">{{ link.role ?? 'без роли' }}</span>
               <Button
                  label="Отвязать"
                  severity="danger"
                  text
                  @click="removeLink(link)"
               />
            </li>
            <li v-if="!links.length" class="contact-links__empty">Связей пока нет.</li>
         </ul>
         <form class="contact-links__add" @submit.prevent="addLink">
            <Select
               v-model="linkCompanyId"
               :options="companies"
               option-label="name"
               option-value="id"
               placeholder="Компания"
               fluid
            />
            <InputText
               id="contact-link-role"
               v-model="linkRole"
               placeholder="Роль, например: директор"
               fluid
            />
            <Button type="submit" label="Добавить связь" :disabled="!linkCompanyId" />
         </form>
      </section>
   </section>
</template>
