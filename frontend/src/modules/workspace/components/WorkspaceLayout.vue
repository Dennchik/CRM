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
            <!-- HTML -->
            <div class="mesher-bg">
               <span class="mesh-blob b1"></span>
               <span class="mesh-blob b2"></span>
               <span class="mesh-blob b3"></span>
               <span class="mesh-blob b4"></span>
            </div>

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
