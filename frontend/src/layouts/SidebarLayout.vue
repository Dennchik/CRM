<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '@/stores/auth';

const collapsed = defineModel<boolean>('collapsed', { default: false });
const route = useRoute();
const authStore = useAuthStore();
const canManageProducts = computed(() => {
   const role = authStore.currentMembership?.role_code;
   return role === 'owner' || role === 'admin';
});

function isCurrentSection(path: string) {
   return path === '/'
      ? route.path === '/'
      : route.path === path || route.path.startsWith(`${path}/`);
}
</script>

<template>
   <aside class="workspace__sidebar">
      <div class="workspace__sidebar-header">
         <button
            type="button"
            class="button workspace__collapse-btn"
            :aria-label="collapsed ? 'Развернуть меню' : 'Свернуть меню'"
            @click="collapsed = !collapsed"
         >
            <i class="icon-menu_open icon" aria-hidden="true" />
         </button>
         <RouterLink
            v-show="!collapsed"
            class="workspace__brand"
            :to="{ name: 'dashboard' }"
         >
            <span class="workspace__brand-name">Crystal CRM</span>
         </RouterLink>
      </div>
      <nav class="workspace__nav">
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/overview'),
            }"
            :to="{ name: 'overview' }"
            aria-label="Обзор"
         >
            <i class="pi pi-chart-bar" aria-hidden="true" />
            <span v-show="!collapsed">Обзор</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{ 'workspace__nav-item--active': isCurrentSection('/') }"
            :to="{ name: 'dashboard' }"
            aria-label="Рабочий стол"
         >
            <i class="pi pi-th-large" aria-hidden="true" />
            <span v-show="!collapsed">Рабочий стол</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/companies'),
            }"
            :to="{ name: 'companies' }"
            aria-label="Компании"
         >
            <i class="pi pi-building" aria-hidden="true" />
            <span v-show="!collapsed">Компании</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/contacts'),
            }"
            :to="{ name: 'contacts' }"
            aria-label="Контакты"
         >
            <i class="pi pi-users" aria-hidden="true" />
            <span v-show="!collapsed">Контакты</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/leads'),
            }"
            :to="{ name: 'leads' }"
            aria-label="Лиды"
         >
            <i class="pi pi-inbox" aria-hidden="true" />
            <span v-show="!collapsed">Лиды</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/deals'),
            }"
            :to="{ name: 'deals' }"
            aria-label="Сделки"
         >
            <i class="pi pi-shopping-cart" aria-hidden="true" />
            <span v-show="!collapsed">Сделки</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/pipelines'),
            }"
            :to="{ name: 'pipelines' }"
            aria-label="Воронки"
         >
            <i class="pi pi-sitemap" aria-hidden="true" />
            <span v-show="!collapsed">Воронки</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/tasks'),
            }"
            :to="{ name: 'tasks' }"
            aria-label="Задачи"
         >
            <i class="pi pi-check-square" aria-hidden="true" />
            <span v-show="!collapsed">Задачи</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/activities'),
            }"
            :to="{ name: 'activities' }"
            aria-label="Активности"
         >
            <i class="pi pi-history" aria-hidden="true" />
            <span v-show="!collapsed">Активности</span>
         </RouterLink>
         <RouterLink
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/warehouse'),
            }"
            :to="{ name: 'warehouse-warehouses' }"
            aria-label="Складской учёт"
         >
            <i class="pi pi-box" aria-hidden="true" />
            <span v-show="!collapsed">Складской учёт</span>
         </RouterLink>
         <RouterLink
            v-if="canManageProducts"
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection(
                  '/platform/products'
               ),
            }"
            :to="{ name: 'platform-products' }"
            aria-label="Продукты организации"
         >
            <i class="pi pi-cog" aria-hidden="true" />
            <span v-show="!collapsed">Продукты</span>
         </RouterLink>
         <RouterLink
            v-if="authStore.isPlatformOperator"
            class="workspace__nav-item"
            :class="{
               'workspace__nav-item--active': isCurrentSection('/platform/tdm'),
            }"
            :to="{ name: 'platform-tdm' }"
            aria-label="Администрирование платформы"
         >
            <i class="pi pi-server" aria-hidden="true" />
            <span v-show="!collapsed">TDM</span>
         </RouterLink>
      </nav>
   </aside>
</template>
