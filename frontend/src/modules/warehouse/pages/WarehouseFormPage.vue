<script setup lang="ts">
import {
   computed,
   nextTick,
   onBeforeUnmount,
   useId,
   useTemplateRef,
} from 'vue';
import {
   onBeforeRouteLeave,
   onBeforeRouteUpdate,
   useRoute,
   useRouter,
} from 'vue-router';
import { confirmAction } from '@/core/confirmation';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import { useWarehouseEntity } from '../composables/useWarehouseEntity';
import { useAuthStore } from '@/stores/auth';
import '@/scss/components/warehouse-register.scss';
import '@/scss/components/warehouse-editor.scss';

const props = defineProps<{ entityType: 'warehouse' | 'product' }>();
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const id = computed(() => String(route.params.id ?? ''));
const isWarehouse = computed(() => props.entityType === 'warehouse');
const {
   entity,
   form,
   loading,
   saving,
   ready,
   dirty,
   error,
   success,
   uncertain,
   save,
   change,
} = useWarehouseEntity(
   () => props.entityType,
   () => id.value
);
const formId = useId();
const errorBox = useTemplateRef<HTMLElement>('errorBox');
const busy = computed(() => loading.value || saving.value);
const backTo = computed(() => ({
   name: isWarehouse.value ? 'warehouse-warehouses' : 'warehouse-products',
}));
const title = computed(() =>
   id.value
      ? isWarehouse.value
         ? 'Карточка склада'
         : 'Карточка товара'
      : isWarehouse.value
        ? 'Новый склад'
        : 'Новый товар'
);
const saveDisabled = computed(
   () =>
      !ready.value ||
      busy.value ||
      uncertain.value ||
      (!!id.value && !dirty.value)
);
async function saveEntity() {
   const creating = !id.value;
   const result = await save();
   if (result && creating)
      await router.replace({
         name: isWarehouse.value ? 'warehouse-edit' : 'warehouse-product-edit',
         params: { id: result.id },
      });
   if (error.value) {
      await nextTick();
      errorBox.value?.focus();
   }
}
async function act(action: 'archive' | 'restore' | 'delete') {
   const context = [auth.tenantId, id.value, props.entityType].join(':');
   const noun = isWarehouse.value ? 'склад' : 'товар';
   const message =
      action === 'delete'
         ? `Удалить ${noun} без возможности восстановления? Сервер проверит документы, остатки и связи перед удалением.`
         : action === 'archive'
           ? `Переместить ${noun} в архив? Связи и история сохранятся.`
           : `Восстановить ${noun} из архива?`;
   const label =
      action === 'delete'
         ? 'Удалить'
         : action === 'archive'
           ? 'В архив'
           : 'Восстановить';
   if (!(await confirmAction(message, { title: label, confirmLabel: label })))
      return;
   if (context !== [auth.tenantId, id.value, props.entityType].join(':'))
      return;
   if ((await change(action)) && action === 'delete')
      await router.push(backTo.value);
}
async function canLeave() {
   if (saving.value) return false;
   return (
      !dirty.value ||
      (await confirmAction(
         'Несохранённые изменения будут потеряны. Покинуть карточку?',
         { title: 'Несохранённые изменения', confirmLabel: 'Покинуть' }
      ))
   );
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
   <section class="warehouse-editor" :aria-busy="busy">
      <header class="warehouse-editor__header">
         <RouterLink :to="backTo" class="warehouse-editor__back"
            >‹ {{ isWarehouse ? 'К складам' : 'К товарам' }}</RouterLink
         >
         <div class="warehouse-register__header">
            <h1 class="warehouse-register__title">{{ title }}</h1>
            <button
               class="button button--primary warehouse-register__create"
               type="submit"
               :form="formId"
               :disabled="saveDisabled"
            >
               <span>{{
                  saving
                     ? 'Сохранение…'
                     : id
                       ? 'Сохранить изменения'
                       : isWarehouse
                         ? 'Создать склад'
                         : 'Создать товар'
               }}</span>
            </button>
         </div>
      </header>
      <div class="warehouse-editor__panel">
         <div class="warehouse-editor__state">
            <span class="warehouse-register__status">{{
               entity
                  ? entity.archived_at
                     ? 'В архиве'
                     : 'Активен'
                  : id
                    ? 'Карточка'
                    : 'Новая запись'
            }}</span
            ><span v-if="entity">{{ entity.name }}</span
            ><span v-if="dirty" class="warehouse-editor__unsaved" role="status"
               >Есть несохранённые изменения</span
            >
         </div>
         <p
            v-if="error"
            ref="errorBox"
            class="warehouse-editor__message warehouse-editor__message--error"
            role="alert"
            tabindex="-1"
         >
            {{ error }}
         </p>
         <p
            v-if="success"
            class="warehouse-editor__message warehouse-editor__message--success"
            role="status"
         >
            {{ success }}
         </p>
         <div v-if="uncertain" class="warehouse-editor__message">
            <p>
               Результат создания неизвестен. Проверьте список, чтобы не создать
               дубликат.
            </p>
            <RouterLink :to="backTo" target="_blank" rel="noopener"
               >Проверить список в новой вкладке</RouterLink
            ><button
               class="button warehouse-register__text-button"
               type="button"
               @click="uncertain = false"
            >
               <span>Список проверен — разрешить повторную отправку</span>
            </button>
         </div>
         <p v-if="loading" class="warehouse-editor__loading" role="status">
            Загрузка…
         </p>
         <form
            v-if="ready"
            :id="formId"
            :key="auth.tenantId ?? ''"
            class="warehouse-editor__form"
            @submit.prevent="saveEntity"
         >
            <div class="warehouse-editor__section">
               <h2 class="warehouse-editor__subtitle">Основная информация</h2>
               <p class="warehouse-editor__hint">
                  {{
                     isWarehouse
                        ? 'Код и название помогают выбрать склад при оформлении документов. Адрес можно заполнить позже.'
                        : 'Артикул и название помогают находить товар в документах. Количество учитывается в указанной базовой единице.'
                  }}
               </p>
               <div class="warehouse-editor__fields">
                  <label class="warehouse-editor__field"
                     ><span
                        >{{
                           isWarehouse ? 'Код склада' : 'Артикул'
                        }}
                        (обязательно)</span
                     ><input
                        v-if="isWarehouse"
                        v-model="form.code"
                        required
                        maxlength="40"
                        :disabled="busy" /><input
                        v-else
                        v-model="form.sku"
                        required
                        maxlength="64"
                        :disabled="busy"
                  /></label>
                  <label class="warehouse-editor__field"
                     ><span>Наименование (обязательно)</span
                     ><input
                        v-model="form.name"
                        required
                        maxlength="200"
                        :disabled="busy"
                  /></label>
                  <label v-if="isWarehouse" class="warehouse-editor__field"
                     ><span>Адрес</span
                     ><input
                        v-model="form.address"
                        maxlength="500"
                        :disabled="busy"
                  /></label>
                  <template v-else
                     ><label class="warehouse-editor__field"
                        ><span>Единица измерения (обязательно)</span
                        ><input
                           v-model="form.unit"
                           required
                           maxlength="24"
                           :disabled="busy"
                           placeholder="Например: шт., кг, м" /></label
                     ><label class="warehouse-editor__field"
                        ><span>Штрихкод</span
                        ><input
                           v-model="form.barcode"
                           maxlength="128"
                           :disabled="busy" /></label
                  ></template>
               </div>
            </div>
            <div class="warehouse-editor__section">
               <label
                  class="warehouse-editor__field warehouse-editor__field--comment"
                  ><span>Описание</span
                  ><textarea
                     v-model="form.description"
                     rows="3"
                     maxlength="4000"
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
                     saving
                        ? 'Сохранение…'
                        : id
                          ? 'Сохранить изменения'
                          : isWarehouse
                            ? 'Создать склад'
                            : 'Создать товар'
                  }}</span></button
               ><RouterLink :to="backTo" class="warehouse-register__text-button"
                  >К списку</RouterLink
               >
            </footer>
         </form>
         <div v-if="entity" class="warehouse-editor__section">
            <h2 class="warehouse-editor__subtitle">Управление записью</h2>
            <p v-if="dirty" class="warehouse-editor__hint">
               Сохраните изменения перед архивированием или удалением.
            </p>
            <div class="warehouse-editor__footer">
               <button
                  class="button warehouse-register__text-button"
                  type="button"
                  :disabled="busy || dirty"
                  @click="act(entity.archived_at ? 'restore' : 'archive')"
               >
                  <span>{{
                     entity.archived_at ? 'Восстановить' : 'В архив'
                  }}</span></button
               ><button
                  class="button button--danger"
                  type="button"
                  :disabled="busy || dirty"
                  @click="act('delete')"
               >
                  <span>Удалить {{ isWarehouse ? 'склад' : 'товар' }}</span>
               </button>
            </div>
         </div>
      </div>
      <div
         v-if="entity"
         class="warehouse-editor__panel warehouse-editor__panel--compact"
      >
         <div class="warehouse-editor__section">
            <RelationshipPanel
               product-code="warehouse"
               :entity-type="entityType"
               :entity-id="id"
               :is-archived="entity.archived_at !== null"
            />
         </div>
      </div>
   </section>
</template>
