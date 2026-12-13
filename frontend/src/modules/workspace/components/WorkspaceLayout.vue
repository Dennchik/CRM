<script setup lang="ts">
import { ref } from 'vue';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
const collapsed = ref(false);
</script>

<template>
   <div class="main-content app">
      <div class="workspace" :class="{ 'workspace--collapsed': collapsed }">
         <aside class="workspace__sidebar">
            <RouterLink class="workspace__brand" :to="{ name: 'dashboard' }">
               <span class="workspace__brand-mark">C</span>
               <span v-show="!collapsed" class="workspace__brand-name">Crystal CRM</span>
            </RouterLink>
            <nav class="workspace__nav">
               <RouterLink class="workspace__nav-item" :to="{ name: 'dashboard' }">
                  <i class="pi pi-th-large" />
                  <span v-show="!collapsed">Рабочая панель</span>
               </RouterLink>
            </nav>
            <button
               type="button"
               class="workspace__collapse"
               :aria-label="collapsed ? 'Развернуть меню' : 'Свернуть меню'"
               @click="collapsed = !collapsed"
            >
               <i class="pi" :class="collapsed ? 'pi-angle-right' : 'pi-angle-left'" />
            </button>
         </aside>
         <main class="main-content">
            <section class="workspace__content">
               <HeaderLayout />
               <RouterView />
            </section>
         </main>

      </div>
   </div>
</template>
