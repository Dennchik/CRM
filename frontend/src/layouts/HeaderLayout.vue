<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import Select from 'primevue/select';

import { useAppStore } from '@/stores/app';
import { useAuthStore } from '@/stores/auth';
import { ROLE_LABELS } from '@/modules/auth/types';

const appStore = useAppStore();
const authStore = useAuthStore();
const router = useRouter();
const organizationSelectKey = ref(0);

const roleLabel = computed(
   () => ROLE_LABELS[authStore.currentMembership?.role_code ?? ''] ?? 'Участник'
);

async function leaveCurrentPage() {
   if (router.currentRoute.value.name === 'dashboard') return true;
   const failure = await router.push({ name: 'dashboard' });
   return !failure;
}

async function onTenantChange(tenantId: string) {
   if (tenantId === authStore.tenantId) return;
   if (!(await leaveCurrentPage())) {
      organizationSelectKey.value += 1;
      return;
   }
   authStore.setTenant(tenantId);
}

async function logout() {
   if (!(await leaveCurrentPage())) return;
   await authStore.logout();
   router.push({ name: 'login' });
}
</script>

<template>
   <header class="header">
      <div class="header__actions">
         <template v-if="authStore.user">
            <Select
               v-if="authStore.memberships.length > 0"
               :key="organizationSelectKey"
               class="header__org-select"
               aria-label="Текущая организация"
               :model-value="authStore.tenantId"
               :options="authStore.memberships"
               option-label="organization_name"
               option-value="tenant_id"
               placeholder="Организация"
               @update:model-value="onTenantChange"
            />
            <span class="header__user">
               {{ authStore.user.full_name }}
               <span class="header__role">({{ roleLabel }})</span>
            </span>
            <button class="button button--primary" @click="logout">
               <span>Выйти</span>
            </button>
         </template>
         <span v-else class="header__version"
            >Foundation · {{ appStore.version }}</span
         >
      </div>
   </header>
</template>
