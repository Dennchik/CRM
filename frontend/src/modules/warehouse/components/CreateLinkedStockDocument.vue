<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue';
import { useRouter } from 'vue-router';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { RelationshipDefinition } from '@/modules/relationships/types';

const props = defineProps<{
   entityType: 'company' | 'deal';
   entityId: string;
   disabled: boolean;
   archived: boolean;
}>();
const auth = useAuthStore();
const router = useRouter();
const definition = shallowRef<RelationshipDefinition | null>(null);
const loading = shallowRef(false);
const error = shallowRef('');
let request: AbortController | undefined;
async function load() {
   request?.abort();
   definition.value = null;
   error.value = '';
   const tenantId = auth.tenantId;
   if (!tenantId || !props.entityId) return;
   const pending = new AbortController();
   request = pending;
   loading.value = true;
   try {
      const { data } = await api.get<RelationshipDefinition[]>(
         '/relationship-definitions',
         {
            params: {
               product_code: 'crm',
               entity_type: props.entityType,
               entity_id: props.entityId,
            },
            headers: { 'X-Tenant-ID': tenantId },
            signal: pending.signal,
         }
      );
      if (!pending.signal.aborted)
         definition.value =
            data.find(
               (item) =>
                  item.relation_code ===
                  `warehouse.document_${props.entityType}`
            ) ?? null;
   } catch (failure) {
      if (!pending.signal.aborted) error.value = extractApiError(failure);
   } finally {
      if (request === pending) loading.value = false;
   }
}
watch(
   () => [props.entityId, props.entityType, auth.tenantId],
   () => {
      void load();
   },
   { immediate: true }
);
onBeforeUnmount(() => request?.abort());
const allowed = computed(
   () =>
      !props.disabled &&
      !props.archived &&
      definition.value?.enabled &&
      definition.value.can_manage
);
function create() {
   if (!allowed.value || !auth.tenantId) return;
   void router.push({
      name: 'warehouse-document-create',
      query: {
         kind: props.entityType === 'deal' ? 'issue' : 'receipt',
         source_type: props.entityType,
         source_id: props.entityId,
         source_tenant: auth.tenantId,
      },
   });
}
</script>

<template>
   <section v-if="definition || error" class="stock-source">
      <button
         class="button button--primary"
         type="button"
         :disabled="!allowed || loading"
         @click="create"
      >
         <span>Создать складской документ</span>
      </button>
      <p v-if="archived" class="stock-source__hint">
         Создание из архивной карточки недоступно.
      </p>
      <p v-else-if="disabled" class="stock-source__hint">
         Сначала сохраните изменения карточки.
      </p>
      <p
         v-else-if="definition && !definition.enabled"
         class="stock-source__hint"
      >
         Связь со складскими документами отключена. Администратор может включить
         её в блоке «Связи с другими продуктами».
      </p>
      <p
         v-else-if="definition && !definition.can_manage"
         class="stock-source__hint"
      >
         Недостаточно прав для создания документа со связью.
      </p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button
         v-if="error || (definition && !definition.enabled)"
         class="button"
         type="button"
         :disabled="loading"
         @click="load"
      >
         <span>Обновить доступность</span>
      </button>
   </section>
</template>

<style lang="scss">
.stock-source {
   display: grid;
   gap: 12px;
   justify-items: start;

   padding: 20px;
   border-radius: 12px;

   color: var(--crystal-text, #0b1738);

   background: var(--crystal-surface, #fff);

   // .stock-source__hint
   &__hint {
      margin: 0;
      font-size: 13px;
   }
}
</style>
