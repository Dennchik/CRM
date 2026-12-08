<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import Select from 'primevue/select';

import { useAppStore } from '@/stores/app';
import { useAuthStore } from '@/stores/auth';

const appStore = useAppStore();
const authStore = useAuthStore();
const router = useRouter();
const route = useRoute();
const isAuthPage = computed(() => route.name === 'login' || route.name === 'register');

onMounted(() => {
   if (authStore.isAuthenticated) {
      authStore.fetchMe().catch(() => {
         authStore.logout();
         router.push({ name: 'login' });
      });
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
      <header v-if="!isAuthPage" class="app__header">
         <RouterLink class="app__brand" :to="{ name: 'dashboard' }" aria-label="Crystal CRM — главная">
            <span class="app__brand-mark">C</span>
            <span>Crystal CRM</span>
         </RouterLink>
         <div class="app__actions">
            <template v-if="authStore.user">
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
               <span class="app__user">{{ authStore.user.full_name }}</span>
               <Button label="Выйти" severity="secondary" text @click="logout" />
            </template>
            <span v-else class="app__version">Foundation · {{ appStore.version }}</span>
         </div>
      </header>

      <main class="app__main" :class="{ 'app__main--full': isAuthPage }">
         <RouterView />
      </main>
   </div>
</template>