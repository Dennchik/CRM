<script setup lang="ts" generic="TRow">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import type {
   DataTableColumn,
   DataTableColumnPreference,
} from './data-table.types';
import '../scss/components/data-table.scss';

interface ColumnState extends DataTableColumn {
   visible: boolean;
   order: number;
}

const props = withDefaults(
   defineProps<{
      rows: readonly TRow[];
      columns: readonly DataTableColumn[];
      rowKey: (row: TRow) => string | number;
      storageKey: string;
      settingsOpen: boolean;
      settingsTitle: string;
      tableClass?: string;
      tableLabel?: string;
      empty?: boolean;
      sortField?: string;
      sortDirection?: 'asc' | 'desc';
   }>(),
   {
      tableClass: '',
      tableLabel: 'Таблица данных',
      empty: false,
      sortField: '',
      sortDirection: 'asc',
   }
);

const emit = defineEmits<{
   'update:settingsOpen': [value: boolean];
   sort: [field: string];
}>();

const columnState = ref<ColumnState[]>(createDefaultState());
const draftColumns = ref<ColumnState[]>([]);
const draggedColumnKey = ref<string | null>(null);
let previousFocus: HTMLElement | null = null;
let previousBodyOverflow = '';

const visibleColumns = computed(() =>
   [...columnState.value]
      .filter((column) => column.visible)
      .sort((a, b) => a.order - b.order)
);

const draftColumnsSorted = computed(() =>
   [...draftColumns.value]
      .filter((column) => !column.locked)
      .sort((a, b) => a.order - b.order)
);

function createDefaultState(): ColumnState[] {
   return props.columns.map((column, order) => ({
      ...column,
      visible: column.locked || column.defaultVisible !== false,
      order,
   }));
}

function cloneColumns(columns: readonly ColumnState[]) {
   return columns.map((column) => ({ ...column }));
}

function storageName() {
   return `crystal:data-table:${props.storageKey}:v1`;
}

function restorePreferences() {
   columnState.value = createDefaultState();

   try {
      const raw = localStorage.getItem(storageName());
      if (!raw) return;

      const parsed: unknown = JSON.parse(raw);
      if (!Array.isArray(parsed)) return;

      const saved = new Map<string, DataTableColumnPreference>();
      for (const item of parsed) {
         if (
            item &&
            typeof item === 'object' &&
            typeof item.key === 'string' &&
            typeof item.visible === 'boolean' &&
            typeof item.order === 'number' &&
            Number.isFinite(item.order)
         ) {
            saved.set(item.key, item as DataTableColumnPreference);
         }
      }

      const restored = createDefaultState().map((column) => {
         const preference = saved.get(column.key);
         if (!preference) return column;

         return {
            ...column,
            visible: column.locked || preference.visible,
            order: preference.order,
         };
      });

      columnState.value = normalizeOrder(restored);
   } catch {
      // Повреждённые или недоступные локальные настройки не блокируют таблицу.
   }
}

function normalizeOrder(columns: ColumnState[]) {
   const locked = columns.filter((column) => column.locked);
   const movable = columns
      .filter((column) => !column.locked)
      .sort((a, b) => a.order - b.order);
   return [...locked, ...movable].map((column, order) => ({
      ...column,
      order,
   }));
}

function handleDialogKeydown(event: KeyboardEvent) {
   if (event.key === 'Escape') {
      event.preventDefault();
      closeSettings();
      return;
   }

   if (event.key !== 'Tab') return;
   const panel = document.querySelector<HTMLElement>('[data-table-settings-panel]');
   if (!panel) return;

   const focusable = Array.from(
      panel.querySelectorAll<HTMLElement>(
         'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
   );
   const first = focusable[0];
   const last = focusable[focusable.length - 1];

   if (!first || !last) {
      event.preventDefault();
      panel.focus();
   } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
   } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
   }
}

watch(
   () => props.settingsOpen,
   async (open) => {
      if (open) {
         draftColumns.value = cloneColumns(columnState.value);
         draggedColumnKey.value = null;
         previousFocus =
            document.activeElement instanceof HTMLElement
               ? document.activeElement
               : null;
         previousBodyOverflow = document.body.style.overflow;
         document.body.style.overflow = 'hidden';
         document.addEventListener('keydown', handleDialogKeydown);
         await nextTick();
         document
            .querySelector<HTMLButtonElement>('[data-table-settings-close]')
            ?.focus();
         return;
      }

      document.removeEventListener('keydown', handleDialogKeydown);
      document.body.style.overflow = previousBodyOverflow;
      await nextTick();
      previousFocus?.focus();
      previousFocus = null;
   }
);

watch(() => props.storageKey, restorePreferences);

onUnmounted(() => {
   document.removeEventListener('keydown', handleDialogKeydown);
   if (props.settingsOpen) document.body.style.overflow = previousBodyOverflow;
});

function closeSettings() {
   draggedColumnKey.value = null;
   emit('update:settingsOpen', false);
}

function canHideColumn(column: ColumnState) {
   if (column.locked) return false;
   if (!column.visible) return true;
   return draftColumns.value.filter(
      (item) => item.visible && !item.locked
   ).length > 1;
}

function setVisibility(column: ColumnState, event: Event) {
   if (!canHideColumn(column)) return;
   column.visible = (event.target as HTMLInputElement).checked;
}

function reorderColumns(sourceKey: string, targetKey: string) {
   if (sourceKey === targetKey) return;

   const movable = draftColumns.value
      .filter((column) => !column.locked)
      .sort((a, b) => a.order - b.order);
   const sourceIndex = movable.findIndex((column) => column.key === sourceKey);
   const targetIndex = movable.findIndex((column) => column.key === targetKey);
   if (sourceIndex < 0 || targetIndex < 0) return;

   const [source] = movable.splice(sourceIndex, 1);
   movable.splice(targetIndex, 0, source);
   const locked = draftColumns.value.filter((column) => column.locked);
   draftColumns.value = [...locked, ...movable].map((column, order) => ({
      ...column,
      order,
   }));
}

function startColumnDrag(event: DragEvent, column: ColumnState) {
   if (column.locked) {
      event.preventDefault();
      return;
   }
   draggedColumnKey.value = column.key;
   event.dataTransfer?.setData('text/plain', column.key);
   if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
}

function allowColumnDrop(event: DragEvent, column: ColumnState) {
   if (!draggedColumnKey.value || column.locked) return;
   event.preventDefault();
   if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
}

function dropColumn(event: DragEvent, column: ColumnState) {
   event.preventDefault();
   const sourceKey =
      draggedColumnKey.value ?? event.dataTransfer?.getData('text/plain') ?? '';
   if (sourceKey && !column.locked) reorderColumns(sourceKey, column.key);
   draggedColumnKey.value = null;
}

function resetSettings() {
   draftColumns.value = createDefaultState();
}

function applySettings() {
   columnState.value = normalizeOrder(cloneColumns(draftColumns.value));

   const preferences: DataTableColumnPreference[] = columnState.value.map(
      ({ key, visible, order }) => ({ key, visible, order })
   );

   try {
      localStorage.setItem(storageName(), JSON.stringify(preferences));
   } catch {
      // Таблица применяет настройки и в случае запрета локального хранилища.
   }

   closeSettings();
}

function handleHeaderClick(column: ColumnState) {
   if (column.sortable) emit('sort', column.key);
}

function isActiveSort(column: ColumnState) {
   return column.sortable && props.sortField === column.key;
}

onMounted(restorePreferences);
</script>

<template>
   <div class="data-table">
      <table
         :class="['data-table__table', tableClass]"
         :aria-label="tableLabel"
         style="width: 100%"
      >
         <thead>
            <tr>
               <th
                  v-for="column in visibleColumns"
                  :key="column.key"
                  scope="col"
                  :class="[
                     column.headerClass,
                     { 'tasks__col--active': isActiveSort(column) },
                  ]"
                  :aria-sort="
                     isActiveSort(column)
                        ? sortDirection === 'asc'
                           ? 'ascending'
                           : 'descending'
                        : 'none'
                  "
                  @click="handleHeaderClick(column)"
               >
                  <slot
                     :name="`header-${column.key}`"
                     :column="column"
                     :sort-direction="
                        isActiveSort(column) ? sortDirection : null
                     "
                  >
                     {{ column.label }}
                  </slot>
               </th>
            </tr>
         </thead>
         <tbody>
            <tr v-for="row in rows" :key="rowKey(row)">
               <td
                  v-for="column in visibleColumns"
                  :key="column.key"
                  :class="[
                     column.cellClass,
                     { 'tasks__col--active': isActiveSort(column) },
                  ]"
               >
                  <slot
                     :name="`cell-${column.key}`"
                     :row="row"
                     :column="column"
                  />
               </td>
            </tr>
            <tr v-if="empty">
               <td :colspan="Math.max(visibleColumns.length, 1)">
                  <slot name="empty" />
               </td>
            </tr>
         </tbody>
      </table>

      <Teleport to="body">
         <Transition name="data-table-settings">
            <div
               v-if="settingsOpen"
               class="data-table-settings"
               @click.self="closeSettings"
            >
               <section
                  data-table-settings-panel
                  class="data-table-settings__panel"
                  role="dialog"
                  aria-modal="true"
                  aria-labelledby="data-table-settings-title"
                  tabindex="-1"
               >
                  <header class="data-table-settings__header">
                     <h2
                        id="data-table-settings-title"
                        class="data-table-settings__title"
                     >
                        {{ settingsTitle }}
                     </h2>
                     <button
                        data-table-settings-close
                        class="button data-table-settings__close"
                        type="button"
                        aria-label="Закрыть настройки списка"
                        @click="closeSettings"
                     >
                        <i class="icon icon-close" aria-hidden="true"></i>
                     </button>
                  </header>

                  <div class="data-table-settings__content">
                     <p class="data-table-settings__description">
                        Перетащите столбцы, чтобы изменить их порядок.
                     </p>

                     <div
                        class="data-table-settings__list"
                        role="list"
                        aria-label="Столбцы списка"
                     >
                        <div
                           v-for="column in draftColumnsSorted"
                           :key="column.key"
                           class="data-table-settings__item"
                           :class="{
                              'data-table-settings__item--dragging':
                                 draggedColumnKey === column.key,
                           }"
                           role="listitem"
                           :draggable="true"
                           @dragstart="startColumnDrag($event, column)"
                           @dragover="allowColumnDrop($event, column)"
                           @drop="dropColumn($event, column)"
                           @dragend="draggedColumnKey = null"
                        >
                           <span
                              class="data-table-settings__drag"
                              :aria-hidden="true"
                           >
                              <i class="pi pi-bars"></i>
                           </span>

                           <label class="data-table-settings__visibility">
                              <input
                                 type="checkbox"
                                 :checked="column.visible"
                                 :disabled="!canHideColumn(column)"
                                 @change="setVisibility(column, $event)"
                              />
                              <span>{{ column.label }}</span>
                           </label>
                        </div>
                     </div>

                     <footer class="data-table-settings__actions">
                        <button
                           class="button data-table-settings__reset"
                           type="button"
                           @click="resetSettings"
                        >
                           Сбросить настройки
                        </button>
                        <span class="data-table-settings__spacer"></span>
                        <button
                           class="button data-table-settings__cancel"
                           type="button"
                           @click="closeSettings"
                        >
                           Отмена
                        </button>
                        <button
                           class="button button--primary data-table-settings__apply"
                           type="button"
                           @click="applySettings"
                        >
                           Применить
                        </button>
                     </footer>
                  </div>
               </section>
            </div>
         </Transition>
      </Teleport>
   </div>
</template>
