<script setup lang="ts">
import { ref } from 'vue';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
import SidebarLayout from '@/layouts/SidebarLayout.vue';

const collapsed = ref(false);
</script>

<template>
   <div class="app">
      <main class="main-content" :class="{ 'workspace--collapsed': collapsed }">
         <div class="main-content__content">
            <SidebarLayout v-model:collapsed="collapsed" />

            <div class="workspace">
               <div class="workspace__header">
                  <HeaderLayout />
               </div>
               <div class="workspace__content">
                  <RouterView />
               </div>
            </div>
         </div>
      </main>
   </div>
</template>
