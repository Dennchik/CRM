<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import EntityActivitiesPanel from '@/modules/activities/components/EntityActivitiesPanel.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import type { Contact, ContactCompanyLink, ContactPayload } from '@/modules/contacts/types';

const route = useRoute();
const router = useRouter();
const contactId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(contactId.value));

const fullName = ref('');
const archivedAt = ref<string | null>(null);
const isArchived = computed(() => archivedAt.value !== null);
const position = ref('');
const phone = ref('');
const email = ref('');
const comment = ref('');
const links = ref<ContactCompanyLink[]>([]);
const linkCompanyId = ref<string | null>(null);
const linkRole = ref('');
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);
const loadError = ref('');
const currentValues = computed(() => JSON.stringify([fullName.value, position.value, phone.value, email.value, comment.value]));
const savedValues = ref(currentValues.value);
useUnsavedChanges(() => !initialLoading.value && !loadError.value && (currentValues.value !== savedValues.value || Boolean(linkCompanyId.value || linkRole.value.trim())));

async function loadLinks() {
   if (!contactId.value) {
      return;
   }
   const { data } = await api.get<Contact>(`/contacts/${contactId.value}`);
   links.value = data.companies;
}

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   if (!contactId.value) {
      initialLoading.value = false;
      return;
   }
   try {
      const { data } = await api.get<Contact>(`/contacts/${contactId.value}`);
      fullName.value = data.full_name;
      archivedAt.value = data.archived_at;
      position.value = data.position ?? '';
      phone.value = data.phone ?? '';
      email.value = data.email ?? '';
      comment.value = data.comment ?? '';
      links.value = data.companies;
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
      savedValues.value = submittedValues;
      await router.push({ name: 'contacts' });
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
   const submittedCompanyId = linkCompanyId.value;
   const submittedRole = linkRole.value;
   error.value = '';
   try {
      await api.post(`/contacts/${contactId.value}/companies`, {
         company_id: submittedCompanyId,
         role: submittedRole || null,
      });
      if (linkCompanyId.value === submittedCompanyId && linkRole.value === submittedRole) {
         linkCompanyId.value = null;
         linkRole.value = '';
      }
      await loadLinks();
   } catch (e) {
      error.value = extractApiError(e);
   }
}

async function removeLink(link: ContactCompanyLink) {
   if (!contactId.value) {
      return;
   }
   if (!await confirmAction(`Отвязать компанию «${link.company_name}» от контакта?`, { confirmLabel: 'Отвязать', tone: 'danger' })) return;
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
      <div class="contact-form__body" :aria-busy="initialLoading">
         <div v-if="loadError" role="alert">
            <p>{{ loadError }}</p>
            <button class="button button--primary" type="button" @click="loadCard"><span>Повторить загрузку</span></button>
         </div>
         <form v-else-if="!initialLoading" class="contact-form__form" @submit.prevent="submit">
         <p v-if="error" role="alert" class="contact-form__error">{{ error }}</p>
         <label class="contact-form__field">
            <span class="contact-form__label">Имя *</span>
            <InputText v-model="fullName" required fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Должность</span>
            <InputText v-model="position" fluid />
         </label>
         <label class="contact-form__field">
            <span class="contact-form__label">Телефон</span>
            <InputText v-model="phone" type="tel" autocomplete="tel" fluid />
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
            <button class="button button--primary" type="submit" :disabled="(loading || initialLoading || isArchived)" :aria-busy="loading || initialLoading"><span>{{ isEdit ? 'Сохранить' : 'Создать' }}</span> <i v-if="loading || initialLoading" class="pi pi-spin pi-spinner" aria-hidden="true"></i></button>
            <ArchiveRestoreAction v-if="isEdit" v-model:archived-at="archivedAt" endpoint="/contacts" :entity-id="contactId" entity-name="контакт" />
            <button class="button button--primary" type="button" @click="router.push({ name: 'contacts' })"><span>Отмена</span></button>
         </div>
         </form>
         <ContentPreloader :loading="initialLoading" overlay label="Загрузка карточки…" />
      </div>

      <section v-if="isEdit && !initialLoading && !loadError" class="contact-links">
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
               <button v-if="!isArchived" class="button button--primary" type="button" :aria-label="`Отвязать компанию ${link.company_name} от контакта`" @click="removeLink(link)"><span>Отвязать</span></button>
            </li>
            <li v-if="!links.length" class="contact-links__empty">Связей пока нет.</li>
         </ul>
         <form v-if="!isArchived" class="contact-links__add" @submit.prevent="addLink">
            <EntitySelect v-model="linkCompanyId" endpoint="/companies" label-field="name" sort-by="name" accessible-label="Компания для связи" placeholder="Компания" />
            <InputText
               id="contact-link-role"
               v-model="linkRole" aria-label="Роль контакта в компании"
               placeholder="Роль, например: директор"
               fluid
            />
            <button class="button button--primary" type="submit" :disabled="!linkCompanyId"><span>Добавить связь</span></button>
         </form>
      </section>
      <RelationshipPanel
         v-if="isEdit && !initialLoading && !loadError"
         product-code="crm"
         entity-type="contact"
         :entity-id="contactId"
         :is-archived="isArchived"
      />
      <EntityActivitiesPanel v-if="isEdit && !initialLoading && !loadError" entity-type="contact" :entity-id="contactId" />
   </section>
</template>
