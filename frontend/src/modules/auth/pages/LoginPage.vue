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

const email = ref('');
const password = ref('');
const error = ref('');
const loading = ref(false);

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
         <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
         <label class="auth__field">
            <span class="auth__label">Email</span>
            <InputText id="login-email" name="email" v-model="email" type="email" autocomplete="email" fluid />
         </label>
         <label class="auth__field">
            <span class="auth__label">Пароль</span>
            <Password
               v-model="password"
               :feedback="false"
               toggle-mask
               autocomplete="current-password"
               :pt="{ pcInputText: { root: { id: 'login-password', name: 'password', autocomplete: 'current-password' } } }"
               fluid
            />
         </label>
         <Button type="submit" class="auth__submit" label="Войти" :loading="loading" />
      </form>
      <p class="auth__footer">
         Нет организации?
         <RouterLink class="auth__link" :to="{ name: 'register' }">Зарегистрироваться</RouterLink>
      </p>
   </AuthLayout>
</template>