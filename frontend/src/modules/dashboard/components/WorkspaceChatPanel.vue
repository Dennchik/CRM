<script setup lang="ts">
import { nextTick, ref, useTemplateRef, watch } from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useAuthStore } from '@/stores/auth';
import DiscussionConversation from './DiscussionConversation.vue';
import TaskMentionPicker from './TaskMentionPicker.vue';
import type { Chat, ChatMember } from '../useChatWorkspace';
const props = defineProps<{
   chat: Chat | null;
   members: ChatMember[];
   loading: boolean;
   error: string;
   busy: boolean;
   commandError: string;
   canWrite: boolean;
   channelMode?: boolean;
}>();
const emit = defineEmits<{
   back: [];
   retry: [];
   activity: [];
   command: [
      path: string,
      method: 'post' | 'put' | 'patch' | 'delete',
      data?: unknown,
      resource?: 'chats' | 'channels',
   ];
}>();
const auth = useAuthStore();
const managing = ref(false),
   name = ref('');
const management = useTemplateRef<HTMLDialogElement>('management');
watch(managing, async (open) => {
   await nextTick();
   if (open) {
      emit('retry');
      management.value?.showModal();
   } else management.value?.close();
});
watch(
   () => props.chat?.id,
   () => {
      managing.value = false;
      name.value = props.chat?.title ?? '';
   }
);
watch(
   () => props.chat?.title,
   (value) => {
      name.value = value ?? '';
   }
);
</script>
<template>
   <section
      class="task-workspace__detail"
      :aria-label="
         channelMode || chat?.kind === 'channel' ? 'Канал' : 'Чат сотрудников'
      "
   >
      <ContentPreloader :loading="loading && !chat" label="Загрузка чата…" />
      <p v-if="error" class="task-workspace__notice" role="alert">
         {{ error
         }}<button class="button" type="button" @click="emit('retry')">
            <span>Повторить</span>
         </button>
      </p>
      <template v-if="chat">
         <header class="task-workspace__detail-header">
            <button
               class="button button--secondary task-workspace__back"
               type="button"
               @click="emit('back')"
            >
               <span>{{
                  chat.kind === 'channel' ? 'К списку' : 'К чатам'
               }}</span>
            </button>
            <div>
               <h2>{{ chat.title }}</h2>
               <p>
                  {{
                     chat.kind === 'direct'
                        ? 'Личный чат'
                        : `${chat.kind === 'channel' ? 'Закрытый канал' : 'Групповой чат'} · участников: ${chat.member_count}`
                  }}
               </p>
            </div>
            <button
               class="button button--secondary"
               type="button"
               :disabled="busy"
               @click="
                  emit('command', `/${chat.id}/archive`, 'put', {
                     archived: !chat.is_archived,
                  })
               "
            >
               <span>{{
                  chat.is_archived ? 'Вернуть в список' : 'Скрыть у меня'
               }}</span></button
            ><button
               class="button button--secondary"
               type="button"
               :aria-expanded="managing"
               @click="managing = !managing"
            >
               <span>Участники</span>
            </button>
         </header>
         <dialog
            ref="management"
            class="workspace-navigation-settings chat-panel__management"
            :aria-label="
               chat.kind === 'channel' ? 'Участники канала' : 'Участники чата'
            "
            @cancel.prevent="!busy && (managing = false)"
         >
            <header class="workspace-navigation-settings__header">
               <h2>
                  {{
                     chat.kind === 'channel'
                        ? 'Участники канала'
                        : 'Участники чата'
                  }}
               </h2>
               <button
                  class="button"
                  type="button"
                  aria-label="Закрыть"
                  :disabled="busy"
                  @click="managing = false"
               >
                  <span>×</span>
               </button>
            </header>
            <form
               v-if="chat.can_manage"
               class="task-workspace__search"
               @submit.prevent="
                  emit('command', `/${chat.id}`, 'patch', {
                     name: name.trim(),
                     version: chat.version,
                  })
               "
            >
               <input
                  v-model="name"
                  :aria-label="
                     chat.kind === 'channel'
                        ? 'Название канала'
                        : 'Название группы'
                  "
                  maxlength="200"
                  required
                  :disabled="busy"
               /><button
                  class="button button--primary"
                  type="submit"
                  :disabled="busy || !name.trim()"
               >
                  <span>Сохранить</span>
               </button>
            </form>
            <button
               v-if="chat.can_claim_ownership"
               class="button button--primary"
               type="button"
               :disabled="busy"
               @click="emit('command', `/${chat.id}/claim-owner`, 'post')"
            >
               <span>{{
                  chat.kind === 'channel'
                     ? 'Стать владельцем канала'
                     : 'Стать владельцем группы'
               }}</span>
            </button>
            <p v-if="chat.can_manage">
               Добавленный участник увидит всю прежнюю историю беседы.
            </p>
            <TaskMentionPicker
               :append-to="management ?? undefined"
               :show-selected="false"
               v-if="chat.can_manage"
               :max-selected="50"
               label="Добавить участника"
               :task-id="chat.id"
               :selected="
                  members.map((row) => ({
                     user_id: row.user_id,
                     name: row.full_name,
                  }))
               "
               :disabled="busy || !managing"
               @add="
                  emit('command', `/${chat.id}/members`, 'post', {
                     user_id: $event.user_id,
                  })
               "
            />
            <ul class="chat-panel__members">
               <li v-for="member in members" :key="member.user_id">
                  <span
                     >{{ member.full_name
                     }}{{
                        member.role === 'owner'
                           ? ' · владелец'
                           : member.role === 'editor'
                             ? ' · редактор'
                             : chat.kind === 'channel'
                               ? ' · подписчик'
                               : ''
                     }}</span
                  ><template
                     v-if="chat.can_manage && member.user_id !== auth.user?.id"
                     ><button
                        v-if="chat.kind === 'channel'"
                        class="button button--secondary"
                        type="button"
                        :disabled="
                           busy ||
                           (member.role !== 'editor' && !member.can_mention)
                        "
                        @click="
                           emit(
                              'command',
                              `/${chat.id}/members/role`,
                              'put',
                              {
                                 user_id: member.user_id,
                                 role:
                                    member.role === 'editor'
                                       ? 'member'
                                       : 'editor',
                                 version: chat.version,
                              },
                              'channels'
                           )
                        "
                     >
                        <span>{{
                           member.role === 'editor'
                              ? 'Оставить подписчиком'
                              : 'Назначить редактором'
                        }}</span></button
                     ><button
                        class="button button--secondary"
                        type="button"
                        :disabled="busy || !member.can_mention"
                        @click="
                           emit('command', `/${chat.id}/owner`, 'post', {
                              user_id: member.user_id,
                           })
                        "
                     >
                        <span>Передать владение</span></button
                     ><button
                        class="button button--secondary"
                        type="button"
                        :disabled="busy"
                        @click="
                           emit(
                              'command',
                              `/${chat.id}/members/${member.user_id}`,
                              'delete'
                           )
                        "
                     >
                        <span>Исключить</span>
                     </button></template
                  >
               </li>
            </ul>
            <button
               v-if="chat.kind !== 'direct' && canWrite"
               class="button button--secondary"
               type="button"
               :disabled="busy"
               @click="emit('command', `/${chat.id}/leave`, 'post')"
            >
               <span>{{
                  chat.kind === 'channel'
                     ? 'Выйти из канала'
                     : 'Выйти из группы'
               }}</span>
            </button>
            <p v-if="commandError" role="alert">{{ commandError }}</p>
         </dialog>
         <p v-if="commandError" class="task-workspace__notice" role="alert">
            {{ commandError }}
         </p>
         <DiscussionConversation
            :readonly-label="
               chat.kind === 'channel'
                  ? 'Публикации доступны владельцу и редакторам канала.'
                  : undefined
            "
            :task-id="chat.id"
            resource="messenger/chats"
            :archived="false"
            :updated-at="chat.updated_at"
            @activity="emit('activity')"
         />
      </template>
      <div v-else-if="!loading && !error" class="task-workspace__empty">
         <h2>{{ channelMode ? 'Выберите канал' : 'Выберите чат' }}</h2>
         <p>
            {{
               channelMode
                  ? 'Читайте публикации и следите за обновлениями канала.'
                  : 'Общайтесь с коллегами лично или в группе.'
            }}
         </p>
      </div>
   </section>
</template>
