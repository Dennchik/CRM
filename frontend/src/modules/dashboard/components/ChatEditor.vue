<script setup lang="ts">
import {
   computed,
   nextTick,
   onScopeDispose,
   ref,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import CustomSelect from '@/core/CustomSelect.vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';

const props = defineProps<{
   open: boolean;
   busy: boolean;
   error: string;
   channel?: boolean;
}>();
const emit = defineEmits<{
   close: [];
   create: [
      kind: 'direct' | 'group' | 'channel',
      name: string,
      members: string[],
   ];
}>();
const auth = useAuthStore(),
   dialog = useTemplateRef<HTMLDialogElement>('dialog'),
   titleId = useId();
const kind = ref<'direct' | 'group' | 'channel'>('direct'),
   name = ref(''),
   selected = ref<string[]>([]),
   query = ref('');
const roster = shallowRef<{ user_id: string; full_name: string | null }[]>([]),
   loading = ref(false),
   loadError = ref('');
let request: AbortController | undefined;
const identity = computed(() =>
   [auth.user?.id, auth.tenantId, auth.currentMembership?.role_code].join(':')
);
const members = computed(() =>
   roster.value.filter((row) =>
      (row.full_name ?? '')
         .toLocaleLowerCase('ru')
         .includes(query.value.toLocaleLowerCase('ru'))
   )
);
const valid = computed(
   () =>
      !loading.value &&
      !props.busy &&
      (kind.value === 'direct'
         ? selected.value.length === 1
         : !!name.value.trim() &&
           selected.value.length >= (kind.value === 'channel' ? 0 : 1) &&
           selected.value.length <= 49)
);
async function load() {
   request?.abort();
   const controller = new AbortController();
   request = controller;
   const key = identity.value;
   loading.value = true;
   loadError.value = '';
   try {
      const { data } = await api.get<typeof roster.value>(
         '/organizations/members',
         {
            signal: controller.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         }
      );
      if (!controller.signal.aborted && key === identity.value)
         roster.value = data.filter((row) => row.user_id !== auth.user?.id);
   } catch (failure) {
      if (!controller.signal.aborted && key === identity.value)
         loadError.value = extractApiError(failure);
   } finally {
      if (request === controller) loading.value = false;
   }
}
watch(
   () => props.open,
   async (open) => {
      if (open) {
         kind.value = props.channel ? 'channel' : 'direct';
         name.value = '';
         selected.value = [];
         query.value = '';
         await nextTick();
         dialog.value?.showModal();
         void load();
      } else {
         dialog.value?.close();
         request?.abort();
         roster.value = [];
      }
   },
   { immediate: true }
);
watch(kind, () => {
   selected.value = [];
});
watch(
   identity,
   () => {
      request?.abort();
      dialog.value?.close();
      roster.value = [];
      selected.value = [];
      emit('close');
   },
   { flush: 'sync' }
);
onScopeDispose(() => request?.abort());
</script>
<template>
   <dialog
      ref="dialog"
      class="workspace-navigation-settings chat-editor"
      :aria-labelledby="titleId"
      @cancel.prevent="!busy && emit('close')"
   >
      <header class="workspace-navigation-settings__header">
         <h2 :id="titleId">{{ channel ? 'Новый канал' : 'Новый чат' }}</h2>
         <button
            class="button"
            type="button"
            aria-label="Закрыть"
            :disabled="busy"
            @click="emit('close')"
         >
            ×
         </button>
      </header>
      <form
         @submit.prevent="valid && emit('create', kind, name.trim(), selected)"
      >
         <CustomSelect
            v-if="!channel"
            :append-to="dialog ?? undefined"
            v-model="kind"
            :options="[
               { value: 'direct', label: 'Личный чат' },
               { value: 'group', label: 'Групповой чат' },
            ]"
            accessible-label="Тип чата"
            :disabled="busy || !open"
         />
         <label v-if="kind !== 'direct'" class="chat-editor__field"
            >{{ channel ? 'Название канала' : 'Название группы'
            }}<input v-model="name" maxlength="200" required :disabled="busy"
         /></label>
         <p v-if="kind !== 'direct'" class="chat-editor__hint">
            Добавленные участники смогут читать всю прежнюю историю, включая
            прежние сообщения. Управлять составом сможет владелец.
         </p>
         <p v-if="channel" class="chat-editor__hint">
            Публикуют владелец и назначенные редакторы. Остальные участники
            читают канал.
         </p>
         <label class="chat-editor__field"
            >{{ kind === 'direct' ? 'Собеседник' : 'Участники'
            }}<input
               v-model="query"
               type="search"
               placeholder="Найти сотрудника"
               :disabled="busy"
         /></label>
         <ContentPreloader :loading="loading" label="Загрузка сотрудников…" />
         <div class="chat-editor__members">
            <label
               v-for="member in members"
               :key="member.user_id"
               class="chat-editor__member"
            >
               <input
                  v-if="kind === 'direct'"
                  :checked="selected[0] === member.user_id"
                  type="radio"
                  name="chat-peer"
                  :disabled="busy"
                  @change="selected = [member.user_id]"
               />
               <input
                  v-else
                  v-model="selected"
                  :value="member.user_id"
                  type="checkbox"
                  :disabled="
                     busy ||
                     (!selected.includes(member.user_id) &&
                        selected.length >= 49)
                  "
               />{{ member.full_name || 'Сотрудник' }}
            </label>
            <p v-if="!loading && !members.length">
               Нет подходящих сотрудников.
            </p>
         </div>
         <p v-if="loadError || props.error" role="alert">
            {{ loadError || props.error }}
         </p>
         <button v-if="loadError" class="button" type="button" @click="load">
            <span>Повторить загрузку</span>
         </button>
         <div class="workspace-navigation-settings__actions">
            <button
               class="button button--secondary"
               type="button"
               :disabled="busy"
               @click="emit('close')"
            >
               <span>Отмена</span></button
            ><button
               class="button button--primary"
               type="submit"
               :disabled="!valid"
            >
               <span>{{
                  busy ? 'Создание…' : channel ? 'Создать канал' : 'Создать чат'
               }}</span>
            </button>
         </div>
      </form>
   </dialog>
</template>
