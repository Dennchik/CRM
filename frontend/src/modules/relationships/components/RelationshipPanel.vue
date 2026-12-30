<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import EntitySelect from '@/core/EntitySelect.vue';
import CustomSelect from '@/core/CustomSelect.vue';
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
   productCode: string;
   entityType: string;
   entityId?: string;
   isArchived?: boolean;
}>();

const router = useRouter();
const isArchived = computed(() => props.isArchived === true);
const items = ref<ProductRelationship[]>([]);
const historyItems = ref<RelationshipLifecycleHistory[]>([]);
const definitions = ref<RelationshipDefinition[]>([]);
const selectedRelationCode = ref('');
const counterpartId = ref<string | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref('');

const reference = computed<EntityReference>(() => ({
   product_code: props.productCode,
   entity_type: props.entityType,
   entity_id: props.entityId ?? '',
}));

const typedItems = computed(() =>
   items.value.filter((item) => item.storage === 'typed')
);
const genericItems = computed(() =>
   items.value.filter((item) => item.storage === 'generic')
);
const catalogDefinitions = computed(() => definitions.value);
const definitionOptions = computed(() =>
   catalogDefinitions.value.map((definition) => ({
      value: definition.relation_code,
      label:
         definition.source_product === props.productCode &&
         definition.source_type === props.entityType
            ? definition.source_label
            : definition.target_label,
   }))
);

const selectedDefinition = computed(
   () =>
      catalogDefinitions.value.find(
         (item) => item.relation_code === selectedRelationCode.value
      ) ?? null
);

const entityAdapters: Record<
   string,
   { endpoint: string; labelField: string; sortBy: string; name: string }
> = {
   'crm.company': {
      endpoint: '/companies',
      labelField: 'name',
      sortBy: 'name',
      name: 'компанию',
   },
   'crm.contact': {
      endpoint: '/contacts',
      labelField: 'full_name',
      sortBy: 'full_name',
      name: 'контакт',
   },
   'crm.lead': {
      endpoint: '/leads',
      labelField: 'title',
      sortBy: 'created_at',
      name: 'лид',
   },
   'crm.deal': {
      endpoint: '/deals',
      labelField: 'title',
      sortBy: 'created_at',
      name: 'сделку',
   },
   'tasks.task': {
      endpoint: '/tasks',
      labelField: 'title',
      sortBy: 'created_at',
      name: 'задачу',
   },
   'warehouse.warehouse': {
      endpoint: '/warehouse/warehouses',
      labelField: 'name',
      sortBy: 'name',
      name: 'склад',
   },
   'warehouse.document': {
      endpoint: '/warehouse/documents',
      labelField: 'number',
      sortBy: 'date',
      name: 'складской документ',
   },
   'warehouse.product': {
      endpoint: '/warehouse/products',
      labelField: 'name',
      sortBy: 'name',
      name: 'товар',
   },
};

const routeNames: Record<string, string> = {
   'crm.company.detail': 'company-edit',
   'crm.contact.detail': 'contact-edit',
   'crm.lead.detail': 'lead-edit',
   'crm.deal.detail': 'deal-edit',
   'tasks.task.detail': 'task-edit',
   'warehouse.warehouse.detail': 'warehouse-edit',
   'warehouse.document.detail': 'warehouse-document-edit',
   'warehouse.product.detail': 'warehouse-product-edit',
};

function sameEntity(endpoint: EntityPreview): boolean {
   return (
      endpoint.product_code === props.productCode &&
      endpoint.entity_type === props.entityType &&
      endpoint.entity_id === props.entityId
   );
}

function counterpart(item: ProductRelationship): EntityPreview {
   return sameEntity(item.source) ? item.target : item.source;
}

function definitionFor(code: string): RelationshipDefinition | undefined {
   return definitions.value.find((item) => item.relation_code === code);
}

function relationLabel(item: ProductRelationship): string {
   const definition = definitionFor(item.relation_code);
   if (!definition) return item.relation_code;
   return sameEntity(item.source)
      ? definition.source_label
      : definition.target_label;
}

function historyCounterpart(item: RelationshipLifecycleHistory): EntityPreview {
   return sameEntity(item.source) ? item.target : item.source;
}

function historyLabel(item: RelationshipLifecycleHistory): string {
   const definition = definitionFor(item.relation_code);
   if (!definition) return item.relation_code;
   return sameEntity(item.source)
      ? definition.source_label
      : definition.target_label;
}

const selectedCounterpart = computed(() => {
   const definition = selectedDefinition.value;
   if (!definition) return null;
   const isSource =
      definition.source_product === props.productCode &&
      definition.source_type === props.entityType;
   const productCode = isSource
      ? definition.target_product
      : definition.source_product;
   const entityType = isSource
      ? definition.target_type
      : definition.source_type;
   return {
      productCode,
      entityType,
      config: entityAdapters[`${productCode}.${entityType}`] ?? null,
      label: isSource ? definition.source_label : definition.target_label,
   };
});

watch(
   catalogDefinitions,
   (available) => {
      if (
         !available.some(
            (item) => item.relation_code === selectedRelationCode.value
         )
      ) {
         selectedRelationCode.value = available[0]?.relation_code ?? '';
      }
   },
   { immediate: true }
);

function routeTarget(endpoint: EntityPreview) {
   const name = routeNames[endpoint.route_key];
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
      const [relationshipResponse, definitionResponse, historyResponse] =
         await Promise.all([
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
   { immediate: true }
);

async function updatePolicy(enabled: boolean) {
   const definition = selectedDefinition.value;
   if (!definition?.can_manage_policy || definition.storage !== 'generic')
      return;
   if (
      !enabled &&
      !(await confirmAction(
         'Отключить этот тип отношений? Создание новых связей будет запрещено.',
         { confirmLabel: 'Отключить' }
      ))
   )
      return;
   saving.value = true;
   error.value = '';
   try {
      await setRelationshipPolicy(definition.relation_code, enabled);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function addRelationship() {
   const definition = selectedDefinition.value;
   const counterpart = selectedCounterpart.value;
   if (
      !props.entityId ||
      !counterpartId.value ||
      !definition?.enabled ||
      !definition.can_manage ||
      !counterpart
   )
      return;
   if (!counterpart.config) {
      error.value =
         'Для этого типа объекта пока не настроен безопасный выбор записи.';
      return;
   }
   const selectedId = counterpartId.value;
   const otherReference: EntityReference = {
      product_code: counterpart.productCode,
      entity_type: counterpart.entityType,
      entity_id: selectedId,
   };
   const currentReference = reference.value;
   const isSource =
      definition.source_product === props.productCode &&
      definition.source_type === props.entityType;
   const source = isSource ? currentReference : otherReference;
   const target = isSource ? otherReference : currentReference;
   saving.value = true;
   error.value = '';
   try {
      await createRelationship(definition.relation_code, source, target);
      if (counterpartId.value === selectedId) counterpartId.value = null;
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function restoreHistoryRelationship(item: RelationshipLifecycleHistory) {
   const definition = definitionFor(item.relation_code);
   if (!item.relationship_id || !item.can_restore || !definition?.can_manage)
      return;
   if (
      !(await confirmAction(
         'Восстановить связь после восстановления обоих объектов?',
         {
            confirmLabel: 'Восстановить',
            tone: 'default',
         }
      ))
   )
      return;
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
   const definition = definitionFor(item.relation_code);
   if (!item.id || !definition?.can_manage || !definition.enabled) return;
   const other = counterpart(item);
   if (
      !(await confirmAction(`Удалить связь с «${other.display_name}»?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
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
   <section
      v-if="entityId"
      class="relationship-panel"
      aria-labelledby="relationship-panel-title"
   >
      <div class="relationship-panel__header">
         <div>
            <h2 id="relationship-panel-title" class="relationship-panel__title">
               Связи с другими продуктами
            </h2>
            <p class="relationship-panel__description">
               Доступные отношения определяются продуктовыми контрактами и
               настройками организации.
            </p>
         </div>
         <span v-if="loading" class="relationship-panel__loading" role="status"
            >Загрузка…</span
         >
      </div>

      <p v-if="isArchived" class="relationship-panel__notice" role="status">
         Объект находится в архиве. Существующие связи сохранены; новые связи
         недоступны до восстановления.
      </p>
      <p v-if="error" class="relationship-panel__error" role="alert">
         {{ error }}
      </p>

      <div v-if="typedItems.length" class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">Основные связи</h3>
         <ul class="relationship-panel__list">
            <li
               v-for="item in typedItems"
               :key="item.relation_code + counterpart(item).entity_id"
               class="relationship-panel__item"
            >
               <span class="relationship-panel__kind">{{
                  relationLabel(item)
               }}</span>
               <button
                  v-if="routeTarget(counterpart(item))"
                  class="relationship-panel__link"
                  type="button"
                  @click="openEndpoint(counterpart(item))"
               >
                  {{ counterpart(item).display_name }}
               </button>
               <span v-else class="relationship-panel__name">{{
                  counterpart(item).display_name
               }}</span>
               <span
                  v-if="counterpart(item).lifecycle_state !== 'active'"
                  class="relationship-panel__state"
               >
                  {{
                     counterpart(item).lifecycle_state === 'archived'
                        ? 'В архиве'
                        : counterpart(item).lifecycle_state === 'deleted'
                          ? 'Удалён'
                          : 'Недоступен'
                  }}
               </span>
               <span
                  v-if="item.metadata.role"
                  class="relationship-panel__state"
                  >{{ item.metadata.role }}</span
               >
               <span class="relationship-panel__date">{{
                  formatDate(item.created_at)
               }}</span>
            </li>
         </ul>
      </div>

      <div v-if="genericItems.length" class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">Дополнительные связи</h3>
         <ul class="relationship-panel__list">
            <li
               v-for="item in genericItems"
               :key="item.id ?? item.relation_code"
               class="relationship-panel__item"
            >
               <span class="relationship-panel__kind">{{
                  relationLabel(item)
               }}</span>
               <button
                  v-if="routeTarget(counterpart(item))"
                  class="relationship-panel__link"
                  type="button"
                  @click="openEndpoint(counterpart(item))"
               >
                  {{ counterpart(item).display_name }}
               </button>
               <span v-else class="relationship-panel__name">{{
                  counterpart(item).display_name
               }}</span>
               <span
                  v-if="counterpart(item).lifecycle_state !== 'active'"
                  class="relationship-panel__state"
               >
                  {{
                     counterpart(item).lifecycle_state === 'archived'
                        ? 'В архиве'
                        : counterpart(item).lifecycle_state === 'deleted'
                          ? 'Удалён'
                          : 'Недоступен'
                  }}
               </span>
               <button
                  v-if="
                     item.id &&
                     !isArchived &&
                     definitionFor(item.relation_code)?.enabled &&
                     definitionFor(item.relation_code)?.can_manage
                  "
                  class="relationship-panel__remove"
                  type="button"
                  :disabled="saving"
                  :aria-label="
                     'Удалить связь с ' + counterpart(item).display_name
                  "
                  @click="removeRelationship(item)"
               >
                  Удалить
               </button>
            </li>
         </ul>
      </div>

      <div
         v-if="catalogDefinitions.length"
         class="relationship-panel__group relationship-panel__catalog"
      >
         <h3 class="relationship-panel__group-title">
            Каталог доступных отношений
         </h3>
         <label
            v-if="catalogDefinitions.length > 1"
            class="relationship-panel__field"
         >
            <span>Тип отношения</span>
            <CustomSelect
               v-model="selectedRelationCode"
               :disabled="saving"
               :options="definitionOptions"
               accessible-label="Тип отношения"
            />
         </label>
         <template v-if="selectedDefinition">
            <p class="relationship-panel__description">
               {{ selectedCounterpart?.label }} ·
               {{
                  selectedDefinition.storage === 'generic'
                     ? 'дополнительное отношение'
                     : 'основное отношение'
               }}
            </p>
            <p
               v-if="selectedDefinition.storage === 'typed'"
               class="relationship-panel__hint"
            >
               Основная связь управляется профильными полями или
               специализированным механизмом продукта. Изменять её через
               универсальный каталог нельзя.
            </p>
            <div
               v-else-if="!selectedDefinition.enabled"
               class="relationship-panel__policy"
            >
               <p>Этот тип отношений отключён в настройках организации.</p>
               <button
                  v-if="selectedDefinition.can_manage_policy && !isArchived"
                  class="button button--primary"
                  type="button"
                  :disabled="saving"
                  @click="updatePolicy(true)"
               >
                  Разрешить этот тип отношений
               </button>
               <span v-else class="relationship-panel__hint"
                  >Включить тип отношений может только пользователь с
                  соответствующим правом.</span
               >
            </div>
            <div
               v-else-if="
                  !isArchived &&
                  selectedDefinition.can_manage &&
                  selectedCounterpart?.config
               "
               class="relationship-panel__add"
            >
               <EntitySelect
                  v-model="counterpartId"
                  :endpoint="selectedCounterpart.config.endpoint"
                  :label-field="selectedCounterpart.config.labelField"
                  :sort-by="selectedCounterpart.config.sortBy"
                  :accessible-label="selectedCounterpart.label"
                  :placeholder="'Выберите ' + selectedCounterpart.config.name"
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
            <p
               v-else-if="!isArchived && !selectedDefinition.can_manage"
               class="relationship-panel__hint"
            >
               У вас нет полномочий создавать или изменять это отношение.
            </p>
            <p
               v-else-if="!selectedCounterpart?.config"
               class="relationship-panel__hint"
            >
               Для этого типа объекта пока не подключён безопасный выбор записи.
            </p>
            <button
               v-if="
                  selectedDefinition.storage === 'generic' &&
                  selectedDefinition.enabled &&
                  selectedDefinition.can_manage_policy &&
                  !isArchived
               "
               class="button"
               type="button"
               :disabled="saving"
               @click="updatePolicy(false)"
            >
               <span>Отключить этот тип отношений</span>
            </button>
         </template>
      </div>

      <div class="relationship-panel__group">
         <h3 class="relationship-panel__group-title">История связей</h3>
         <ul v-if="historyItems.length" class="relationship-panel__list">
            <li
               v-for="item in historyItems"
               :key="item.id"
               class="relationship-panel__item"
            >
               <span class="relationship-panel__kind">{{
                  historyLabel(item)
               }}</span>
               <button
                  v-if="
                     historyCounterpart(item).lifecycle_state !== 'deleted' &&
                     routeTarget(historyCounterpart(item))
                  "
                  class="relationship-panel__link"
                  type="button"
                  @click="openEndpoint(historyCounterpart(item))"
               >
                  {{ historyCounterpart(item).display_name }}
               </button>
               <span v-else class="relationship-panel__name">
                  {{ historyCounterpart(item).display_name }} ·
                  {{
                     historyCounterpart(item).lifecycle_state === 'deleted'
                        ? 'удалён'
                        : 'недоступен'
                  }}
               </span>
               <span class="relationship-panel__state">
                  {{
                     item.policy === 'preserve_tombstone'
                        ? 'Сохранено как запись об удалённом объекте'
                        : item.policy === 'detach'
                          ? 'Связь отсоединена'
                          : 'Удаление было ограничено политикой'
                  }}
               </span>
               <button
                  v-if="
                     item.can_restore &&
                     item.relationship_id &&
                     !isArchived &&
                     definitionFor(item.relation_code)?.can_manage
                  "
                  class="relationship-panel__remove"
                  type="button"
                  :disabled="saving"
                  @click="restoreHistoryRelationship(item)"
               >
                  Восстановить связь
               </button>
               <span class="relationship-panel__date">{{
                  formatDate(item.occurred_at)
               }}</span>
            </li>
         </ul>
         <p v-else class="relationship-panel__empty">
            Событий жизненного цикла пока нет.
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
.relationship-panel__hint,
.relationship-panel__policy p {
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
.relationship-panel__name {
   font-weight: 600;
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
.relationship-panel__policy {
   display: flex;
   flex-wrap: wrap;
   align-items: center;
   gap: 0.65rem;
}
.relationship-panel__policy p {
   flex-basis: 100%;
}
.relationship-panel__field {
   display: grid;
   gap: 0.35rem;
   max-width: 32rem;
   color: var(--text-color-secondary, #64748b);
   font-size: 0.85rem;
}
.relationship-panel__select {
   min-height: 2.5rem;
   padding: 0.5rem 0.75rem;
   border: 1px solid var(--surface-border, #d9dee7);
   border-radius: 0.5rem;
   background: var(--surface-card, #fff);
   color: var(--text-color, #1f2937);
   font: inherit;
}
.relationship-panel__hint {
   flex-basis: 100%;
}
.relationship-panel__error {
   margin: 0;
   color: var(--red-500, #dc2626);
}
.relationship-panel__state,
.relationship-panel__notice {
   padding: 0.15rem 0.45rem;
   border-radius: 999px;
   background: var(--surface-ground, #f1f5f9);
   color: var(--text-color-secondary, #64748b);
   font-size: 0.75rem;
}
.relationship-panel__notice {
   margin: 0;
   padding: 0.65rem 0.8rem;
   border-radius: 0.5rem;
   font-size: 0.875rem;
}
@media (max-width: 640px) {
   .relationship-panel__add {
      grid-template-columns: 1fr;
   }
}
</style>
