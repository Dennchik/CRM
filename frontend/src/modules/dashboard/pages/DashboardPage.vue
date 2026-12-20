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
         }}». Перейдите к разделу, с которым хотите работать.
      </p>
      <nav class="dashboard__cards" aria-label="Разделы CRM">
         <RouterLink class="dashboard__card" :to="{ name: 'companies' }">
            <span class="dashboard__card-value">Компании</span>
            <span class="dashboard__card-label">Работа с организациями</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'contacts' }">
            <span class="dashboard__card-value">Контакты</span>
            <span class="dashboard__card-label">Люди и их связи с компаниями</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'leads' }">
            <span class="dashboard__card-value">Лиды</span>
            <span class="dashboard__card-label">Потенциальные клиенты</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'deals' }">
            <span class="dashboard__card-value">Сделки</span>
            <span class="dashboard__card-label">Работа с продажами</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'tasks' }">
            <span class="dashboard__card-value">Задачи</span>
            <span class="dashboard__card-label">Дела и сроки</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'pipelines' }">
            <span class="dashboard__card-value">Воронки</span>
            <span class="dashboard__card-label">Этапы продаж</span>
         </RouterLink>
         <RouterLink class="dashboard__card" :to="{ name: 'activities' }">
            <span class="dashboard__card-value">Активности</span>
            <span class="dashboard__card-label">История взаимодействий</span>
         </RouterLink>
      </nav>
   </section>
</template>
