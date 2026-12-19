<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue';
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type { Company, CompanyPayload } from '@/modules/companies/types';
import type { CompanyContactLink } from '@/modules/contacts/types';

const route = useRoute();
const router = useRouter();
const companyId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(companyId.value));

const name = ref('');
const website = ref('');
const phone = ref('');
const email = ref('');
const comment = ref('');
const error = ref('');
const loading = ref(false);
const companyContacts = ref<CompanyContactLink[]>([]);
const form = ref<HTMLFormElement | null>(null);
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
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);

onMounted(async () => {
   window.addEventListener('beforeunload', warnBeforeUnload);
   if (!companyId.value) {
      return;
   }
   try {
      const { data } = await api.get<Company>(`/companies/${companyId.value}`);
      name.value = data.name;
      website.value = data.website ?? '';
      phone.value = data.phone ?? '';
      email.value = data.email ?? '';
      comment.value = data.comment ?? '';
      savedValues.value = currentValues.value;
      const contactsResponse = await api.get<CompanyContactLink[]>(
         `/contacts/by-company/${companyId.value}`
      );
      companyContacts.value = contactsResponse.data;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
});

onUnmounted(() => window.removeEventListener('beforeunload', warnBeforeUnload));

function warnBeforeUnload(event: BeforeUnloadEvent) {
   if (isDirty.value) {
      event.preventDefault();
      event.returnValue = '';
   }
}

onBeforeRouteLeave(() => {
   if (isDirty.value) {
      return window.confirm('Изменения не сохранены. Покинуть страницу?');
   }
   return true;
});

async function submit() {
   error.value = '';
   fieldErrors.name = name.value.trim() ? '' : 'Укажите название компании.';
   const emailInput = form.value?.querySelector<HTMLInputElement>(
      'input[name="email"]'
   );
   fieldErrors.email = emailInput?.validity.typeMismatch
      ? 'Укажите корректный email.'
      : '';
   if (fieldErrors.name || fieldErrors.email) {
      await nextTick();
      form.value
         ?.querySelector<HTMLInputElement>(
            fieldErrors.name ? 'input[name="name"]' : 'input[name="email"]'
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
      <form
         ref="form"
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
               @click="router.push({ name: 'companies' })"
            />
         </div>
      </form>

      <section v-if="isEdit" class="company-contacts">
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
   </section>
</template>
