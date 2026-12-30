<script setup lang="ts">
import {
   computed,
   nextTick,
   onBeforeUnmount,
   onMounted,
   ref,
   shallowRef,
   useId,
   useTemplateRef,
} from 'vue';
import type { DataTableColumnState } from './data-table.types';

const props = defineProps<{
   columns: readonly DataTableColumnState[];
   defaults: readonly DataTableColumnState[];
   title: string;
   canShare: boolean;
   saving: boolean;
   error: string;
}>();
const emit = defineEmits<{
   close: [];
   apply: [value: DataTableColumnState[], forAll: boolean];
}>();
const clone = (columns: readonly DataTableColumnState[]) =>
   columns.map((column) => ({ ...column }));
const draft = ref(clone(props.columns));
const search = shallowRef('');
const editing = shallowRef('');
const caption = shallowRef('');
const dragged = shallowRef('');
const panel = useTemplateRef<HTMLElement>('panel');
const renameInput = shallowRef<HTMLInputElement | null>(null);
function setRenameInput(element: unknown) {
   renameInput.value = element instanceof HTMLInputElement ? element : null;
}
const titleId = useId();
const forAll = shallowRef(false);
const originalLabel = (column: DataTableColumnState) =>
   props.defaults.find((item) => item.key === column.key)?.label ??
   column.label;
const configurable = computed(() =>
   draft.value
      .filter((column) => !column.settingsHidden)
      .sort((a, b) => a.order - b.order)
);
const shown = computed(() => {
   const query = search.value.toLocaleLowerCase().trim();
   return configurable.value.filter(
      (column) =>
         !query ||
         `${column.label} ${originalLabel(column)}`
            .toLocaleLowerCase()
            .includes(query)
   );
});
const available = computed(() =>
   configurable.value.filter((column) => !column.unavailableReason)
);
const allSelected = computed(
   () =>
      !!available.value.length &&
      available.value.every((column) => column.visible)
);
const someSelected = computed(() =>
   available.value.some((column) => column.visible)
);
function toggleAll() {
   const visible = !allSelected.value;
   for (const column of available.value)
      if (!column.locked) column.visible = visible;
   if (!available.value.some(column => column.visible) && available.value[0]) available.value[0].visible = true;
}
function toggle(column: DataTableColumnState, event: Event) {
   if (column.locked || column.unavailableReason) return;
   if (
      column.visible &&
      available.value.filter((item) => item.visible).length <= 1
   )
      return;
   column.visible = (event.target as HTMLInputElement).checked;
}
async function rename(column: DataTableColumnState) {
   editing.value = column.key;
   caption.value = column.label;
   await nextTick();
   renameInput.value?.focus();
   renameInput.value?.select();
}
function commitName() {
   const column = draft.value.find((item) => item.key === editing.value);
   if (column)
      column.label = caption.value.trim().slice(0, 80) || originalLabel(column);
   editing.value = '';
}
function move(sourceKey: string, targetKey: string) {
   const movable = configurable.value.filter((column) => !column.locked);
   const source = movable.findIndex((column) => column.key === sourceKey);
   const target = movable.findIndex((column) => column.key === targetKey);
   if (source < 0 || target < 0 || source === target) return;
   const [column] = movable.splice(source, 1);
   movable.splice(target, 0, column!);
   const fixed = draft.value.filter(
      (column) => column.locked || column.settingsHidden
   );
   draft.value = [...fixed, ...movable].map((column, order) => ({
      ...column,
      order,
   }));
}
function startDrag(event: DragEvent, column: DataTableColumnState) {
   if (column.locked || editing.value) {
      event.preventDefault();
      return;
   }
   dragged.value = column.key;
   event.dataTransfer?.setData('text/plain', column.key);
   if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
}
function drop(event: DragEvent, column: DataTableColumnState) {
   event.preventDefault();
   move(dragged.value, column.key);
   dragged.value = '';
}
function keyboardMove(column: DataTableColumnState, direction: number) {
   const items = configurable.value.filter((item) => !item.locked);
   const next =
      items[items.findIndex((item) => item.key === column.key) + direction];
   if (next) move(column.key, next.key);
}
function reset() {
   draft.value = clone(props.defaults);
   editing.value = '';
   search.value = '';
}
function apply() {
   commitName();
   emit('apply', clone(draft.value), forAll.value);
}
let previousFocus: HTMLElement | null = null;
let previousOverflow = '';
function handleKey(event: KeyboardEvent) {
   if (event.defaultPrevented) return;
   if (props.saving && event.key === 'Escape') { event.preventDefault(); return; }
   if (event.key === 'Escape') {
      event.preventDefault();
      if (editing.value) editing.value = '';
      else emit('close');
      return;
   }
   if (event.key !== 'Tab' || !panel.value) return;
   const elements = [
      ...panel.value.querySelectorAll<HTMLElement>(
         'button:not([disabled]), input:not([disabled]), [tabindex="0"]'
      ),
   ].filter((element) => element.getClientRects().length);
   const first = elements[0],
      last = elements.at(-1);
   if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
   } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
   }
}
onMounted(() => {
   previousFocus =
      document.activeElement instanceof HTMLElement
         ? document.activeElement
         : null;
   previousOverflow = document.body.style.overflow;
   document.body.style.overflow = 'hidden';
   document.addEventListener('keydown', handleKey);
   panel.value
      ?.querySelector<HTMLInputElement>('[data-table-settings-search]')
      ?.focus();
});
onBeforeUnmount(() => {
   document.removeEventListener('keydown', handleKey);
   document.body.style.overflow = previousOverflow;
   previousFocus?.focus();
});
</script>

<template>
   <div class="data-table-settings" @click.self="!saving && emit('close')">
      <section
         ref="panel"
         class="data-table-settings__panel"
         role="dialog"
         aria-modal="true"
         :aria-labelledby="titleId"
         tabindex="-1"
         data-table-settings-panel
      >
         <header class="data-table-settings__header">
            <h2 :id="titleId" class="data-table-settings__title">
               {{ title }}
            </h2>
            <button
               class="button data-table-settings__close"
               type="button"
               aria-label="Закрыть настройки списка"
               :disabled="saving" @click="emit('close')"
            >
               <span aria-hidden="true">×</span>
            </button>
         </header>
         <div class="data-table-settings__content" :inert="saving">
            <label class="data-table-settings__search"
               ><input
                  v-model="search"
                  data-table-settings-search
                  type="search"
                  aria-label="Поиск по полям"
                  placeholder="Поиск по полям" /><span
                  class="pi pi-search"
                  aria-hidden="true"
               ></span
            ></label>
            <div
               class="data-table-settings__list"
               role="list"
               aria-label="Поля списка"
            >
               <div
                  v-for="column in shown"
                  :key="column.key"
                  class="data-table-settings__item"
                  :class="{
                     'data-table-settings__item--selected': column.visible,
                     'data-table-settings__item--unavailable':
                        !!column.unavailableReason,
                     'data-table-settings__item--dragging':
                        dragged === column.key,
                  }"
                  role="listitem"
                  :title="column.unavailableReason || originalLabel(column)"
                  :draggable="!column.locked && !editing"
                  tabindex="0"
                  @dragstart="startDrag($event, column)"
                  @dragover.prevent
                  @drop="drop($event, column)"
                  @dragend="dragged = ''"
                  @keydown.alt.up.prevent="keyboardMove(column, -1)"
                  @keydown.alt.down.prevent="keyboardMove(column, 1)"
               >
                  <template v-if="editing === column.key"
                     ><input
                        :ref="setRenameInput"
                        v-model="caption"
                        class="data-table-settings__rename-input"
                        :aria-label="`Название поля ${originalLabel(column)}`"
                        maxlength="80"
                        @keydown.enter.prevent="commitName"
                        @keydown.esc.stop.prevent="editing = ''"
                     /><button
                        class="button data-table-settings__edit data-table-settings__edit--visible"
                        type="button"
                        aria-label="Сохранить название поля"
                        @click="commitName"
                     >
                        <span aria-hidden="true">✓</span>
                     </button></template
                  >
                  <template v-else
                     ><label class="data-table-settings__visibility"
                        ><input
                           type="checkbox"
                           :checked="column.visible"
                           :disabled="
                              column.locked ||
                              !!column.unavailableReason ||
                              (column.visible &&
                                 available.filter((item) => item.visible)
                                    .length <= 1)
                           "
                           @change="toggle(column, $event)"
                        /><span>{{ column.label }}</span
                        ><small
                           v-if="column.unavailableReason"
                           class="data-table-settings__unavailable-label"
                           >недоступно</small
                        ></label
                     ><button
                        v-if="!column.unavailableReason"
                        class="button data-table-settings__edit"
                        type="button"
                        :aria-label="`Переименовать поле ${column.label}`"
                        :title="`Изменить название: ${column.label}`"
                        @click="rename(column)"
                     >
                        <span
                           class="pi pi-pencil"
                           aria-hidden="true"
                        ></span></button
                  ></template>
               </div>
            </div>
            <p
               v-if="!shown.length"
               class="data-table-settings__empty"
               role="status"
            >
               Поля не найдены. Измените поисковый запрос.
            </p>
         </div>
         <p v-if="error" class="data-table-settings__error" role="alert">{{ error }}</p>
         <footer class="data-table-settings__actions">
            <label class="data-table-settings__select-all"
               ><input
                  type="checkbox"
                  :checked="allSelected"
                  :indeterminate="someSelected && !allSelected"
                                    :disabled="saving || !available.length" @change="toggleAll"
               /><span>Выбрать все</span></label
            >
            <label class="data-table-settings__scope" :title="canShare ? 'Применить для всех пользователей текущей организации' : 'Общие настройки может менять владелец или администратор организации'">
               <input v-model="forAll" type="checkbox" :disabled="saving || !canShare" /><span>Для всех</span>
            </label>
            <div class="data-table-settings__primary-actions">
               <button
                  class="button button--primary data-table-settings__apply"
                  type="button"
                  :disabled="saving" @click="apply"
               >
                  <span>{{ saving ? 'Сохранение…' : 'Применить' }}</span></button
               ><button
                  class="button data-table-settings__cancel"
                  type="button"
                  :disabled="saving" @click="emit('close')"
               >
                  <span>Отменить</span>
               </button>
            </div>
            <button
               class="button data-table-settings__reset"
               type="button"
               :disabled="saving" @click="reset"
            >
               <span aria-hidden="true">↶</span><span>По умолчанию</span>
            </button>
         </footer>
      </section>
   </div>
</template>
