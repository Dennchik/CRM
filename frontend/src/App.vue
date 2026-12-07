<script setup lang="ts">
import { useAppStore } from '@/stores/app';

const appStore = useAppStore();
</script>

<template>
   <div class="app">
      <header class="app__header">
         <a class="app__brand" href="/" aria-label="Crystal CRM — главная">
            <span class="app__brand-mark">C</span>
            <span>Crystal CRM</span>
         </a>
         <span class="app__version">Foundation · {{ appStore.version }}</span>
      </header>

      <main class="app__main">
         <RouterView />
      </main>
   </div>
</template>
