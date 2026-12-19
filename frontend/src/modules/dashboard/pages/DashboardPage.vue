<script setup lang="ts">
import { computed } from 'vue';

import { useAuthStore } from '@/stores/auth';
import { ROLE_LABELS } from '@/modules/auth/types';

const authStore = useAuthStore();
const organization = computed(() => authStore.currentMembership);
const roleLabel = computed(
   () => ROLE_LABELS[organization.value?.role_code ?? ''] ?? 'Участник'
);
</script>

<template>
   <section class="dashboard">
      <span class="dashboard__eyebrow">Рабочее пространство</span>
      <h1 class="dashboard__title">Рабочий стол</h1>
      <p class="dashboard__description">
         Здравствуйте, {{ authStore.user?.full_name }}. Вы работаете в
         организации «{{ organization?.organization_name ?? '—' }}» в роли «{{
            roleLabel
         }}». Модули CRM — компании, контакты, сделки и задачи — появятся на
         следующих этапах.
      </p>
      <div class="dashboard__cards">
         <div class="dashboard__card">
            <span class="dashboard__card-label">Организация</span>
            <span class="dashboard__card-value">{{
               organization?.organization_name ?? '—'
            }}</span>
         </div>
         <div class="dashboard__card">
            <span class="dashboard__card-label">Ваша роль</span>
            <span class="dashboard__card-value">{{ roleLabel }}</span>
         </div>
      </div>
   </section>
</template>
