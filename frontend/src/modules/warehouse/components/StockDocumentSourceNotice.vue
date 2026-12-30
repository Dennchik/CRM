<script setup lang="ts">
import { onBeforeUnmount, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { StockDocumentSource } from '../stockDocumentSource';
import type { RelationshipDefinition } from '@/modules/relationships/types';
const props = defineProps<{ source: StockDocumentSource }>();
const emit = defineEmits<{ ready: [value: boolean] }>();
const auth = useAuthStore();
const name = shallowRef('');
const error = shallowRef('');
const loading = shallowRef(false);
let request: AbortController | undefined;
async function load() {
   request?.abort();
   emit('ready', false);
   name.value = '';
   error.value = '';
   const tenantId = auth.tenantId;
   if (!tenantId) return;
   const source = { ...props.source },
      pending = new AbortController();
   request = pending;
   loading.value = true;
   const config = {
      signal: pending.signal,
      headers: { 'X-Tenant-ID': tenantId },
   };
   try {
      const [card, definitions] = await Promise.all([
         api.get<{ name?: string; title?: string; archived_at: string | null }>(
            `/${source.entity_type === 'company' ? 'companies' : 'deals'}/${source.entity_id}`,
            config
         ),
         api.get<RelationshipDefinition[]>('/relationship-definitions', {
            ...config,
            params: { product_code: 'crm', ...source },
         }),
      ]);
      if (pending.signal.aborted) return;
      name.value = card.data.name || card.data.title || source.entity_id;
      const definition = definitions.data.find(
         (item) =>
            item.relation_code === `warehouse.document_${source.entity_type}`
      );
      if (
         card.data.archived_at ||
         !definition?.enabled ||
         !definition.can_manage
      ) {
         error.value =
            'Источник архивирован, связь отключена или недостаточно прав. Документ без связи сохранён не будет.';
         return;
      }
      emit('ready', true);
   } catch (failure) {
      if (!pending.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (request === pending) loading.value = false;
   }
}
watch(
   () => [props.source.entity_id, props.source.entity_type, auth.tenantId],
   () => {
      void load();
   },
   { immediate: true, flush: 'sync' }
);
onBeforeUnmount(() => request?.abort());
</script>

<template>
   <div class="warehouse-editor__section">
      <p class="warehouse-editor__hint">
         Источник: {{ source.entity_type === 'deal' ? 'сделка' : 'компания' }}
         <RouterLink
            :to="{
               name:
                  source.entity_type === 'deal' ? 'deal-edit' : 'company-edit',
               params: { id: source.entity_id },
            }"
            >{{ name || source.entity_id }}</RouterLink>. Связь сохранится
         вместе с черновиком.
      </p>
      <p v-if="loading" role="status">Проверка источника…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button
         v-if="error"
         class="button"
         type="button"
         :disabled="loading"
         @click="load"
      >
         <span>Проверить источник снова</span>
      </button>
   </div>
</template>
