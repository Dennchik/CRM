<script setup lang="ts">
import {
   computed,
   shallowRef,
   onBeforeUnmount,
   useTemplateRef,
   nextTick,
   useId,
} from 'vue';
import {
   onBeforeRouteLeave,
   onBeforeRouteUpdate,
   useRoute,
   useRouter,
} from 'vue-router';

import { stockDocumentSource } from '../stockDocumentSource';
import StockDocumentSourceNotice from '../components/StockDocumentSourceNotice.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import { documentSection } from '@/modules/warehouse/warehouseNavigation';
import { confirmAction } from '@/core/confirmation';
import CustomSelect from '@/core/CustomSelect.vue';
import WarehouseTable from '../components/WarehouseTable.vue';
import StockDocumentCardActions from '../components/StockDocumentCardActions.vue';
import StockDocumentHistory from '../components/StockDocumentHistory.vue';
import StockDocumentLines from '@/modules/warehouse/components/StockDocumentLines.vue';
import WarehouseEntitySelect from '@/modules/warehouse/components/WarehouseEntitySelect.vue';
import { useStockDraft } from '@/modules/warehouse/composables/useStockDraft';
import {
   DOCUMENT_KIND_LABELS,
   DOCUMENT_STATUS_LABELS,
   DRAFT_KIND_OPTIONS,
} from '@/modules/warehouse/stockDocuments';
import { formatStockQuantity } from '@/modules/warehouse/stockPresentation';
import { useAuthStore } from '@/stores/auth';
import '@/scss/components/warehouse-stock.scss';
import '@/scss/components/warehouse-register.scss';
import '@/scss/components/warehouse-editor.scss';
import '@/scss/components/stock-document.scss';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const id = computed(() => String(route.params.id ?? ''));
const origin = computed(() =>
   id.value
      ? { source: null, error: '' }
      : stockDocumentSource(route.query, auth.tenantId)
);
const sourceReady = shallowRef(false);
const {
   draft,
   document,
   ready,
   loading,
   saving,
   errors,
   success,
   conflict,
   uncertain,
   dirty,
   readonly,
   load,
   save,
} = useStockDraft(
   () => id.value,
   () => documentSection(route.query.kind) || 'receipt',
   () => origin.value.source
);
const errorBox = useTemplateRef<HTMLElement>('errorBox');
const commandBusy = shallowRef(false);
const busy = computed(() => loading.value || saving.value || commandBusy.value);
const actionBlock = computed(() =>
   dirty.value
      ? 'Сначала сохраните изменения черновика или загрузите сохранённую версию.'
      : conflict.value || uncertain.value
        ? 'Загрузите актуальную версию документа перед выполнением действия.'
        : ''
);
const formId = useId();
const backTo = computed(() => ({
   name: 'warehouse-documents',
   query: { kind: documentSection(route.query.kind) || undefined },
}));
const title = computed(() => {
   if (document.value) return DOCUMENT_KIND_LABELS[document.value.kind];
   if (id.value) return 'Складской документ';
   return {
      receipt: 'Новый приход',
      issue: 'Новый расход',
      transfer: 'Новое перемещение',
      adjustment: 'Новая корректировка',
   }[draft.value.kind];
});
const saveDisabled = computed(
   () =>
      !ready.value ||
      !!origin.value.error ||
      (!!origin.value.source && !sourceReady.value) ||
      busy.value ||
      readonly.value ||
      conflict.value ||
      uncertain.value ||
      (!!id.value && !dirty.value)
);

async function saveDraft() {
   if (origin.value.error || (origin.value.source && !sourceReady.value))
      return;
   const creating = !id.value;
   const tenantId = auth.tenantId;
   const result = await save();
   if (result && creating && auth.tenantId === tenantId) {
      await router.replace({
         name: 'warehouse-document-edit',
         params: { id: result.id },
         query: { kind: result.kind },
      });
      if (auth.tenantId === tenantId)
         success.value = 'Черновик создан. Остатки не изменены.';
   }
   if (errors.value.length) {
      await nextTick();
      errorBox.value?.focus();
   }
}

async function canLeave() {
   if (saving.value || commandBusy.value) return false;
   return (
      !dirty.value ||
      (await confirmAction(
         'Несохранённые изменения будут потеряны. Покинуть документ?',
         { title: 'Несохранённый черновик', confirmLabel: 'Покинуть' }
      ))
   );
}

async function reloadDocument() {
   if (busy.value) return;
   if (
      dirty.value &&
      !(await confirmAction(
         'Загрузить сохранённую версию и заменить правки в форме?',
         { title: 'Перезагрузка документа', confirmLabel: 'Загрузить' }
      ))
   )
      return;
   await load();
}

function beforeUnload(event: BeforeUnloadEvent) {
   if (dirty.value || saving.value || commandBusy.value) {
      event.preventDefault();
      event.returnValue = '';
   }
}
window.addEventListener('beforeunload', beforeUnload);
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload));
onBeforeRouteLeave(canLeave);
onBeforeRouteUpdate(canLeave);
</script>

<template>
   <section class="warehouse-editor" :aria-busy="busy">
      <header class="warehouse-editor__header">
         <RouterLink
            :to="backTo"
            class="warehouse-editor__back"
            aria-label="Вернуться к списку документов"
            ><span aria-hidden="true">‹</span> К документам</RouterLink
         >
         <div class="warehouse-register__header">
            <h1 class="warehouse-register__title">{{ title }}</h1>
            <button
               v-if="!readonly"
               class="button button--primary warehouse-register__create"
               type="submit"
               :form="formId"
               :disabled="saveDisabled"
            >
               <span>{{ saving ? 'Сохранение…' : 'Сохранить черновик' }}</span>
            </button>
            <button
               v-if="id"
               class="button warehouse-editor__reload"
               type="button"
               :disabled="busy"
               @click="reloadDocument"
            >
               <span>Загрузить сохранённую версию</span>
            </button>
         </div>
      </header>
      <div class="warehouse-editor__panel">
         <p
            v-if="origin.error"
            class="warehouse-editor__message warehouse-editor__message--error"
            role="alert"
         >
            {{ origin.error }}
         </p>
         <StockDocumentSourceNotice
            v-if="origin.source"
            :source="origin.source"
            @ready="sourceReady = $event"
         />
         <div class="warehouse-editor__state">
            <span
               class="warehouse-register__status"
               :class="{
                  'warehouse-register__status--posted':
                     document?.status === 'posted',
               }"
               >{{
                  document
                     ? DOCUMENT_STATUS_LABELS[document.status]
                     : id
                       ? 'Документ'
                       : 'Черновик'
               }}</span
            >
            <span v-if="document" class="warehouse-editor__number"
               >№ {{ document.number }} · Версия {{ document.version }}</span
            >
            <span v-if="dirty" class="warehouse-editor__unsaved" role="status"
               >Есть несохранённые изменения</span
            >
         </div>
         <div
            v-if="errors.length"
            ref="errorBox"
            class="warehouse-editor__message warehouse-editor__message--error"
            role="alert"
            tabindex="-1"
         >
            <ul>
               <li v-for="(error, index) in errors" :key="index">
                  {{ error }}
               </li>
            </ul>
         </div>
         <p
            v-if="success"
            class="warehouse-editor__message warehouse-editor__message--success"
            role="status"
         >
            {{ success }}
         </p>
         <div v-if="uncertain" class="warehouse-editor__message">
            <RouterLink :to="backTo" target="_blank" rel="noopener"
               >Проверить список документов в новой вкладке</RouterLink
            >
            <button
               class="button warehouse-register__text-button"
               type="button"
               @click="uncertain = false"
            >
               <span>Список проверен — разрешить повторную отправку</span>
            </button>
         </div>
         <StockDocumentCardActions
            v-if="id"
            :document="document"
            :document-id="id"
            :disabled="loading || saving || !ready || !!actionBlock"
            :blocked-text="actionBlock"
            @busy="commandBusy = $event"
            @refresh="load"
         />
         <p v-if="loading" class="warehouse-editor__loading" role="status">
            Загрузка документа…
         </p>
         <template v-if="ready && readonly && document">
            <div class="warehouse-editor__section">
               <h2 class="warehouse-editor__subtitle">Реквизиты документа</h2>
               <p class="warehouse-editor__hint">
                  Документ доступен только для просмотра. Редактируется только
                  черновик.
               </p>
               <dl class="warehouse-editor__summary">
                  <div>
                     <dt>
                        {{
                           document.kind === 'transfer'
                              ? 'Склад отправления'
                              : 'Склад'
                        }}
                     </dt>
                     <dd>
                        {{ document.warehouse_name || document.warehouse_id }}
                     </dd>
                  </div>
                  <div v-if="document.target_warehouse_id">
                     <dt>Склад назначения</dt>
                     <dd>
                        {{
                           document.target_warehouse_name ||
                           document.target_warehouse_id
                        }}
                     </dd>
                  </div>
                  <div>
                     <dt>Дата документа</dt>
                     <dd>
                        {{
                           new Date(document.document_at).toLocaleString(
                              'ru-RU'
                           )
                        }}
                     </dd>
                  </div>
                  <div>
                     <dt>
                        {{
                           document.kind === 'adjustment'
                              ? 'Причина корректировки'
                              : 'Комментарий'
                        }}
                     </dt>
                     <dd>{{ document.comment || '—' }}</dd>
                  </div>
               </dl>
            </div>
            <div class="warehouse-editor__section">
               <h2 class="warehouse-editor__subtitle">
                  Товары
                  <span class="warehouse-editor__count">{{
                     document.lines.length
                  }}</span>
               </h2>
               <WarehouseTable
                  :rows="document.lines"
                  :columns="[
                     { key: 'name', label: 'Товар', locked: true },
                     {
                        key: 'quantity',
                        label:
                           document.kind === 'adjustment'
                              ? 'Пересчитано'
                              : 'Количество',
                     },
                     { key: 'unit', label: 'Единица измерения' },
                  ]"
                  :row-key="(line) => line.id"
                  table-key="document-lines"
                  label="Товары документа"
               >
                  <template #cell-name="{ row }"
                     >{{ row.snapshot.name || row.product_id
                     }}<small class="warehouse-editor__sku">{{
                        row.snapshot.sku
                     }}</small></template
                  >
                  <template #cell-quantity="{ row }">{{
                     formatStockQuantity(row.quantity)
                  }}</template>
                  <template #cell-unit="{ row }">{{
                     row.snapshot.unit
                  }}</template>
               </WarehouseTable>
            </div>
         </template>
         <form
            v-else-if="ready"
            :id="formId"
            :key="auth.tenantId ?? ''"
            class="warehouse-editor__form"
            @submit.prevent="saveDraft"
         >
            <div class="warehouse-editor__section">
               <h2 class="warehouse-editor__subtitle">Реквизиты документа</h2>
               <p class="warehouse-editor__hint">
                  Сохранение создаёт или обновляет только черновик. Остатки и
                  резервы не изменяются.
               </p>
               <div class="warehouse-editor__fields">
                  <div class="warehouse-editor__field">
                     <span>Вид документа</span
                     ><CustomSelect
                        v-model="draft.kind"
                        :options="DRAFT_KIND_OPTIONS"
                        accessible-label="Вид складского документа"
                        :disabled="busy"
                        fluid
                     />
                  </div>
                  <label class="warehouse-editor__field"
                     ><span>Дата и время</span
                     ><input
                        v-model="draft.document_at"
                        type="datetime-local"
                        step="1"
                        required
                        :disabled="busy"
                     /><small>В вашем часовом поясе</small></label
                  >
                  <div class="warehouse-editor__field">
                     <span>{{
                        draft.kind === 'transfer'
                           ? 'Склад отправления'
                           : 'Склад'
                     }}</span><WarehouseEntitySelect
                        v-model="draft.warehouse_id"
                        entity-type="warehouse"
                        accessible-label="Склад документа"
                        :selected-label="
                           document?.warehouse_id === draft.warehouse_id
                              ? (document.warehouse_name ?? '')
                              : ''
                        "
                        :disabled="busy"
                     />
                  </div>
                  <div
                     v-if="draft.kind === 'transfer'"
                     class="warehouse-editor__field"
                  >
                     <span>Склад назначения</span
                     ><WarehouseEntitySelect
                        v-model="draft.target_warehouse_id"
                        entity-type="warehouse"
                        accessible-label="Склад назначения"
                        :selected-label="
                           document?.target_warehouse_id ===
                           draft.target_warehouse_id
                              ? (document.target_warehouse_name ?? '')
                              : ''
                        "
                        :disabled="busy"
                     />
                  </div>
               </div>
            </div>
            <StockDocumentLines
               v-model="draft.lines"
               :adjustment="draft.kind === 'adjustment'"
               :disabled="busy"
            />
            <div class="warehouse-editor__section">
               <label
                  class="warehouse-editor__field warehouse-editor__field--comment"
                  ><span>{{
                     draft.kind === 'adjustment'
                        ? 'Причина корректировки (обязательно)'
                        : 'Комментарий'
                  }}</span
                  ><textarea
                     v-model="draft.comment"
                     maxlength="4000"
                     rows="3"
                     :placeholder="
                        draft.kind === 'adjustment'
                           ? 'Объясните, почему фактическое количество отличается от учётного'
                           : 'Дополнительная информация о документе'
                     "
                     :required="draft.kind === 'adjustment'"
                     :disabled="busy"
                  />
               </label>
            </div>
            <footer class="warehouse-editor__footer">
               <button
                  class="button button--primary warehouse-register__create"
                  type="submit"
                  :disabled="saveDisabled"
               >
                  <span>{{
                     saving ? 'Сохранение…' : 'Сохранить черновик'
                  }}</span>
               </button>
               <RouterLink :to="backTo" class="warehouse-register__text-button"
                  >К списку документов</RouterLink
               >
               <span class="warehouse-editor__hint"
                  >Документ сохранится без проведения</span
               >
            </footer>
         </form>
         <StockDocumentHistory
            v-if="id && ready && document"
            :document-id="id"
            :version="document.version"
         />
      </div>
      <RelationshipPanel
         v-if="id && ready && document"
         product-code="warehouse"
         entity-type="document"
         :entity-id="id"
      />
   </section>
</template>
