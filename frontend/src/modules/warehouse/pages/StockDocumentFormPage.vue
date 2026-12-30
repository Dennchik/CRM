<script setup lang="ts">
import { computed, onBeforeUnmount, useTemplateRef, nextTick } from 'vue';
import {
   onBeforeRouteLeave,
   onBeforeRouteUpdate,
   useRoute,
   useRouter,
} from 'vue-router';

import { confirmAction } from '@/core/confirmation';
import CustomSelect from '@/core/CustomSelect.vue';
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
import '@/scss/components/stock-document.scss';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const id = computed(() => String(route.params.id ?? ''));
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
} = useStockDraft(() => id.value);
const errorBox = useTemplateRef<HTMLElement>('errorBox');
const busy = computed(() => loading.value || saving.value);

async function saveDraft() {
   const creating = !id.value;
   const tenantId = auth.tenantId;
   const result = await save();
   if (result && creating && auth.tenantId === tenantId) {
      await router.replace({
         name: 'warehouse-document-edit',
         params: { id: result.id },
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
   if (saving.value) return false;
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
   if (dirty.value || saving.value) {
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
   <section class="stock-page" :aria-busy="busy">
      <header class="stock-page__header">
         <div>
            <RouterLink :to="{ name: 'warehouse-documents' }"
               >← К документам</RouterLink
            >
            <h1 class="stock-page__title">
               {{
                  document
                     ? `${DOCUMENT_KIND_LABELS[document.kind]} · ${DOCUMENT_STATUS_LABELS[document.status]}`
                     : id
                       ? 'Складской документ'
                       : 'Новый складской документ'
               }}
            </h1>
            <p v-if="document" class="stock-document__number">
               № {{ document.number }} · Версия {{ document.version }}
            </p>
         </div>
         <button
            v-if="id"
            class="button stock-page__secondary"
            type="button"
            :disabled="busy"
            @click="reloadDocument"
         >
            <span>Загрузить сохранённую версию</span>
         </button>
      </header>
      <div
         v-if="errors.length"
         ref="errorBox"
         class="stock-page__error"
         role="alert"
         tabindex="-1"
      >
         <ul>
            <li v-for="(error, index) in errors" :key="index">{{ error }}</li>
         </ul>
      </div>
      <p v-if="success" class="stock-document__notice" role="status">
         {{ success }}
      </p>
      <RouterLink
         v-if="uncertain"
         :to="{ name: 'warehouse-documents' }"
         target="_blank"
         rel="noopener"
         >Проверить список документов в новой вкладке</RouterLink
      >
      <p v-if="loading" role="status">Загрузка документа…</p>
      <template v-if="ready && readonly && document">
         <p class="stock-document__notice">
            Этот документ доступен только для просмотра. Редактируется только
            черновик.
         </p>
         <dl class="stock-document__summary">
            <div>
               <dt>Склад</dt>
               <dd>{{ document.warehouse_name || document.warehouse_id }}</dd>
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
                  {{ new Date(document.document_at).toLocaleString('ru-RU') }}
               </dd>
            </div>
            <div>
               <dt>Комментарий</dt>
               <dd>{{ document.comment || '—' }}</dd>
            </div>
         </dl>
         <div class="stock-page__scroll">
            <table class="stock-page__table">
               <caption class="stock-page__caption">
                  Строки документа
               </caption>
               <thead>
                  <tr>
                     <th scope="col">Товар</th>
                     <th scope="col">Количество</th>
                     <th scope="col">Единица</th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="line in document.lines" :key="line.id">
                     <th scope="row">
                        {{ line.snapshot.name || line.product_id
                        }}<small class="stock-page__muted">{{
                           line.snapshot.sku
                        }}</small>
                     </th>
                     <td>{{ formatStockQuantity(line.quantity) }}</td>
                     <td>{{ line.snapshot.unit }}</td>
                  </tr>
               </tbody>
            </table>
         </div>
      </template>
      <form
         v-else-if="ready"
         :key="auth.tenantId ?? ''"
         class="stock-document__form"
         @submit.prevent="saveDraft"
      >
         <p class="stock-page__description">
            Сохранение создаёт или обновляет только черновик. Остатки и резервы
            не изменяются.
         </p>
         <div class="stock-document__fields">
            <div class="stock-document__field">
               <span>Вид документа</span
               ><CustomSelect
                  v-model="draft.kind"
                  :options="DRAFT_KIND_OPTIONS"
                  accessible-label="Вид складского документа"
                  :disabled="busy"
                  fluid
               />
            </div>
            <label class="stock-document__field"
               ><span>Дата и время (ваш часовой пояс)</span
               ><input
                  v-model="draft.document_at"
                  type="datetime-local"
                  step="1"
                  required
                  :disabled="busy"
            /></label>
            <div class="stock-document__field">
               <span>{{
                  draft.kind === 'transfer' ? 'Склад отправления' : 'Склад'
               }}</span
               ><WarehouseEntitySelect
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
            <div v-if="draft.kind === 'transfer'" class="stock-document__field">
               <span>Склад назначения</span
               ><WarehouseEntitySelect
                  v-model="draft.target_warehouse_id"
                  entity-type="warehouse"
                  accessible-label="Склад назначения"
                  :selected-label="
                     document?.target_warehouse_id === draft.target_warehouse_id
                        ? (document.target_warehouse_name ?? '')
                        : ''
                  "
                  :disabled="busy"
               />
            </div>
         </div>
         <label class="stock-document__field"
            ><span>{{
               draft.kind === 'adjustment'
                  ? 'Причина корректировки (обязательно)'
                  : 'Комментарий'
            }}</span
            ><textarea
               v-model="draft.comment"
               maxlength="4000"
               rows="3"
               :required="draft.kind === 'adjustment'"
               :disabled="busy"
            />
         </label>
         <StockDocumentLines
            v-model="draft.lines"
            :adjustment="draft.kind === 'adjustment'"
            :disabled="busy"
         />
         <footer class="stock-document__actions">
            <button
               class="button button--primary"
               type="submit"
               :disabled="busy || conflict || uncertain || (!!id && !dirty)"
            >
               <span>{{ saving ? 'Сохранение…' : 'Сохранить черновик' }}</span>
            </button>
            <span v-if="dirty" class="stock-page__description"
               >Есть несохранённые изменения</span
            >
            <button
               v-if="uncertain"
               class="button stock-page__secondary"
               type="button"
               @click="uncertain = false"
            >
               <span>Список проверен — разрешить повторную отправку</span>
            </button>
         </footer>
      </form>
   </section>
</template>
