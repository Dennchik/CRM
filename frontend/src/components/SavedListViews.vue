<script setup lang="ts">
import {
   computed,
   nextTick,
   onMounted,
   onScopeDispose,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router';
import CustomSelect from '@/core/CustomSelect.vue';
import { confirmAction } from '@/core/confirmation';
import { extractApiError } from '@/core/api';
import { useListViews } from './useListViews';
import { useDefaultListView } from './useDefaultListView';
import {
   applyViewQuery,
   viewQuery,
   viewFingerprint,
   type ListViewConfiguration,
   type ListViewResource,
   type SavedListView,
} from './list-views';
import type { DataTableColumnPreference } from './data-table.types';
import '@/scss/components/saved-list-views.scss';

const props = withDefaults(
   defineProps<{
      resource: ListViewResource;
      columns?: DataTableColumnPreference[];
      applyColumns?: (columns: DataTableColumnPreference[]) => Promise<boolean>;
      captureQuery?: () => Record<string, string | undefined>;
      applyQuery?: (query: Record<string, string>) => Promise<void>;
   }>(),
   { columns: () => [] }
);
const route = useRoute(),
   router = useRouter();
const {
   items,
   canShare,
   busy,
   loading,
   ready,
   error,
   identity,
   load,
   save,
   remove,
} = useListViews(() => props.resource);
const selectedId = shallowRef(''),
   editing = shallowRef(false),
   name = shallowRef(''),
   forAll = shallowRef(false);
const original = shallowRef<SavedListView | undefined>(),
   snapshot = shallowRef<ListViewConfiguration>();
const dialog = useTemplateRef<HTMLDialogElement>('dialog'),
   titleId = useId();
const applying = shallowRef(false),
   notice = shallowRef('');
const selected = computed(() =>
   items.value.find((item) => item.id === selectedId.value)
);
const canEdit = computed(
   () =>
      !!selected.value &&
      (selected.value.scope === 'personal' || canShare.value)
);
const options = computed(() => [
   { value: '', label: 'Текущее представление' },
   ...items.value.map((item) => ({
      value: item.id,
      label: `${item.name}${item.scope === 'shared' ? ' · Для всех' : ''}${item.id === defaultId.value ? ' · По умолчанию' : ''}`,
   })),
]);
const current = () => ({
   query: viewQuery(props.resource, props.captureQuery?.() ?? route.query),
   columns: props.columns.map((column) => ({ ...column })),
});
const changed = computed(
   () =>
      !!selected.value &&
      viewFingerprint(current()) !==
         viewFingerprint(selected.value.configuration)
);
const {
   defaultId,
   defaultReady,
   defaultBusy,
   defaultError,
   setDefault,
   markInteracted,
   reloadDefaults,
} = useDefaultListView({
   resource: () => props.resource,
   identity: () => identity.value,
   ready: () => ready.value && !loading.value,
   items: () => items.value,
   query: () => current().query,
   routeQuery: () => route.query,
   apply,
});
const defaultMissing = computed(
   () =>
      ready.value &&
      !!defaultId.value &&
      !items.value.some((item) => item.id === defaultId.value)
);
onMounted(() => {
   document.addEventListener('pointerdown', markInteracted, true);
   document.addEventListener('keydown', markInteracted, true);
});
onScopeDispose(() => {
   document.removeEventListener('pointerdown', markInteracted, true);
   document.removeEventListener('keydown', markInteracted, true);
});
function refreshViews() {
   void load();
   void reloadDefaults();
}
async function chooseDefault(event: Event) {
   const input = event.target as HTMLInputElement;
   const enabled = input.checked;
   if (await setDefault(enabled ? selectedId.value : null))
      notice.value = enabled
         ? 'Представление выбрано по умолчанию.'
         : 'Выбор по умолчанию сброшен.';
   input.checked = !!selectedId.value && defaultId.value === selectedId.value;
}

async function apply(id: string | number | null) {
   const item = items.value.find((row) => row.id === id);
   selectedId.value = typeof id === 'string' ? id : '';
   if (!item || applying.value) return;
   const key = identity.value,
      path = route.path;
   applying.value = true;
   notice.value = '';
   error.value = '';
   try {
      const failure = props.applyQuery
         ? await props.applyQuery(
              viewQuery(props.resource, item.configuration.query)
           )
         : await router.push({
              query: applyViewQuery(
                 props.resource,
                 route.query,
                 item.configuration.query
              ) as LocationQueryRaw,
              hash: route.hash,
           });
      if (
         key !== identity.value ||
         route.path !== path ||
         (failure && failure.type !== 16)
      )
         return;
      if (
         !props.applyColumns ||
         (await props.applyColumns(item.configuration.columns))
      )
         notice.value = 'Представление применено.';
   } catch (failure) {
      if (key === identity.value) error.value = extractApiError(failure);
   } finally {
      if (key === identity.value) applying.value = false;
   }
}
async function open(update: boolean) {
   original.value =
      update && selected.value ? structuredClone(selected.value) : undefined;
   snapshot.value = current();
   name.value = original.value?.name ?? '';
   forAll.value = original.value?.scope === 'shared';
   error.value = '';
   editing.value = true;
   await nextTick();
   dialog.value?.showModal();
}
function close() {
   if (busy.value) return;
   dialog.value?.close();
   editing.value = false;
}
async function submit() {
   if (!snapshot.value || !name.value.trim()) return;
   const result = await save(
      name.value.trim(),
      snapshot.value,
      forAll.value ? 'shared' : 'personal',
      original.value
   );
   if (result) {
      selectedId.value = result.id;
      notice.value = 'Представление сохранено.';
      close();
   }
}
async function discard() {
   const item = selected.value,
      key = identity.value;
   if (
      !item ||
      !(await confirmAction(
         `Удалить представление «${item.name}»? Данные списка сохранятся.`,
         { confirmLabel: 'Удалить' }
      )) ||
      key !== identity.value
   )
      return;
   if (await remove(item)) {
      selectedId.value = '';
      notice.value = 'Представление удалено. Условия списка сохранены.';
   }
}
watch(
   identity,
   () => {
      dialog.value?.close();
      editing.value = false;
      selectedId.value = '';
      applying.value = false;
      notice.value = '';
   },
   { flush: 'sync' }
);
onScopeDispose(() => dialog.value?.close());
</script>

<template>
   <div class="saved-list-views" aria-label="Сохранённые представления">
      <div class="saved-list-views__controls">
         <div class="saved-list-views__select">
            <CustomSelect
               :model-value="selectedId"
               :options="options"
               accessible-label="Сохранённое представление"
               selection-style="check"
               :disabled="!ready || busy || defaultBusy || applying"
               @update:model-value="apply"
            />
         </div>
         <button
            class="button"
            type="button"
            :disabled="!ready || busy || applying"
            @click="open(false)"
         >
            <span>Сохранить как</span>
         </button>
         <button
            class="button"
            type="button"
            :disabled="!ready || !canEdit || busy || applying"
            @click="open(true)"
         >
            <span>Обновить</span>
         </button>
         <button
            class="button"
            type="button"
            :disabled="!ready || !canEdit || busy || applying"
            @click="discard"
         >
            <span>Удалить</span>
         </button>
         <button
            class="button"
            type="button"
            :disabled="loading || busy || applying"
            aria-label="Обновить список представлений"
            @click="refreshViews"
         >
            <span aria-hidden="true">↻</span>
         </button>
         <label
            class="saved-list-views__check"
            title="Применять выбранный вариант при открытии списка"
         >
            <input
               type="checkbox"
               :checked="!!selectedId && defaultId === selectedId"
               :disabled="
                  !selectedId ||
                  !ready ||
                  !defaultReady ||
                  busy ||
                  defaultBusy ||
                  applying
               "
               @change="chooseDefault"
            />По умолчанию
         </label>
         <button
            v-if="defaultMissing"
            class="button"
            type="button"
            :disabled="!defaultReady || defaultBusy"
            @click="setDefault(null)"
         >
            <span>Сбросить выбор по умолчанию</span>
         </button>
      </div>
      <p v-if="defaultMissing" class="saved-list-views__notice">
         Представление по умолчанию удалено или недоступно. Автоматическое
         применение недоступно.
      </p>
      <p v-if="defaultError" class="saved-list-views__error" role="alert">
         {{ defaultError }}
      </p>
      <p v-if="error && !editing" class="saved-list-views__error" role="alert">
         {{ error }}
      </p>
      <p v-if="notice" class="saved-list-views__notice" role="status">
         {{ notice }}
      </p>
      <p v-if="changed" class="saved-list-views__notice">
         Есть несохранённые изменения представления.
      </p>
      <dialog
         ref="dialog"
         class="saved-list-views__dialog"
         :aria-labelledby="titleId"
         @cancel.prevent="close"
      >
         <form @submit.prevent="submit">
            <h2 :id="titleId">
               {{
                  original ? 'Обновление представления' : 'Новое представление'
               }}
            </h2>
            <label class="saved-list-views__field"
               >Название<input
                  v-model="name"
                  maxlength="80"
                  required
                  :disabled="busy"
            /></label>
            <p>
               {{
                  columns.length
                     ? 'Сохраняются применённые условия поиска, сортировка и столбцы.'
                     : 'Сохраняются применённые фильтры ленты.'
               }}
               Номер страницы и несохранённый текст поиска не включаются.
            </p>
            <label class="saved-list-views__check"
               ><input
                  v-model="forAll"
                  type="checkbox"
                  :disabled="!canShare || !!original || busy"
               />Для всех</label
            >
            <p v-if="forAll">
               Вариант доступен всем сотрудникам организации с правом просмотра
               списка. Общие варианты изменяет администратор. Доступ к данным от
               этого не расширяется.
            </p>
            <p v-else>
               Вариант доступен только вам в этой организации и сохраняется на
               сервере для других устройств.
            </p>
            <p v-if="error" class="saved-list-views__error" role="alert">
               {{ error }}
            </p>
            <div class="saved-list-views__actions">
               <button
                  class="button"
                  type="button"
                  :disabled="busy"
                  @click="close"
               >
                  <span>Отмена</span>
               </button>
               <button
                  class="button button--primary"
                  type="submit"
                  :disabled="busy || !name.trim()"
               >
                  <span>{{ busy ? 'Сохранение…' : 'Сохранить' }}</span>
               </button>
            </div>
         </form>
      </dialog>
   </div>
</template>
