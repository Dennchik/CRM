<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import Password from 'primevue/password';
import Message from 'primevue/message';

import { extractApiError } from '@/core/api';
import AuthLayout from '@/modules/auth/components/AuthLayout.vue';
import { useAuthStore } from '@/stores/auth';

const authStore = useAuthStore();
const router = useRouter();

const organizationName = ref('');
const organizationSlug = ref('');
const fullName = ref('');
const email = ref('');
const password = ref('');
const error = ref('');
const loading = ref(false);

const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{2,79}$/;

function validate(): string {
   if (
      !organizationName.value ||
      !organizationSlug.value ||
      !fullName.value ||
      !email.value ||
      !password.value
   ) {
      return 'Заполните все поля.';
   }
   if (!SLUG_PATTERN.test(organizationSlug.value)) {
      return 'Slug организации: строчные латинские буквы, цифры и дефис, от 3 до 80 символов.';
   }
   if (password.value.length < 8) {
      return 'Пароль должен содержать не менее 8 символов.';
   }
   return '';
}

async function submit() {
   error.value = validate();
   if (error.value) {
      return;
   }

   loading.value = true;
   try {
      await authStore.register({
         organization_name: organizationName.value,
         organization_slug: organizationSlug.value,
         email: email.value,
         password: password.value,
         full_name: fullName.value,
      });
      router.push({ name: 'dashboard' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <AuthLayout title="Регистрация организации">
      <form class="auth__form" @submit.prevent="submit">
         <Message v-if="error" severity="error" :closable="false">{{
            error
         }}</Message>
         <label class="auth__field">
            <span class="auth__label">Название организации</span>
            <InputText
               id="register-organization-name"
               name="organization-name"
               v-model="organizationName"
               autocomplete="organization"
               fluid
            />
         </label>
         <label class="auth__field">
            <span class="auth__label">Slug организации</span>
            <InputText
               id="register-organization-slug"
               name="organization-slug"
               v-model="organizationSlug"
               placeholder="naprimer: acme"
               fluid
            />
         </label>
         <label class="auth__field">
            <span class="auth__label">Ваше имя</span>
            <InputText
               id="register-full-name"
               name="full-name"
               v-model="fullName"
               autocomplete="name"
               fluid
            />
         </label>
         <label class="auth__field">
            <span class="auth__label">Email</span>
            <InputText
               id="register-email"
               name="email"
               v-model="email"
               type="email"
               autocomplete="email"
               fluid
            />
         </label>
         <label class="auth__field">
            <span class="auth__label">Пароль</span>
            <Password
               v-model="password"
               :feedback="false"
               toggle-mask
               autocomplete="new-password"
               :pt="{
                  pcInputText: {
                     root: {
                        id: 'register-password',
                        name: 'password',
                        autocomplete: 'new-password',
                     },
                  },
               }"
               fluid
            />
         </label>
         <Button
            type="submit"
            class="auth__submit"
            label="Создать организацию"
            :loading="loading"
         />
      </form>
      <p class="auth__footer">
         Уже есть аккаунт?
         <RouterLink class="auth__link" :to="{ name: 'login' }"
            >Войти</RouterLink
         >
      </p>
   </AuthLayout>
</template>
