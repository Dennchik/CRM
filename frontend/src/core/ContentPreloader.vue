<script setup lang="ts">
withDefaults(
   defineProps<{
      loading: boolean;
      label?: string;
      overlay?: boolean;
      showLabel?: boolean;
   }>(),
   {
      label: 'Загрузка…',
      overlay: false,
      showLabel: true,
   }
);
</script>

<template>
   <Transition name="preloader">
      <div
         v-if="loading"
         class="preloader"
         :class="{ 'preloader--overlay': overlay }"
         role="status"
         :aria-label="label"
         aria-live="polite"
      >
         <span class="preloader__spinner" aria-hidden="true"></span>
         <span v-if="showLabel" class="preloader__label">{{ label }}</span>
      </div>
   </Transition>
</template>
