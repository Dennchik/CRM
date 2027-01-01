<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import CustomSelect from '@/core/CustomSelect.vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { TaskMention } from '@/modules/tasks/timeline';

const props = defineProps<{
   taskId: string;
   resource?: string;
   maxSelected?: number;
   label?: string;
   showSelected?: boolean;
   appendTo?: HTMLElement;
   selected: TaskMention[];
   disabled: boolean;
}>();
const emit = defineEmits<{
   add: [member: TaskMention];
   remove: [id: string];
}>();
const auth = useAuthStore();
const members = shallowRef<TaskMention[]>([]);
const choice = ref<string | null>(null);
const loading = ref(false);
const error = ref('');
let request: AbortController | undefined;
const scope = computed(() =>
   [
      auth.user?.id,
      auth.tenantId,
      auth.currentMembership?.role_code,
      props.taskId,
      props.resource,
   ].join(':')
);
const options = computed(() =>
   members.value
      .filter(
         (member) =>
            !props.selected.some((row) => row.user_id === member.user_id)
      )
      .map((member) => ({ value: member.user_id, label: member.name }))
);
async function load() {
   if (request || members.value.length || props.disabled) return;
   const controller = new AbortController();
   request = controller;
   const key = scope.value;
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<
         { user_id: string; full_name: string | null; can_mention?: boolean }[]
      >(
         props.resource === 'messenger/chats'
            ? `/messenger/chats/${props.taskId}/members`
            : '/organizations/members',
         {
            signal: controller.signal,
            headers: { 'X-Tenant-ID': auth.tenantId },
         }
      );
      if (controller.signal.aborted || key !== scope.value) return;
      members.value = data
         .filter(
            (row) => row.user_id !== auth.user?.id && row.can_mention !== false
         )
         .map((row) => ({
            user_id: row.user_id,
            name: row.full_name || 'Сотрудник',
         }));
   } catch (failure) {
      if (!controller.signal.aborted && key === scope.value)
         error.value = extractApiError(failure);
   } finally {
      if (request === controller) {
         request = undefined;
         loading.value = false;
      }
   }
}
function choose(id: string | null) {
   const member = members.value.find((row) => row.user_id === id);
   if (member) emit('add', member);
   choice.value = null;
}
watch(
   scope,
   () => {
      request?.abort();
      request = undefined;
      members.value = [];
      choice.value = null;
      error.value = '';
      loading.value = false;
   },
   { flush: 'sync' }
);
onScopeDispose(() => request?.abort());
</script>
<template>
   <div class="task-conversation__mentions">
      <CustomSelect
         :append-to="appendTo"
         :model-value="choice"
         :options="options"
         :accessible-label="label ?? 'Упомянуть сотрудника'"
         :placeholder="label ?? '@ Упомянуть сотрудника'"
         filter
         :loading="loading"
         :disabled="disabled || selected.length >= (maxSelected ?? 20)"
         :empty-message="
            label
               ? 'Нет доступных сотрудников'
               : 'Нет сотрудников для упоминания'
         "
         @show="load"
         @update:model-value="choose"
      />
      <template v-if="showSelected !== false"
         ><button
            v-for="member in selected"
            :key="member.user_id"
            class="button task-conversation__mention"
            type="button"
            :disabled="disabled"
            :aria-label="`Убрать упоминание: ${member.name}`"
            @click="emit('remove', member.user_id)"
         >
            <span>@{{ member.name }} ×</span>
         </button></template
      >
      <p v-if="error" role="alert">{{ error }}</p>
   </div>
</template>
