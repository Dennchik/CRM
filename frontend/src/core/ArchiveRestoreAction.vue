<script setup lang="ts">
import { computed, ref } from 'vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';

const props = defineProps<{
   endpoint: string;
   entityId?: string;
   entityName: string;
   archivedAt: string | null;
}>();

const emit = defineEmits<{
   'update:archivedAt': [value: string | null];
}>();

const loading = ref(false);
const error = ref('');
const isArchived = computed(() => props.archivedAt !== null);

async function toggleArchive() {
   if (!props.entityId || loading.value) return;
   const archiving = !isArchived.value;
   const message = archiving
      ? `Переместить ${props.entityName} в архив? Связи и история будут сохранены.`
      : `Восстановить ${props.entityName} из архива?`;
   if (!await confirmAction(message, { confirmLabel: archiving ? 'В архив' : 'Восстановить' })) return;

   loading.value = true;
   error.value = '';
   try {
      const action = archiving ? 'archive' : 'restore';
      const { data } = await api.post<{ archived_at: string | null }>(
         `${props.endpoint}/${props.entityId}/${action}`,
      );
      emit('update:archivedAt', data.archived_at);
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <div v-if="entityId" class="archive-restore-action">
      <button
         class="button button--primary"
         type="button"
         :disabled="loading"
         :aria-busy="loading"
         @click="toggleArchive"
      >
         {{ loading ? 'Обработка…' : isArchived ? 'Восстановить' : 'В архив' }}
      </button>
      <p v-if="error" class="archive-restore-action__error" role="alert">{{ error }}</p>
   </div>
</template>

<style scoped>
.archive-restore-action {
   display: flex;
   flex-wrap: wrap;
   align-items: center;
   gap: 0.65rem;
}

.archive-restore-action__error {
   flex-basis: 100%;
   margin: 0;
   color: var(--red-500, #dc2626);
   font-size: 0.875rem;
}
</style>
