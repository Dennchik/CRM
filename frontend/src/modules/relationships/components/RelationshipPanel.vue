<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import EntitySelect from '@/core/EntitySelect.vue';
import { confirmAction } from '@/core/confirmation';
import { extractApiError } from '@/core/api';

import {
   createRelationship,
   deleteRelationship,
   getRelationshipDefinitions,
   getRelationshipLifecycleHistory,
   getRelationships,
   restoreRelationship,
   setRelationshipPolicy,
} from '../api';
import type {
   EntityPreview,
   EntityReference,
   ProductRelationship,
   RelationshipDefinition,
   RelationshipLifecycleHistory,
} from '../types';

const props = defineProps<{
   productCode: 'crm' | 'tasks';
   entityType: 'deal' | 'task';
   entityId?: string;
   isArchived?: boolean;
}>();

const router = useRouter();
const isArchived = computed(() => props.isArchived === true);
const items = ref<ProductRelationship[]>([]);
const historyItems = ref<RelationshipLifecycleHistory[]>([]);
const definitions = ref<RelationshipDefinition[]>([]);
const counterpartId = ref<string | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref('');

const reference = computed<EntityReference>(() => ({
   product_code: props.productCode,
   entity_type: props.entityType,
   entity_id: props.entityId ?? '',
}));

const genericDefinition = computed(() =>
   definitions.value.find((item) => item.relation_code === 'tasks.task_related_to_deal') ?? null,
);
const genericEnabled = computed(() => genericDefinition.value?.enabled === true);
const typedItems = computed(() => items.value.filter((item) => item.storage === 'typed'));
const genericItems = computed(() => items.value.filter((item) => item.storage === 'generic'));
const counterpartEndpoint = computed(() => props.productCode === 'tasks' ? '/deals' : '/tasks');
const counterpartLabel = computed(() => props.productCode === 'tasks' ? 'Дополнительная сделка' : 'Дополнительная задача');
const counterpartPlaceholder = computed(() => props.productCode === 'tasks' ? 'Выберите сделку' : 'Выберите задачу');

function sameEntity(endpoint: EntityPreview): boolean {
   return endpoint.product_code === props.productCode
      && endpoint.entity_type === props.entityType
      && endpoint.entity_id === props.entityId;
}

function counterpart(item: ProductRelationship): EntityPreview {
   return sameEntity(item.source) ? item.target : item.source;
}

function relationLabel(item: ProductRelationship): string {
   if (item.relation_code === 'tasks.task_deal_context') {
      return props.productCode === 'tasks' ? 'Основная сделка' : 'Задача по сделке';
   }
   return props.productCode === 'tasks' ? 'Дополнительная сделка' : 'Дополнительная задача';
}

function routeTarget(endpoint: EntityPreview) {
   const names: Record<string, string> = {
      'crm.deal.detail': 'deal-edit',
      'tasks.task.detail': 'task-edit',
   };
   const name = names[endpoint.route_key];
   return name ? { name, params: { id: endpoint.entity_id } } : null;
}

async function openEndpoint(endpoint: EntityPreview) {
   const target = routeTarget(endpoint);
   if (target) await router.push(target);
}

function formatDate(value: string): string {
   return new Date(value).toLocaleDateString('ru-RU');
}

async function load() {
   if (!props.entityId) return;
   loading.value = true;
   error.value = '';
   try {
      const [relationshipResponse, definitionResponse, historyResponse] = await Promise.all([
         getRelationships(reference.value),
         getRelationshipDefinitions(reference.value),
         getRelationshipLifecycleHistory(reference.value),
      ]);
      items.value = relationshipResponse.items;
      definitions.value = definitionResponse;
      historyItems.value = historyResponse.items;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

watch(
   () => [props.productCode, props.entityType, props.entityId],
   () => {
      counterpartId.value = null;
      void load();
   },
   { immediate: true },
);

async function enableGenericRelations() {
   saving.value = true;
   error.value = '';
   try {
      await setRelationshipPolicy('tasks.task_related_to_deal', true);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function addRelationship() {
   if (!props.entityId || !counterpartId.value) return;
   saving.value = true;
   error.value = '';
   const selectedId = counterpartId.value;
   const selectedReference: EntityReference = props.productCode === 'tasks'
      ? { product_code: 'crm', entity_type: 'deal', entity_id: selectedId }
      : { product_code: 'tasks', entity_type: 'task', entity_id: selectedId };
   const source = props.productCode === 'tasks' ? reference.value : selectedReference;
   const target = props.productCode === 'tasks' ? selectedReference : reference.value;
   try {
      await createRelationship('tasks.task_related_to_deal', source, target);
      if (counterpartId.value === selectedId) counterpartId.value = null;
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

function historyCounterpart(item: RelationshipLifecycleHistory): EntityPreview {
   return sameEntity(item.source) ? item.target : item.source;
}

function lifecycleLabel(item: RelationshipLifecycleHistory): string {
   if (item.policy === 'preserve_tombstone') return 'Сохранено как запись об удалённом объекте';
   if (item.policy === 'detach') return 'Связь отсоединена';
   return 'Удаление было ограничено политикой';
}

async function restoreHistoryRelationship(item: RelationshipLifecycleHistory) {
   if (!item.relationship_id || !item.can_restore) return;
   if (!await confirmAction('Восстановить связь после восстановления обоих объектов?', {
      confirmLabel: 'Восстановить',
      tone: 'warning',
   })) return;
   saving.value = true;
   error.value = '';
   try {
      await restoreRelationship(item.relationship_id);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function removeRelationship(item: ProductRelationship) {
   if (!item.id) return;
   const other = counterpart(item);
   if (!await confirmAction(`Удалить связь с «${other.display_name}»?`, {
      confirmLabel: 'Удалить',
      tone: 'danger',
   })) return;
   saving.value = true;
   error.value = '';
   try {
      await deleteRelationship(item.id);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}
</script>

<template>
   <section v-if="entityId" class="relationship-panel" aria-labelledby="relationship-panel-title">
      <div class="relationship-panel__header">
         <div>
            <h2 id="relationship-panel-title" class="relationship-panel__title">Связи с другими продуктами</h2>
            <p class="relationship-panel__description">
               Основные и дополнительные отношения между объектами Crystal.
            </p>
         </div>
         <span v-if="loading" class="relationship-panel__loading" role="status">Загрузка…</span>
      </div>

      <p v-if="isArchived" class="relationship-panel__archive-notice" role="status">
         Объект находится в архиве. Существующие связи сохранены; новые связи недоступны до восстановления.
      </p>
      <p v-if="error" class="relationship-panel__error" role="alert">{{ error }}</p>

      <div v-if="typedItems.length" class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">Основные связи</h3>
         <ul class="relationship-panel__list">
            <li v-for="item in typedItems" :key="item.relation_code + (counterpart(item).entity_id)" class="relationship-panel__item">
               <span class="relationship-panel__kind">{{ relationLabel(item) }}</span>
               <button class="relationship-panel__link" type="button" @click="openEndpoint(counterpart(item))">
                  {{ counterpart(item).display_name }}
               </button>
               <span v-if="counterpart(item).lifecycle_state === 'archived'" class="relationship-panel__state">В архиве</span>
               <span class="relationship-panel__date">{{ formatDate(item.created_at) }}</span>
            </li>
         </ul>
      </div>

      <div class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">Дополнительные связи</h3>
         <ul v-if="genericItems.length" class="relationship-panel__list">
            <li v-for="item in genericItems" :key="item.id ?? item.relation_code" class="relationship-panel__item">
               <span class="relationship-panel__kind">{{ relationLabel(item) }}</span>
               <button class="relationship-panel__link" type="button" @click="openEndpoint(counterpart(item))">
                  {{ counterpart(item).display_name }}
               </button>
               <span v-if="counterpart(item).lifecycle_state === 'archived'" class="relationship-panel__state">В архиве</span>
               <button
                  v-if="item.id && !isArchived"
                  class="relationship-panel__remove"
                  type="button"
                  :disabled="saving"
                  :aria-label="'Удалить связь с ' + counterpart(item).display_name"
                  @click="removeRelationship(item)"
               >
                  Удалить
               </button>
            </li>
         </ul>
         <p v-else class="relationship-panel__empty">Дополнительных связей пока нет.</p>

         <div v-if="genericEnabled && !isArchived" class="relationship-panel__add">
            <EntitySelect
               v-model="counterpartId"
               :endpoint="counterpartEndpoint"
               label-field="title"
               sort-by="created_at"
               :accessible-label="counterpartLabel"
               :placeholder="counterpartPlaceholder"
               show-clear
            />
            <button
               class="button button--primary"
               type="button"
               :disabled="!counterpartId || saving"
               @click="addRelationship"
            >
               Связать
            </button>
         </div>
         <div v-else-if="!genericEnabled && !isArchived" class="relationship-panel__enable">
            <p>Дополнительные связи между задачами и сделками отключены для организации.</p>
            <button
               class="button button--primary"
               type="button"
               :disabled="saving"
               @click="enableGenericRelations"
            >
               Разрешить дополнительные связи
            </button>
            <span class="relationship-panel__hint">Действие доступно владельцу или администратору организации.</span>
         </div>
      </div>

      <div class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">История связей</h3>
         <ul v-if="historyItems.length" class="relationship-panel__list">
            <li v-for="item in historyItems" :key="item.id" class="relationship-panel__item">
               <span class="relationship-panel__kind">
                  {{ item.storage === 'typed' ? 'Основная связь' : 'Дополнительная связь' }}
               </span>
               <button
                  v-if="historyCounterpart(item).lifecycle_state !== 'deleted'"
                  class="relationship-panel__link"
                  type="button"
                  @click="openEndpoint(historyCounterpart(item))"
               >
                  {{ historyCounterpart(item).display_name }}
               </button>
               <span v-else class="relationship-panel__state">
                  {{ historyCounterpart(item).display_name }} · удалён
               </span>
               <span class="relationship-panel__state">{{ lifecycleLabel(item) }}</span>
               <button
                  v-if="item.can_restore && item.relationship_id && !isArchived"
                  class="relationship-panel__remove"
                  type="button"
                  :disabled="saving"
                  @click="restoreHistoryRelationship(item)"
               >
                  Восстановить связь
               </button>
               <span class="relationship-panel__date">{{ formatDate(item.occurred_at) }}</span>
            </li>
         </ul>
         <p v-else class="relationship-panel__empty">Событий жизненного цикла пока нет.</p>
         <p v-if="historyItems.some((item) => item.source.lifecycle_state === 'deleted' || item.target.lifecycle_state === 'deleted')" class="relationship-panel__hint">
            Восстановление удалённого объекта выполняется только средствами продукта-владельца. После восстановления объекта связь можно вернуть, если её тип и права доступа по-прежнему разрешены.
         </p>
      </div>
   </section>
</template>

<style scoped>
.relationship-panel {
   display: grid;
   gap: 1rem;
   padding: 1.25rem;
   border: 1px solid var(--surface-border, #d9dee7);
   border-radius: 0.75rem;
   background: var(--surface-card, #fff);
}
.relationship-panel__header {
   display: flex;
   align-items: flex-start;
   justify-content: space-between;
   gap: 1rem;
}
.relationship-panel__title {
   margin: 0;
   font-size: 1.05rem;
   font-weight: 650;
}
.relationship-panel__description,
.relationship-panel__empty,
.relationship-panel__enable p,
.relationship-panel__hint {
   margin: 0.35rem 0 0;
   color: var(--text-color-secondary, #64748b);
   font-size: 0.875rem;
}
.relationship-panel__group {
   display: grid;
   gap: 0.65rem;
}
.relationship-panel__group-title {
   margin: 0;
   font-size: 0.9rem;
   font-weight: 600;
}
.relationship-panel__list {
   display: grid;
   gap: 0.5rem;
   margin: 0;
   padding: 0;
   list-style: none;
}
.relationship-panel__item {
   display: flex;
   align-items: center;
   flex-wrap: wrap;
   gap: 0.65rem;
   padding: 0.65rem 0;
   border-top: 1px solid var(--surface-border, #e2e8f0);
}
.relationship-panel__kind {
   color: var(--text-color-secondary, #64748b);
   font-size: 0.8rem;
}
.relationship-panel__link {
   padding: 0;
   border: 0;
   background: none;
   color: var(--primary-color, #2563eb);
   font: inherit;
   font-weight: 600;
   cursor: pointer;
}
.relationship-panel__date,
.relationship-panel__loading {
   margin-left: auto;
   color: var(--text-color-secondary, #64748b);
   font-size: 0.8rem;
}
.relationship-panel__remove {
   border: 0;
   background: none;
   color: var(--text-color-secondary, #64748b);
   font: inherit;
   font-size: 0.8rem;
   cursor: pointer;
}
.relationship-panel__remove:hover {
   color: var(--red-500, #dc2626);
}
.relationship-panel__add {
   display: grid;
   grid-template-columns: minmax(0, 1fr) auto;
   gap: 0.65rem;
   align-items: center;
}
.relationship-panel__enable {
   display: flex;
   flex-wrap: wrap;
   align-items: center;
   gap: 0.65rem;
}
.relationship-panel__enable p {
   flex-basis: 100%;
}
.relationship-panel__hint {
   flex-basis: 100%;
}
.relationship-panel__error {
   margin: 0;
   color: var(--red-500, #dc2626);
}
.relationship-panel__state {
   padding: 0.15rem 0.45rem;
   border-radius: 999px;
   background: var(--surface-ground, #f1f5f9);
   color: var(--text-color-secondary, #64748b);
   font-size: 0.75rem;
}
.relationship-panel__archive-notice {
   margin: 0;
   padding: 0.65rem 0.8rem;
   border-radius: 0.5rem;
   background: var(--surface-ground, #f1f5f9);
   color: var(--text-color-secondary, #64748b);
   font-size: 0.875rem;
}
@media (max-width: 640px) {
   .relationship-panel__add {
      grid-template-columns: 1fr;
   }
}
</style>
