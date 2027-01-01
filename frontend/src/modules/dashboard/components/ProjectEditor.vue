<script setup lang="ts">
import {
   computed,
   nextTick,
   onScopeDispose,
   ref,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { WorkspaceProject } from '../workspace';

const props = defineProps<{
   visible: boolean;
   project?: WorkspaceProject | null;
}>();
const emit = defineEmits<{
   'update:visible': [value: boolean];
   saved: [project: WorkspaceProject];
}>();
const auth = useAuthStore();
const dialog = useTemplateRef<HTMLDialogElement>('dialog');
const titleId = useId();
const name = ref('');
const description = ref('');
const version = ref(0);
const saving = ref(false);
const error = ref('');
const principal = computed(() =>
   [auth.user?.id, auth.tenantId, auth.currentMembership?.role_code].join(':')
);
let request: AbortController | undefined;
watch(
   () => props.visible,
   (value) => {
      if (value) {
         name.value = props.project?.name ?? '';
         description.value = props.project?.description ?? '';
         version.value = props.project?.version ?? 0;
         error.value = '';
      } else request?.abort();
   }
);
watch(
   () => props.visible,
   async (value) => {
      await nextTick();
      if (props.visible !== value || !dialog.value) return;
      if (value && !dialog.value.open) dialog.value.showModal();
      else if (!value && dialog.value.open) dialog.value.close();
   },
   { immediate: true }
);
function close() {
   if (!saving.value) emit('update:visible', false);
}
watch(
   principal,
   () => {
      request?.abort();
      saving.value = false;
      emit('update:visible', false);
   },
   { flush: 'sync' }
);
watch(
   () => props.project?.id,
   () => {
      request?.abort();
      saving.value = false;
      emit('update:visible', false);
   },
   { flush: 'sync' }
);
async function save() {
   if (saving.value || !name.value.trim()) return;
   const key = principal.value;
   const id = props.project?.id;
   const controller = new AbortController();
   request = controller;
   saving.value = true;
   error.value = '';
   const body = {
      name: name.value.trim(),
      description: description.value.trim() || null,
   };
   const options = {
      signal: controller.signal,
      headers: { 'X-Tenant-ID': auth.tenantId },
   };
   try {
      const { data } = id
         ? await api.patch<WorkspaceProject>(
              `/task-projects/${id}`,
              { ...body, version: version.value },
              options
           )
         : await api.post<WorkspaceProject>('/task-projects', body, options);
      if (controller.signal.aborted || principal.value !== key) return;
      emit('saved', data);
      emit('update:visible', false);
   } catch (failure) {
      if (!controller.signal.aborted && principal.value === key)
         error.value = extractApiError(failure);
   } finally {
      if (request === controller) saving.value = false;
   }
}
onScopeDispose(() => request?.abort());
</script>
<template>
   <dialog
      ref="dialog"
      class="workspace-project-editor"
      :aria-labelledby="titleId"
      @cancel.prevent="close"
   >
      <header class="workspace-project-editor__header">
         <h2 :id="titleId">
            {{ project ? 'Редактирование проекта' : 'Новый проект' }}
         </h2>
         <button
            class="button workspace-project-editor__close"
            type="button"
            aria-label="Закрыть"
            :disabled="saving"
            @click="close"
         >
            ×
         </button>
      </header>
      <form class="workspace-project-editor__form" @submit.prevent="save">
         <label
            >Название проекта<input
               v-model="name"
               required
               maxlength="200"
               :disabled="saving"
               autofocus
         /></label>
         <label
            >Описание<textarea
               v-model="description"
               rows="4"
               maxlength="4000"
               :disabled="saving"
            ></textarea>
         </label>
         <p v-if="error" role="alert">{{ error }}</p>
         <div class="workspace-project-editor__actions">
            <button
               type="button"
               class="button button--secondary"
               :disabled="saving"
               @click="emit('update:visible', false)"
            >
               <span>Отмена</span>
            </button>
            <button
               type="submit"
               class="button button--primary"
               :disabled="saving || !name.trim()"
            >
               <span>{{ saving ? 'Сохранение…' : 'Сохранить' }}</span>
            </button>
         </div>
      </form>
   </dialog>
</template>
