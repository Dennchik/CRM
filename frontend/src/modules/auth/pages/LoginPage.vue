<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import Message from 'primevue/message';

import { initPasswordFields } from '@/assets/password-field';
import { extractApiError } from '@/core/api';
import AuthLayout from '@/modules/auth/components/AuthLayout.vue';
import { useAuthStore } from '@/stores/auth';

const authStore = useAuthStore();
const router = useRouter();

const email = ref('');
const password = ref('');
const error = ref('');
const loading = ref(false);

onMounted(() => {
   initPasswordFields();
});

async function submit() {
   error.value = '';
   if (!email.value || !password.value) {
      error.value = 'Заполните email и пароль.';
      return;
   }

   loading.value = true;
   try {
      await authStore.login({ email: email.value, password: password.value });
      router.push({ name: 'dashboard' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <AuthLayout title="Вход">
      <form class="auth__form" @submit.prevent="submit">
         <Message
            class="auth__error"
            v-if="error"
            severity="error"
            :closable="false"
            >{{ error }}</Message
         >
         <label class="auth__field">
            <span class="auth__label">Email</span>
            <input
               class="auth__input"
               id="login-email"
               name="email"
               v-model="email"
               type="email"
               autocomplete="email"
            />
         </label>
         <label class="auth__field">
            <span class="auth__label">Пароль</span>
            <span class="auth__input password-field" data-password-container>
               <input
                  id="password"
                  name="password"
                  type="password"
                  data-password-input
                  autocomplete="current-password"
                  v-model="password"
                  required
               />
            </span>
         </label>
         <button
            class="button button--primary auth__submit"
            type="submit"
            :disabled="loading"
            :aria-busy="loading"
         >
            <span>Войти</span>
            <i
               v-if="loading"
               class="pi pi-spin pi-spinner"
               aria-hidden="true"
            ></i>
            <i v-else class="pi pi-refresh" aria-hidden="true"></i>
         </button>
      </form>
      <p class="auth__footer">
         Нет организации?
         <RouterLink class="auth__link" :to="{ name: 'register' }"
            >Зарегистрироваться</RouterLink
         >
      </p>
   </AuthLayout>
</template>
