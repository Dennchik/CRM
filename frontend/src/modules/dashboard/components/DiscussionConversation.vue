<script setup lang="ts">
import {
   nextTick,
   onMounted,
   onScopeDispose,
   useTemplateRef,
   watch,
} from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useDiscussionTimeline } from '../useDiscussionTimeline';
import { eventDescription } from '@/modules/tasks/timeline';
import TaskMentionPicker from './TaskMentionPicker.vue';

const props = defineProps<{
   taskId: string;
   archived: boolean;
   updatedAt?: string;
   readonlyLabel?: string;
   resource?: 'tasks' | 'task-projects' | 'messenger/chats';
}>();
const timeline = useDiscussionTimeline(
   () => props.taskId,
   () => props.resource ?? 'tasks'
);
const emit = defineEmits<{ activity: [] }>();
const messages = useTemplateRef<HTMLElement>('messages');
let readTimer: ReturnType<typeof setTimeout> | undefined;
function canRead() {
   const container = messages.value;
   return (
      !!props.taskId &&
      !!container &&
      !!container.getClientRects().length &&
      document.visibilityState !== 'hidden' &&
      document.hasFocus() &&
      container.scrollHeight - container.scrollTop - container.clientHeight <=
         40
   );
}
function scheduleRead() {
   clearTimeout(readTimer);
   if (!canRead()) return;
   // Короткая выдержка исключает прочтение при быстром переключении диалогов.
   readTimer = setTimeout(() => {
      if (canRead()) void timeline.markRead();
   }, 500);
}
watch(timeline.readVersion, () => emit('activity'));
watch(
   () => props.taskId,
   () => clearTimeout(readTimer),
   { flush: 'sync' }
);
onMounted(() => {
   window.addEventListener('focus', scheduleRead);
   document.addEventListener('visibilitychange', scheduleRead);
});
onScopeDispose(() => {
   clearTimeout(readTimer);
   window.removeEventListener('focus', scheduleRead);
   document.removeEventListener('visibilitychange', scheduleRead);
});
watch(
   () => props.updatedAt,
   () => {
      if (props.taskId && !timeline.loading.value) void timeline.load('new');
   }
);
watch(timeline.entries, async (current, previous) => {
   if (current.at(-1)?.position !== previous.at(-1)?.position) emit('activity');
   const container = messages.value;
   if (!container) return;
   const height = container.scrollHeight;
   const top = container.scrollTop;
   const atBottom = height - top - container.clientHeight < 80;
   const older =
      previous[0] && current[0] && current[0].position < previous[0].position;
   await nextTick();
   if (older) container.scrollTop = top + container.scrollHeight - height;
   else if (!previous.length || atBottom)
      container.scrollTop = container.scrollHeight;
   scheduleRead();
});
function formatTime(value: string) {
   return new Intl.DateTimeFormat('ru-RU', {
      dateStyle: 'medium',
      timeStyle: 'short',
   }).format(new Date(value));
}
</script>

<template>
   <section class="task-conversation" aria-label="Обсуждение и действия">
      <header class="task-conversation__header">
         <h3>Обсуждение и действия</h3>
         <button
            class="button button--secondary"
            type="button"
            :disabled="timeline.loading.value"
            @click="timeline.load('new')"
         >
            <span>Обновить ленту</span>
         </button>
      </header>
      <div
         ref="messages"
         class="task-conversation__messages"
         :aria-busy="timeline.loading.value"
         tabindex="0"
         :aria-label="
            resource === 'task-projects' ? 'Лента проекта' : 'Лента задачи'
         "
         @scroll.passive="scheduleRead"
         @focusin="scheduleRead"
         @pointerenter="scheduleRead"
      >
         <ContentPreloader
            :loading="timeline.loading.value"
            label="Загрузка обсуждения…"
         />
         <button
            v-if="timeline.hasOlder.value"
            class="button button--secondary task-conversation__older"
            type="button"
            :disabled="timeline.loadingOlder.value"
            @click="timeline.load('older')"
         >
            <span>{{
               timeline.loadingOlder.value
                  ? 'Загрузка…'
                  : 'Предыдущие сообщения и действия'
            }}</span>
         </button>
         <p v-if="timeline.error.value" role="alert">
            {{ timeline.error.value }}
            <button
               class="button button--secondary"
               type="button"
               @click="timeline.load()"
            >
               <span>Повторить</span>
            </button>
         </p>
         <p
            v-if="
               !timeline.loading.value &&
               !timeline.error.value &&
               !timeline.entries.value.length
            "
            class="task-conversation__empty"
         >
            Сообщений и действий пока нет. Начните обсуждение.
         </p>
         <ol class="task-conversation__entries">
            <li
               v-for="entry in timeline.entries.value"
               :key="entry.id"
               class="task-conversation__entry"
               :class="{
                  'task-conversation__entry--own':
                     entry.kind === 'message' &&
                     entry.author_id === timeline.currentUserId.value,
                  'task-conversation__entry--event': entry.kind === 'event',
               }"
            >
               <span class="task-conversation__author">{{
                  entry.author_name ?? 'Участник'
               }}</span>
               <p class="task-conversation__body">
                  {{
                     entry.kind === 'message'
                        ? entry.body
                        : eventDescription(entry)
                  }}
               </p>
               <p
                  v-if="entry.mentions?.length"
                  class="task-conversation__mention-label"
               >
                  Упомянуты:
                  {{
                     entry.mentions
                        .map((member) => `@${member.name}`)
                        .join(', ')
                  }}
               </p>
               <time
                  class="task-conversation__time"
                  :datetime="entry.created_at"
                  >{{ formatTime(entry.created_at) }}</time
               >
            </li>
         </ol>
      </div>
      <form
         v-if="timeline.canSend.value && !archived"
         class="task-conversation__composer"
         @submit.prevent="timeline.send()"
      >
         <label
            class="task-conversation__label"
            :for="`discussion-message-${resource ?? 'tasks'}-${taskId}`"
            >{{
               resource === 'task-projects'
                  ? 'Сообщение в проект'
                  : 'Сообщение участникам задачи'
            }}</label
         >
         <textarea
            :id="`discussion-message-${resource ?? 'tasks'}-${taskId}`"
            v-model="timeline.draft.value"
            rows="2"
            maxlength="4000"
            placeholder="Напишите сообщение…"
            :disabled="timeline.sending.value"
            @keydown.ctrl.enter.prevent="timeline.send()"
         ></textarea>
         <TaskMentionPicker
            :resource="resource"
            v-if="timeline.attentionAvailable.value"
            :task-id="taskId"
            :selected="timeline.mentions.value"
            :disabled="timeline.sending.value"
            @add="timeline.addMention"
            @remove="timeline.removeMention"
         />
         <div class="task-conversation__send">
            <span>Ctrl + Enter · {{ timeline.draft.value.length }}/4000</span
            ><button
               class="button button--primary"
               type="submit"
               :disabled="
                  timeline.sending.value || !timeline.draft.value.trim()
               "
            >
               <span>{{
                  timeline.sending.value ? 'Отправка…' : 'Отправить'
               }}</span>
            </button>
         </div>
         <p v-if="timeline.sendError.value" role="alert">
            {{ timeline.sendError.value }} Текст сохранён. Повторите отправку.
         </p>
      </form>
      <p
         v-else-if="!timeline.loading.value && !timeline.error.value"
         class="task-conversation__readonly"
      >
         {{
            archived
               ? 'Объект в архиве. Обсуждение доступно только для чтения.'
               : (readonlyLabel ??
                 'Отправка сообщений недоступна с текущими правами.')
         }}
      </p>
      <p
         v-if="timeline.readError.value"
         class="task-conversation__readonly"
         role="alert"
      >
         Не удалось сохранить прочтение. {{ timeline.readError.value }}
         <button
            class="button button--secondary"
            type="button"
            @click="scheduleRead"
         >
            <span>Повторить</span>
         </button>
      </p>
   </section>
</template>
