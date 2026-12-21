<script setup lang="ts">
defineProps<{
   offset: number;
   limit: number;
   total: number;
   loading: boolean;
}>();

const emit = defineEmits<{
   prev: [];
   next: [];
}>();
</script>

<template>
   <footer>
      <button
         class="button button--primary"
         type="button"
         :disabled="loading || offset === 0"
         @click="emit('prev')"
      >
         <span>Назад</span>
      </button>
      <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
      <button
         class="button button--primary"
         type="button"
         :disabled="loading || offset + limit >= total"
         @click="emit('next')"
      >
         <span>Вперёд</span>
      </button>
   </footer>
</template>
