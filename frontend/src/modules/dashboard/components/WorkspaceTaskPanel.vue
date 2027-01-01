<script setup lang="ts">
import { computed } from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import type { Task } from '@/modules/tasks/types';
import DiscussionConversation from './DiscussionConversation.vue';
const props = defineProps<{
   task: Task | null;
   loading: boolean;
   error: string;
   selectedId: string;
   projectName?: string;
   allTools?: boolean;
}>();
const emit = defineEmits<{ back: []; retry: []; activity: [] }>();
const participants = computed(() =>
   props.task
      ? new Set(
           [
              props.task.creator_id,
              props.task.owner_id,
              ...props.task.helper_ids,
              ...props.task.observer_ids,
           ].filter(Boolean)
        ).size
      : 0
);
</script>

<template>
   <section
      class="task-workspace__detail"
      aria-label="Диалог задачи"
      :aria-busy="loading"
   >
      <ContentPreloader :loading="loading" label="Загрузка диалога…" overlay />
      <header v-if="selectedId" class="task-workspace__detail-header">
         <button
            class="button button--secondary task-workspace__back"
            type="button"
            @click="emit('back')"
         >
            <span>{{ projectName ? 'К задачам проекта' : 'К списку' }}</span>
         </button>
         <span class="task-workspace__avatar" aria-hidden="true">✓</span>
         <div>
            <h2>{{ task?.title ?? 'Обсуждение задачи' }}</h2>
            <p v-if="task">
               Участников задачи: {{ participants }}
               <RouterLink :to="`/tasks/${selectedId}`"
                  >Открыть задачу</RouterLink
               >
            </p>
         </div>
      </header>
      <p v-if="error" class="task-workspace__notice" role="alert">
         {{ error }}
         <button
            class="button button--secondary"
            type="button"
            @click="emit('retry')"
         >
            <span>Повторить</span>
         </button>
      </p>
      <div
         v-show="selectedId && !loading && !error"
         class="task-workspace__thread"
      >
         <DiscussionConversation
            :task-id="selectedId"
            :archived="!!task?.archived_at"
            :updated-at="task?.updated_at"
            @activity="emit('activity')"
         />
      </div>
      <div v-if="!selectedId && !loading" class="task-workspace__empty">
         <span class="task-workspace__empty-icon" aria-hidden="true">✓</span>
         <h2>{{ allTools ? 'Выберите диалог' : 'Выберите диалог задачи' }}</h2>
         <p>
            {{
               allTools
                  ? 'Откройте диалог в списке слева.'
                  : 'Здесь — обсуждение задачи и действия участников.'
            }}
         </p>
      </div>
   </section>
</template>
