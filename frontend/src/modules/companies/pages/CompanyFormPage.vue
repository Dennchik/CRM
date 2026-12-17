<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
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
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);

onMounted(async () => {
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

async function submit() {
   error.value = '';
   loading.value = true;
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
      router.push({ name: 'companies' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="company-form">
      <h1 class="company-form__title">{{ isEdit ? 'Карточка компании' : 'Новая компания' }}</h1>
      <form class="company-form__form" @submit.prevent="submit">
         <p v-if="error" class="company-form__error">{{ error }}</p>
         <label class="company-form__field">
            <span class="company-form__label">Название</span>
            <InputText v-model="name" required fluid />
         </label>
         <label class="company-form__field">
            <span class="company-form__label">Сайт</span>
            <InputText v-model="website" placeholder="https://example.com" fluid />
         </label>
         <label class="company-form__field">
            <span class="company-form__label">Телефон</span>
            <InputText v-model="phone" fluid />
         </label>
         <label class="company-form__field">
            <span class="company-form__label">Email</span>
            <InputText v-model="email" type="email" fluid />
         </label>
         <label class="company-form__field">
            <span class="company-form__label">Комментарий</span>
            <Textarea v-model="comment" rows="4" fluid />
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
            <li v-for="link in companyContacts" :key="link.id" class="company-contacts__item">
               <RouterLink
                  class="company-contacts__name"
                  :to="{ name: 'contact-edit', params: { id: link.contact_id } }"
               >
                  {{ link.contact_name }}
               </RouterLink>
               <span class="company-contacts__role">{{ link.role ?? 'без роли' }}</span>
            </li>
            <li v-if="!companyContacts.length" class="company-contacts__empty">
               Контактов пока нет — добавьте связь в карточке контакта.
            </li>
         </ul>
      </section>
   </section>
</template>
