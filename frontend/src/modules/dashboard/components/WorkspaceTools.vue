<script setup lang="ts">
import type { WorkspaceLayout } from '../workspace';
defineProps<{
   items: { key: WorkspaceLayout['tool']; label: string; icon: string }[];
   active: string;
   dirty: boolean;
   busy: boolean;
}>();
const emit = defineEmits<{
   select: [key: WorkspaceLayout['tool']];
   remember: [];
}>();
</script>
<template>
   <nav class="workspace-tools" aria-label="Инструменты рабочего стола">
      <button
         v-for="item in items"
         :key="item.key"
         class="button workspace-tools__item"
         :class="{ 'workspace-tools__item--active': active === item.key }"
         type="button"
         :aria-pressed="active === item.key"
         :disabled="busy"
         @click="emit('select', item.key)"
      >
         <svg
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.7"
            aria-hidden="true"
         >
            <path :d="item.icon" /></svg
         ><span>{{ item.label }}</span>
      </button>
      <button
         v-if="dirty"
         class="button workspace-tools__remember"
         type="button"
         :disabled="busy"
         @click="emit('remember')"
      >
         <span>{{ busy ? 'Сохранение…' : 'Запомнить раздел' }}</span>
      </button>
   </nav>
</template>
