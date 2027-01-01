<script setup lang="ts">
import { ref, watch } from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import type { Task } from '@/modules/tasks/types';
import { eventDescription } from '@/modules/tasks/timeline';
import type { ConversationFilter } from '@/modules/tasks/timeline';
export type ConversationRow = Pick<
   Task,
   | 'id'
   | 'title'
   | 'updated_at'
   | 'last_entry'
   | 'unread_count'
   | 'mention_count'
> & { kind?: 'task' | 'project' | 'direct' | 'group' | 'channel' };
const props = defineProps<{
   rows: ConversationRow[];
   selectedId: string;
   loading: boolean;
   error: string;
   total: number;
   offset: number;
   search: string;
   canManage: boolean;
   allTools?: boolean;
   channelMode?: boolean;
   filter: ConversationFilter;
   attentionAvailable: boolean;
}>();
const emit = defineEmits<{
   select: [
      id: string,
      kind: 'task' | 'project' | 'direct' | 'group' | 'channel',
   ];
   search: [value: string];
   page: [direction: -1 | 1];
   refresh: [];
   filter: [value: ConversationFilter];
}>();
const filters: { value: ConversationFilter; label: string }[] = [
   { value: 'all', label: 'Все' },
   { value: 'unread', label: 'Непрочитанные' },
   { value: 'mentions', label: 'С упоминанием' },
];
const query = ref(props.search);
watch(
   () => props.search,
   (value) => {
      query.value = value;
   }
);
function preview(task: ConversationRow): string {
   const entry = task.last_entry;
   if (!entry) return 'Пока нет сообщений и действий';
   return `${entry.author_name ?? 'Участник'}: ${entry.kind === 'message' ? entry.body : eventDescription(entry)}`;
}
function dateLabel(value: string) {
   return new Intl.DateTimeFormat('ru-RU', {
      day: 'numeric',
      month: 'short',
   }).format(new Date(value));
}
</script>
<template>
   <aside
      class="task-workspace__list"
      :aria-label="
         channelMode ? 'Каналы' : allTools ? 'Все диалоги' : 'Диалоги задач'
      "
   >
      <header class="task-workspace__list-header">
         <form
            class="task-workspace__search"
            role="search"
            @submit.prevent="emit('search', query)"
         >
            <input
               v-model="query"
               type="search"
               maxlength="200"
               :placeholder="
                  channelMode
                     ? 'Найти канал'
                     : allTools
                       ? 'Найти диалог'
                       : 'Найти задачу'
               "
               :aria-label="
                  channelMode
                     ? 'Поиск каналов'
                     : allTools
                       ? 'Поиск диалогов'
                       : 'Поиск задач'
               "
            /><button
               class="button button--secondary"
               type="submit"
               :disabled="loading"
               aria-label="Найти"
            >
               <span>Найти</span></button
            ><slot name="create"
               ><RouterLink
                  v-if="canManage"
                  class="button button--primary task-workspace__create"
                  to="/tasks/new"
                  aria-label="Создать задачу"
                  >+</RouterLink
               ></slot
            >
         </form>
         <div
            v-if="attentionAvailable"
            class="task-workspace__filters"
            aria-label="Фильтры обсуждений"
         >
            <button
               v-for="item in filters"
               :key="item.value"
               class="button task-workspace__filter"
               :class="{
                  'task-workspace__filter--active': filter === item.value,
               }"
               type="button"
               :aria-pressed="filter === item.value"
               @click="emit('filter', item.value)"
            >
               <span>{{ item.label }}</span>
            </button>
         </div>
      </header>
      <slot name="toolbar" />
      <div class="task-workspace__conversations" :aria-busy="loading">
         <ContentPreloader
            :loading="loading"
            label="Загрузка диалогов…"
            overlay
         />
         <p v-if="error" class="task-workspace__notice" role="alert">
            {{ error }}
            <button
               class="button button--secondary"
               type="button"
               @click="emit('refresh')"
            >
               <span>Повторить</span>
            </button>
         </p>
         <ul :inert="loading">
            <li v-for="task in rows" :key="task.id">
               <button
                  class="button task-workspace__conversation"
                  :class="{
                     'task-workspace__conversation--active':
                        selectedId === task.id,
                  }"
                  type="button"
                  :aria-pressed="selectedId === task.id"
                  @click="emit('select', task.id, task.kind ?? 'task')"
               >
                  <span class="task-workspace__avatar" aria-hidden="true">{{
                     task.kind && task.kind !== 'task'
                        ? task.title.slice(0, 1)
                        : '✓'
                  }}</span><span class="task-workspace__preview"
                     ><span class="task-workspace__subject">{{
                        task.title
                     }}</span
                     ><span
                        class="task-workspace__snippet"
                        :title="preview(task)"
                        >{{ preview(task) }}</span
                     ></span
                  ><time
                     class="task-workspace__date"
                     :datetime="task.last_entry?.created_at ?? task.updated_at"
                     >{{
                        dateLabel(
                           task.last_entry?.created_at ?? task.updated_at
                        )
                     }}</time
                  >
                  <span
                     v-if="task.unread_count"
                     class="task-workspace__badge"
                     :aria-label="`Непрочитанных записей: ${task.unread_count}`"
                     >{{
                        task.unread_count > 99 ? '99+' : task.unread_count
                     }}</span
                  >
                  <span
                     v-if="task.mention_count"
                     class="task-workspace__badge task-workspace__badge--mention"
                     :aria-label="`Непрочитанных упоминаний: ${task.mention_count}`"
                     >@</span
                  >
               </button>
            </li>
         </ul>
         <p
            v-if="!loading && !error && !rows.length"
            class="task-workspace__notice"
         >
            {{ channelMode ? 'Каналы не найдены.' : 'Диалоги не найдены.' }}
         </p>
      </div>
      <footer v-if="total > 10" class="task-workspace__pagination">
         <button
            class="button button--secondary"
            type="button"
            :disabled="loading || offset === 0"
            @click="emit('page', -1)"
         >
            <span>Предыдущая</span></button
         ><button
            class="button button--secondary"
            type="button"
            :disabled="loading || offset + 10 >= total"
            @click="emit('page', 1)"
         >
            <span>Следующая</span>
         </button>
      </footer>
   </aside>
</template>
