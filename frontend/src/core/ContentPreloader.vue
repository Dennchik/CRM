<script setup lang="ts">
withDefaults(
   defineProps<{
      loading: boolean;
      label?: string;
      overlay?: boolean;
   }>(),
   {
      label: 'Загрузка…',
      overlay: false,
   },
);
</script>

<template>
   <Transition name="preloader">
      <div
         v-if="loading"
         class="preloader"
         :class="{ 'preloader--overlay': overlay }"
         role="status"
         aria-live="polite"
      >
         <span class="preloader__spinner" aria-hidden="true"></span>
         <span class="preloader__label">{{ label }}</span>
      </div>
   </Transition>
</template>
