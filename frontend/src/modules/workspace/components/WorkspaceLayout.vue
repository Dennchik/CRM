<script setup lang="ts">
import { ref } from 'vue';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
import SidebarLayout from '@/layouts/SidebarLayout.vue';

const collapsed = ref(false);
</script>

<template>
   <div class="app">
      <a class="workspace__skip-link" href="#workspace-content">Перейти к содержимому</a>
      <main class="main-content" :class="{ 'workspace--collapsed': collapsed }">
         <div class="main-content__content">
            <SidebarLayout v-model:collapsed="collapsed" />

            <div class="workspace">
               <div class="workspace__header">
                  <HeaderLayout />
               </div>
               <div id="workspace-content" class="workspace__content" tabindex="-1">
                  <RouterView v-slot="{ Component, route }">
                     <component :is="Component" :key="route.path" />
                  </RouterView>
               </div>
            </div>
         </div>
      </main>
   </div>
</template>
