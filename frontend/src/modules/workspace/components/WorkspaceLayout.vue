<script setup lang="ts">
import { ref } from 'vue';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
import SidebarLayout from '@/layouts/SidebarLayout.vue';
const collapsed = ref(false);
</script>

<template>
   <div class="main-content app">
      <div class="workspace" :class="{ 'workspace--collapsed': collapsed }">
         <SidebarLayout v-model:collapsed="collapsed" />

         <main class="main-content">
            <div class="mesher-bg"></div>

            <header class="main-content__header container">
               <HeaderLayout />
            </header>
            <section class="workspace__content">
               <RouterView />
            </section>
         </main>
      </div>
   </div>
</template>
