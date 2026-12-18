<script setup lang="ts">
const collapsed = defineModel<boolean>('collapsed', { default: false });
</script>

<template>
   <aside class="workspace__sidebar">
      <div class="workspace__sidebar-header">
         <RouterLink class="workspace__brand" :to="{ name: 'dashboard' }">
            <button
               type="button"
               class="workspace__collapse-btn"
               :aria-label="collapsed ? 'Развернуть меню' : 'Свернуть меню'"
               @click="collapsed = !collapsed"
            >
               <i class="icon-sidebar-collapse icon" />
            </button>
            <span v-show="!collapsed" class="workspace__brand-name"
               >Crystal CRM</span
            >
         </RouterLink>
      </div>
      <nav class="workspace__nav">
         <RouterLink class="workspace__nav-item" :to="{ name: 'dashboard' }">
            <i class="pi pi-th-large" />
            <span v-show="!collapsed">Рабочая панель</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'companies' }">
            <i class="pi pi-building" />
            <span v-show="!collapsed">Компании</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'contacts' }">
            <i class="pi pi-users" />
            <span v-show="!collapsed">Контакты</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'leads' }">
            <i class="pi pi-inbox" />
            <span v-show="!collapsed">Лиды</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'deals' }">
            <i class="pi pi-shopping-cart" />
            <span v-show="!collapsed">Сделки</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'pipelines' }">
            <i class="pi pi-sitemap" />
            <span v-show="!collapsed">Воронки</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'tasks' }">
            <i class="pi pi-check-square" />
            <span v-show="!collapsed">Задачи</span>
         </RouterLink>
         <RouterLink class="workspace__nav-item" :to="{ name: 'activities' }">
            <i class="pi pi-history" />
            <span v-show="!collapsed">Активности</span>
         </RouterLink>
      </nav>
   </aside>
</template>
