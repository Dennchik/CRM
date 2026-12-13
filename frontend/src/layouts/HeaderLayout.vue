<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import Select from 'primevue/select';

import { useAppStore } from '@/stores/app';
import { useAuthStore } from '@/stores/auth';
import { ROLE_LABELS } from '@/modules/auth/types';

const appStore = useAppStore();
const authStore = useAuthStore();
const router = useRouter();

const roleLabel = computed(
   () => ROLE_LABELS[authStore.currentMembership?.role_code ?? ''] ?? 'Участник',
);

function onTenantChange(tenantId: string) {
   authStore.setTenant(tenantId);
}

async function logout() {
   await authStore.logout();
   router.push({ name: 'login' });
}
</script>

<template>
   <header class="app__header">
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
            <span class="app__user">
                  {{ authStore.user.full_name }}
                  <span class="app__role">({{ roleLabel }})</span>
               </span>
            <Button label="Выйти" severity="secondary" text @click="logout" />
         </template>
         <span v-else class="app__version">Foundation · {{ appStore.version }}</span>
      </div>
   </header>


</template>