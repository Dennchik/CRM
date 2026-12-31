<script setup lang="ts">
import { computed } from 'vue';

import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import { ROLE_LABELS } from '@/modules/auth/types';

const authStore = useAuthStore();
const productAccess = useProductAccessStore();
const descriptions: Record<string, string> = {
   'crm.companies': 'Работа с организациями',
   'crm.contacts': 'Люди и их связи с компаниями',
   'crm.leads': 'Потенциальные клиенты',
   'crm.deals': 'Работа с продажами',
   'crm.pipelines': 'Этапы продаж',
   'crm.activities': 'История взаимодействий',
   'tasks.tasks': 'Дела и сроки',
   'warehouse.documents': 'Документы, остатки и движения',
};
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
         }}». Перейдите к разделу, с которым хотите работать.
      </p>
      <nav class="dashboard__cards" aria-label="Продукты и разделы платформы">
         <RouterLink
            v-for="item in productAccess.mainNavigation"
            :key="item.item_code"
            class="dashboard__card"
            :to="item.to"
         >
            <span class="dashboard__card-value">{{ item.label }}</span>
            <span class="dashboard__card-label">{{
               descriptions[item.item_code]
            }}</span>
         </RouterLink>
      </nav>
   </section>
</template>
