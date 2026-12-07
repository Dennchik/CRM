<script setup lang="ts">
import { onMounted } from 'vue';
import { useRouter } from 'vue-router';
import Select from 'primevue/select';

import { useAppStore } from '@/stores/app';
import { useAuthStore } from '@/stores/auth';

const appStore = useAppStore();
const authStore = useAuthStore();
const router = useRouter();

onMounted(() => {
   if (authStore.isAuthenticated) {
      authStore.fetchMe().catch(() => authStore.logout());
   }
});

function onTenantChange(tenantId: string) {
   authStore.setTenant(tenantId);
}

function logout() {
   authStore.logout();
   router.push({ name: 'login' });
}
</script>

<template>
   <div class="app">
      <header class="app__header">
         <RouterLink class="app__brand" :to="{ name: 'dashboard' }" aria-label="Crystal CRM — главная">
            <span class="app__brand-mark">C</span>
            <span>Crystal CRM</span>
         </RouterLink>
         <div class="app__actions">
            <template v-if="authStore.isAuthenticated">
               <Select
                  v-if="authStore.memberships.length > 0"
                  class="app__org-select"
                  :model-value="authStore.tenantId"
                  :options="authStore.memberships"
                  option-label="organization_name"
                  option-value="tenant_id"
                  placeholder="Организация"
                  @update:model-value="onTenantChange"
               />
               <span class="app__user">{{ authStore.user?.full_name }}</span>
               <Button label="Выйти" severity="secondary" text @click="logout" />
            </template>
            <template v-else>
               <RouterLink class="app__link" :to="{ name: 'login' }">Вход</RouterLink>
               <RouterLink class="app__link" :to="{ name: 'register' }">Регистрация</RouterLink>
               <span class="app__version">Foundation · {{ appStore.version }}</span>
            </template>
         </div>
      </header>

      <main class="app__main">
         <RouterView />
      </main>
   </div>
</template>