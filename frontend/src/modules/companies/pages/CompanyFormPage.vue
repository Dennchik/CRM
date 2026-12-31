<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import EntityActivitiesPanel from '@/modules/activities/components/EntityActivitiesPanel.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import CreateLinkedStockDocument from '@/modules/warehouse/components/CreateLinkedStockDocument.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import type { Company, CompanyPayload } from '@/modules/companies/types';
import type { CompanyContactLink } from '@/modules/contacts/types';

const route = useRoute();
const router = useRouter();
const companyId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(companyId.value));

const name = ref('');
const archivedAt = ref<string | null>(null);
const isArchived = computed(() => archivedAt.value !== null);
const website = ref('');
const phone = ref('');
const email = ref('');
const comment = ref('');
const error = ref('');
const loading = ref(false);
const companyContacts = ref<CompanyContactLink[]>([]);
const fieldErrors = reactive({ name: '', email: '' });
const currentValues = computed(() =>
   JSON.stringify([
      name.value,
      website.value,
      phone.value,
      email.value,
      comment.value,
   ])
);
const savedValues = ref(currentValues.value);
const isDirty = computed(() => currentValues.value !== savedValues.value);
useUnsavedChanges(
   () => !initialLoading.value && !loadError.value && isDirty.value
);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);
const loadError = ref('');

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   if (!companyId.value) {
      initialLoading.value = false;
      return;
   }
   try {
      const { data } = await api.get<Company>(`/companies/${companyId.value}`);
      name.value = data.name;
      archivedAt.value = data.archived_at;
      website.value = data.website ?? '';
      phone.value = data.phone ?? '';
      email.value = data.email ?? '';
      comment.value = data.comment ?? '';
      const contactsResponse = await api.get<CompanyContactLink[]>(
         `/contacts/by-company/${companyId.value}`
      );
      companyContacts.value = contactsResponse.data;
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
   fieldErrors.name = name.value.trim() ? '' : 'Укажите название компании.';
   const form = document.querySelector<HTMLFormElement>('[data-company-form]');
   const emailInput = form?.querySelector<HTMLInputElement>(
      '[data-company-field="email"]'
   );
   fieldErrors.email = emailInput?.validity.typeMismatch
      ? 'Укажите корректный email.'
      : '';
   if (fieldErrors.name || fieldErrors.email) {
      await nextTick();
      form
         ?.querySelector<HTMLInputElement>(
            fieldErrors.name
               ? '[data-company-field="name"]'
               : '[data-company-field="email"]'
         )
         ?.focus();
      return;
   }
   loading.value = true;
   const submittedValues = currentValues.value;
   const payload: CompanyPayload = {
      name: name.value,
      website: website.value || null,
      phone: phone.value || null,
      email: email.value || null,
      comment: comment.value || null,
   };
   try {
      if (companyId.value) {
         await api.patch(`/companies/${companyId.value}`, payload);
      } else {
         await api.post('/companies', payload);
      }
      savedValues.value = submittedValues;
      await router.push({ name: 'companies' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="company-form">
      <h1 class="company-form__title">
         {{ isEdit ? 'Карточка компании' : 'Новая компания' }}
      </h1>
      <div class="company-form__body" :aria-busy="initialLoading">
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
            data-company-form
            class="company-form__form"
            novalidate
            @submit.prevent="submit"
         >
            <p v-if="error" class="company-form__error" role="alert">
               {{ error }}
            </p>
            <p class="company-form__hint">
               Поля со звёздочкой обязательны для заполнения.
            </p>
            <label class="company-form__field">
               <span class="company-form__label">Название *</span>
               <InputText
                  v-model="name"
                  data-company-field="name"
                  name="name"
                  required
                  maxlength="200"
                  :disabled="initialLoading"
                  :aria-invalid="!!fieldErrors.name"
                  :aria-describedby="
                     fieldErrors.name ? 'company-name-error' : undefined
                  "
                  fluid
                  @input="fieldErrors.name = ''"
               />
               <span
                  v-if="fieldErrors.name"
                  id="company-name-error"
                  class="company-form__error"
                  role="alert"
                  >{{ fieldErrors.name }}</span
               >
            </label>
            <label class="company-form__field">
               <span class="company-form__label">Сайт</span>
               <InputText
                  v-model="website"
                  name="website"
                  type="url"
                  maxlength="200"
                  :disabled="initialLoading"
                  placeholder="https://example.com"
                  fluid
               />
            </label>
            <label class="company-form__field">
               <span class="company-form__label">Телефон</span>
               <InputText
                  v-model="phone"
                  name="phone"
                  type="tel"
                  autocomplete="tel"
                  maxlength="40"
                  :disabled="initialLoading"
                  fluid
               />
            </label>
            <label class="company-form__field">
               <span class="company-form__label">Email</span>
               <InputText
                  v-model="email"
                  data-company-field="email"
                  name="email"
                  type="email"
                  autocomplete="email"
                  :disabled="initialLoading"
                  :aria-invalid="!!fieldErrors.email"
                  :aria-describedby="
                     fieldErrors.email ? 'company-email-error' : undefined
                  "
                  fluid
                  @input="fieldErrors.email = ''"
               />
               <span
                  v-if="fieldErrors.email"
                  id="company-email-error"
                  class="company-form__error"
                  role="alert"
                  >{{ fieldErrors.email }}</span
               >
            </label>
            <label class="company-form__field">
               <span class="company-form__label">Комментарий</span>
               <Textarea
                  v-model="comment"
                  name="comment"
                  rows="4"
                  maxlength="2000"
                  :disabled="initialLoading"
                  fluid
               />
            </label>
            <div class="company-form__actions">
               <button
                  class="button button--primary"
                  type="submit"
                  :disabled="loading || initialLoading || isArchived"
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
                  endpoint="/companies"
                  :entity-id="companyId"
                  entity-name="компанию"
               />
               <button
                  class="button button--primary"
                  type="button"
                  @click="router.push({ name: 'companies' })"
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
         class="company-contacts"
      >
         <h2 class="company-contacts__title">Контактные лица</h2>
         <ul class="company-contacts__list">
            <li
               v-for="link in companyContacts"
               :key="link.id"
               class="company-contacts__item"
            >
               <RouterLink
                  class="company-contacts__name"
                  :to="{
                     name: 'contact-edit',
                     params: { id: link.contact_id },
                  }"
               >
                  {{ link.contact_name }}
               </RouterLink>
               <span class="company-contacts__role">{{
                  link.role ?? 'без роли'
               }}</span>
            </li>
            <li v-if="!companyContacts.length" class="company-contacts__empty">
               Контактов пока нет — добавьте связь в карточке контакта.
            </li>
         </ul>
      </section>
      <CreateLinkedStockDocument
         v-if="isEdit && !initialLoading && !loadError && companyId"
         entity-type="company"
         :entity-id="companyId"
         :archived="isArchived"
         :disabled="loading || isDirty"
      />
      <RelationshipPanel
         v-if="isEdit && !initialLoading && !loadError"
         product-code="crm"
         entity-type="company"
         :entity-id="companyId"
         :is-archived="isArchived"
      />
      <EntityActivitiesPanel v-if="isEdit && !initialLoading && !loadError" entity-type="company" :entity-id="companyId" />
   </section>
</template>
