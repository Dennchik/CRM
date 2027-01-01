<script setup lang="ts" generic="TRow">
import {
   computed,
   ref,
   shallowRef,
   watch,
   useTemplateRef,
   onMounted,
   onBeforeUnmount,
} from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useTableLoading } from './useTableLoading';
import { useTablePreferences } from './useTablePreferences';
import DataTableSettings from './DataTableSettings.vue';
import type {
   DataTableColumn,
   DataTableColumnPreference,
   DataTableColumnState,
} from './data-table.types';
import '../scss/components/data-table.scss';
const props = withDefaults(
   defineProps<{
      rows: readonly TRow[];
      columns: readonly DataTableColumn[];
      rowKey: (row: TRow) => string | number;
      storageKey: string;
      settingsOpen: boolean;
      settingsTitle: string;
      sharedKey?: string;
      tableClass?: string;
      tableLabel?: string;
      empty?: boolean;
      loading?: boolean;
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
function ensureDataColumn(columns: DataTableColumnState[]) {
   const available = columns.filter(
      (column) => !column.settingsHidden && !column.unavailableReason
   );
   if (!available.some((column) => column.visible) && available[0])
      available[0].visible = true;
   return columns;
}
function createDefaultState(): DataTableColumnState[] {
   return ensureDataColumn(
      props.columns.map((column, order) => ({
         ...column,
         visible:
            !column.unavailableReason &&
            (!!column.locked || column.defaultVisible !== false),
         order,
      }))
   );
}
const columnState = ref<DataTableColumnState[]>(createDefaultState());
const visibleColumns = computed(() =>
   [...columnState.value]
      .filter((column) => column.visible)
      .sort((a, b) => a.order - b.order)
);
const viewColumns = computed(() =>
   columnState.value.map(({ key, visible, order, label }) => ({
      key,
      visible,
      order,
      label,
   }))
);
async function applyViewColumns(columns: DataTableColumnPreference[]) {
   const key = props.storageKey;
   if (!preferences.loaded.value) await preferences.reload();
   if (key !== props.storageKey) return false;
   if (!preferences.loaded.value)
      throw new Error(
         'Не удалось загрузить настройки столбцов. Повторите применение представления.'
      );
   return preferences.save(columns, false);
}
function normalize(columns: DataTableColumnState[]) {
   const sorted = [
      ...columns.filter((column) => column.locked),
      ...columns
         .filter((column) => !column.locked)
         .sort((a, b) => a.order - b.order),
   ];
   return ensureDataColumn(
      sorted.map((column, order) => ({
         ...column,
         visible:
            !column.unavailableReason && (!!column.locked || column.visible),
         order,
      }))
   );
}
function restorePreferences(parsed: DataTableColumnPreference[] | null) {
   const defaults = createDefaultState();
   columnState.value = defaults;
   if (!Array.isArray(parsed)) return;
   const saved = new Map<string, DataTableColumnPreference>();
   for (const item of parsed)
      if (
         item &&
         typeof item.key === 'string' &&
         typeof item.visible === 'boolean' &&
         Number.isFinite(item.order)
      )
         saved.set(item.key, item);
   columnState.value = normalize(
      defaults.map((column) => {
         const preference = saved.get(column.key);
         return preference
            ? {
                 ...column,
                 visible: preference.visible,
                 order: preference.order,
                 label:
                    typeof preference.label === 'string' &&
                    preference.label.trim()
                       ? preference.label.trim().slice(0, 80)
                       : column.label,
              }
            : column;
      })
   );
}
const preferences = useTablePreferences(
   () => props.storageKey,
   () => props.sharedKey,
   restorePreferences
);
const { canShare, saving, error } = preferences;
const settingsVersion = shallowRef(0);
watch(
   () => props.settingsOpen,
   (open) => {
      if (open) {
         settingsVersion.value = preferences.version();
         error.value = '';
      }
   }
);
function closeSettings() {
   if (!saving.value) emit('update:settingsOpen', false);
}
async function applySettings(columns: DataTableColumnState[], forAll: boolean) {
   const normalized = normalize(columns.map((column) => ({ ...column })));
   const values: DataTableColumnPreference[] = normalized.map(
      ({ key, visible, order, label }) => ({
         key,
         visible,
         order,
         ...(label !== props.columns.find((column) => column.key === key)?.label
            ? { label }
            : {}),
      })
   );
   if (await preferences.save(values, forAll, settingsVersion.value))
      closeSettings();
}
const { displayedRows, pending, revealing } = useTableLoading(
   () => props.rows,
   () => props.loading,
   () => props.storageKey
);
const head = useTemplateRef<HTMLElement>('head');
const root = useTemplateRef<HTMLElement>('root');
const headerHeight = shallowRef(48);
let headerObserver: ResizeObserver | undefined;
function measureHeader() {
   if (head.value && root.value)
      headerHeight.value =
         head.value.getBoundingClientRect().bottom -
         root.value.getBoundingClientRect().top;
}
onMounted(() => {
   measureHeader();
   if (typeof ResizeObserver !== 'undefined' && head.value) {
      headerObserver = new ResizeObserver(measureHeader);
      headerObserver.observe(head.value);
      if (root.value) headerObserver.observe(root.value);
   }
});
onBeforeUnmount(() => headerObserver?.disconnect());
function handleHeaderClick(column: DataTableColumnState) {
   if (!pending.value && column.sortable) emit('sort', column.key);
}
function isActiveSort(column: DataTableColumnState) {
   return column.sortable && props.sortField === column.key;
}
watch(() => props.columns, preferences.restore);
</script>

<template>
   <div
      ref="root"
      class="data-table"
      :class="{
         'data-table--pending': pending,
         'data-table--revealing': revealing,
         'data-table--initial-loading': pending && !displayedRows.length,
      }"
      :aria-busy="pending"
   >
      <slot
         name="toolbar"
         :columns="viewColumns"
         :apply-columns="applyViewColumns"
      />
      <table
         :class="['data-table__table', tableClass]"
         :aria-label="tableLabel"
         style="width: 100%"
      >
         <thead ref="head">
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
         <tbody :inert="pending">
            <tr v-for="row in displayedRows" :key="rowKey(row)">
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
            <tr v-if="empty && !pending && !displayedRows.length">
               <td :colspan="Math.max(visibleColumns.length, 1)">
                  <slot name="empty" />
               </td>
            </tr>
         </tbody>
      </table>

      <ContentPreloader
         :loading="pending"
         overlay
         :show-label="false"
         label="Загрузка данных таблицы"
         :style="{ top: `${headerHeight}px` }"
      />
      <Teleport to="body">
         <Transition name="data-table-settings">
            <DataTableSettings
               v-if="settingsOpen"
               :columns="columnState"
               :defaults="createDefaultState()"
               :title="settingsTitle"
               :can-share="canShare"
               :saving="saving"
               :error="error"
               @close="closeSettings"
               @apply="applySettings"
            />
         </Transition>
      </Teleport>
   </div>
</template>
