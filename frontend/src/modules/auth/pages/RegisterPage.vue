<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue';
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
const fieldErrors = reactive({ organizationName: '', organizationSlug: '', fullName: '', email: '', password: '' });

const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{2,79}$/;

function validate(): string | undefined {
   fieldErrors.organizationName = organizationName.value.trim() ? '' : 'Введите название организации.';
   fieldErrors.organizationSlug = SLUG_PATTERN.test(organizationSlug.value) ? '' : 'Введите от 3 до 80 строчных латинских букв, цифр или дефисов; первый символ — буква или цифра.';
   fieldErrors.fullName = fullName.value.trim() ? '' : 'Введите ваше имя.';
   const emailInput = document.querySelector<HTMLInputElement>('[data-register-field="email"]');
   fieldErrors.email = email.value.trim() && emailInput?.validity.valid ? '' : 'Введите корректный email.';
   fieldErrors.password = password.value.length >= 8 ? '' : 'Пароль должен содержать не менее 8 символов.';
   const first = Object.entries(fieldErrors).find(([, message]) => message)?.[0];
   return first;
}

async function submit() {
   error.value = '';
   const firstInvalid = validate();
   if (firstInvalid) {
      await nextTick();
      document.querySelector<HTMLInputElement>(`[data-register-field="${firstInvalid}"]`)?.focus();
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
      <form class="auth__form" novalidate @submit.prevent="submit">
         <Message v-if="error" severity="error" :closable="false">{{
            error
         }}</Message>
         <label class="auth__field">
            <span class="auth__label">Название организации</span>
            <InputText
               id="register-organization-name"
               data-register-field="organizationName"
               name="organization-name"
               v-model="organizationName"
               autocomplete="organization"
               required :aria-invalid="!!fieldErrors.organizationName" :aria-describedby="fieldErrors.organizationName ? 'register-organization-name-error' : undefined"
               fluid
            />
            <span v-if="fieldErrors.organizationName" id="register-organization-name-error" class="auth__field-error" role="alert">{{ fieldErrors.organizationName }}</span>
         </label>
         <label class="auth__field">
            <span class="auth__label">Slug организации</span>
            <InputText
               id="register-organization-slug"
               data-register-field="organizationSlug"
               name="organization-slug"
               v-model="organizationSlug"
               placeholder="naprimer: acme"
               required :aria-invalid="!!fieldErrors.organizationSlug" :aria-describedby="fieldErrors.organizationSlug ? 'register-organization-slug-hint register-organization-slug-error' : 'register-organization-slug-hint'"
               fluid
            />
            <span id="register-organization-slug-hint" class="auth__field-hint">3–80 строчных латинских букв, цифр и дефисов.</span>
            <span v-if="fieldErrors.organizationSlug" id="register-organization-slug-error" class="auth__field-error" role="alert">{{ fieldErrors.organizationSlug }}</span>
         </label>
         <label class="auth__field">
            <span class="auth__label">Ваше имя</span>
            <InputText
               id="register-full-name"
               data-register-field="fullName"
               name="full-name"
               v-model="fullName"
               autocomplete="name"
               required :aria-invalid="!!fieldErrors.fullName" :aria-describedby="fieldErrors.fullName ? 'register-full-name-error' : undefined"
               fluid
            />
            <span v-if="fieldErrors.fullName" id="register-full-name-error" class="auth__field-error" role="alert">{{ fieldErrors.fullName }}</span>
         </label>
         <label class="auth__field">
            <span class="auth__label">Email</span>
            <InputText
               id="register-email"
               data-register-field="email"
               name="email"
               v-model="email"
               type="email"
               autocomplete="email"
               required :aria-invalid="!!fieldErrors.email" :aria-describedby="fieldErrors.email ? 'register-email-error' : undefined"
               fluid
            />
            <span v-if="fieldErrors.email" id="register-email-error" class="auth__field-error" role="alert">{{ fieldErrors.email }}</span>
         </label>
         <label class="auth__field">
            <span class="auth__label">Пароль</span>
            <Password
               data-prime-password
               v-model="password"
               :feedback="false"
               toggle-mask
               autocomplete="new-password"
               :pt="{
                  pcInputText: {
                     root: {
                        id: 'register-password',
                        'data-register-field': 'password',
                        name: 'password',
                        autocomplete: 'new-password',
                        required: true,
                        'aria-invalid': !!fieldErrors.password,
                        'aria-describedby': fieldErrors.password ? 'register-password-hint register-password-error' : 'register-password-hint',
                     },
                  },
               }"
               fluid
            />
            <span id="register-password-hint" class="auth__field-hint">Не менее 8 символов.</span>
            <span v-if="fieldErrors.password" id="register-password-error" class="auth__field-error" role="alert">{{ fieldErrors.password }}</span>
         </label>
         <button class="button button--primary auth__submit" type="submit" :disabled="(loading)" :aria-busy="loading"><span>Создать организацию</span> <i v-if="loading" class="pi pi-spin pi-spinner" aria-hidden="true"></i></button>
      </form>
      <p class="auth__footer">
         Уже есть аккаунт?
         <RouterLink class="auth__link" :to="{ name: 'login' }"
            >Войти</RouterLink
         >
      </p>
   </AuthLayout>
</template>
