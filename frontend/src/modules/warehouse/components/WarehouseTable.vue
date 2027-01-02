<script setup lang="ts" generic="T extends object">
import {
   computed,
   shallowRef,
   watch,
   nextTick,
   onMounted,
   onBeforeUnmount,
   useId,
   useTemplateRef,
} from 'vue';
import type { RouteLocationRaw } from 'vue-router';
import Collapse from '@/assets/collapse';
import DataTable from '@/components/DataTable.vue';
import SavedListViews from '@/components/SavedListViews.vue';
import type { ListViewBinding } from '@/components/list-views';
import type { DataTableColumn } from '@/components/data-table.types';
import { useAuthStore } from '@/stores/auth';
import '@/scss/components/warehouse-register.scss';

const props = defineProps<{
   rows: T[];
   columns: DataTableColumn[];
   rowKey: (row: T) => string;
   tableKey: string;
   label: string;
   rowLink?: (row: T) => RouteLocationRaw;
   selected?: string[];
   disabled?: boolean;
   loading?: boolean;
   sortField?: string;
   sortDirection?: 'asc' | 'desc';
   views?: ListViewBinding;
}>();
const emit = defineEmits<{
   'update:selected': [value: string[]];
   sort: [field: string];
}>();
const tableColumns = computed(() => [
   {
      key: '__selection',
      settingsHidden: true,
      label: 'Выбор и настройка',
      locked: true,
      headerClass: 'warehouse-register__selection',
      cellClass: 'warehouse-register__selection',
   },
   ...props.columns.map((column) => ({
      ...column,
      headerClass: [
         column.headerClass,
         column.sortable ? 'warehouse-register__column--sortable' : '',
      ]
         .filter(Boolean)
         .join(' '),
   })),
]);
const allSelected = computed(
   () =>
      !!props.rows.length &&
      props.rows.every((row) => props.selected?.includes(props.rowKey(row)))
);
function toggleRow(row: T) {
   const key = props.rowKey(row);
   emit(
      'update:selected',
      props.selected?.includes(key)
         ? props.selected.filter((value) => value !== key)
         : [...(props.selected ?? []), key]
   );
}
const menuId = useId();
const rowMenu = useTemplateRef<HTMLElement>('rowMenu');
const activeRow = shallowRef<T | null>(null);
const menuOpen = shallowRef(false);
const menuPosition = shallowRef({ left: '0px', top: '0px' });
let menuAnchor: HTMLElement | null = null;
let menuCollapse: Collapse | undefined;
function closeMenu() {
   menuOpen.value = false;
   menuCollapse?.hide();
}
async function toggleMenu(row: T, event: MouseEvent) {
   const anchor = event.currentTarget as HTMLElement;
   if (menuOpen.value && menuAnchor === anchor) {
      closeMenu();
      return;
   }
   activeRow.value = row;
   menuAnchor = anchor;
   const rect = anchor.getBoundingClientRect();
   menuPosition.value = {
      left: `${Math.max(8, Math.min(rect.left, window.innerWidth - 248))}px`,
      top: `${Math.max(8, Math.min(rect.bottom + 5, window.innerHeight - 130))}px`,
   };
   menuOpen.value = true;
   await nextTick();
   menuCollapse?.show();
   rowMenu.value
      ?.querySelector<HTMLElement>('[data-warehouse-menu-action]')
      ?.focus();
}
function menuScroll(event: Event) {
   if (!rowMenu.value?.contains(event.target as Node)) closeMenu();
}
function outsideMenu(event: Event) {
   if (
      !rowMenu.value?.contains(event.target as Node) &&
      !menuAnchor?.contains(event.target as Node)
   )
      closeMenu();
}
function menuKey(event: KeyboardEvent) {
   if (event.key === 'Escape' && menuOpen.value) {
      event.preventDefault();
      closeMenu();
      menuAnchor?.focus();
   }
}
function toggleMenuSelection() {
   if (activeRow.value) toggleRow(activeRow.value);
   closeMenu();
   menuAnchor?.focus();
}
watch(() => props.rows, closeMenu);
watch(
   () => props.disabled,
   (value) => {
      if (value) closeMenu();
   }
);
onMounted(() => {
   menuCollapse = new Collapse(rowMenu.value!);
   document.addEventListener('pointerdown', outsideMenu);
   document.addEventListener('focusin', outsideMenu);
   document.addEventListener('keydown', menuKey);
   window.addEventListener('resize', closeMenu);
   window.addEventListener('scroll', menuScroll, true);
});
onBeforeUnmount(() => {
   menuCollapse?.destroy();
   document.removeEventListener('pointerdown', outsideMenu);
   document.removeEventListener('focusin', outsideMenu);
   document.removeEventListener('keydown', menuKey);
   window.removeEventListener('resize', closeMenu);
   window.removeEventListener('scroll', menuScroll, true);
});
const cellValue = (row: T, key: string) => Reflect.get(row, key) ?? '—';
const auth = useAuthStore();
const settingsOpen = shallowRef(false);
const storageKey = computed(
   () =>
      `warehouse:${props.tableKey}:${auth.user?.id ?? 'guest'}:${auth.tenantId ?? 'no-tenant'}`
);
watch(storageKey, () => {
   settingsOpen.value = false;
});
</script>

<template>
   <div class="warehouse-register__scroll">
      <DataTable
         v-model:settings-open="settingsOpen"
         :rows="rows"
         :loading="loading"
         :columns="tableColumns"
         :row-key="rowKey"
         :sort-field="sortField"
         :sort-direction="sortDirection"
         @sort="!disabled && emit('sort', $event)"
         :storage-key="storageKey"
         :shared-key="`warehouse:${tableKey}`"
         :settings-title="`Настройка списка «${label}»`"
         :table-label="label"
         table-class="warehouse-register__table"
         :empty="!loading && !rows.length && !!$slots.empty"
      >
         <template v-if="views" #toolbar="{ columns, applyColumns }">
            <SavedListViews
               :resource="views.resource"
               :columns="columns"
               :apply-columns="applyColumns"
               :capture-query="views.capture"
               :apply-query="views.apply"
            />
         </template>
         <template #header-__selection>
            <div class="warehouse-register__selection-tools" @click.stop>
               <input
                  v-if="selected !== undefined"
                  type="checkbox"
                  aria-label="Выбрать все строки на странице"
                  :checked="allSelected"
                  :indeterminate="!!selected.length && !allSelected"
                  :disabled="disabled || !rows.length"
                  @change="
                     emit(
                        'update:selected',
                        allSelected ? [] : rows.map(rowKey)
                     )
                  "
               />
               <button
                  class="button warehouse-register__settings"
                  type="button"
                  aria-label="Настроить таблицу"
                  @click="settingsOpen = true"
               >
                  <i
                     class="icon icon-settings-preferences"
                     aria-hidden="true"
                  ></i>
               </button>
            </div>
         </template>
         <template #cell-__selection="{ row }">
            <div class="warehouse-register__row-controls">
               <input
                  v-if="selected !== undefined"
                  data-warehouse-row
                  type="checkbox"
                  :aria-label="`Выбрать строку ${rowKey(row)}`"
                  :checked="selected.includes(rowKey(row))"
                  :disabled="disabled"
                  @change="toggleRow(row)"
               />
               <button
                  v-if="selected !== undefined || rowLink"
                  class="button warehouse-register__row-more"
                  type="button"
                  :aria-label="`Действия со строкой ${rowKey(row)}`"
                  :aria-expanded="
                     menuOpen &&
                     activeRow !== null &&
                     rowKey(activeRow) === rowKey(row)
                  "
                  :aria-controls="menuId"
                  :disabled="disabled"
                  @click="toggleMenu(row, $event)"
               >
                  <span
                     class="icon icon-vertical-dots"
                     aria-hidden="true"
                  ></span>
               </button>
            </div>
         </template>
         <template
            v-for="definition in columns"
            :key="`header-${definition.key}`"
            #[`header-${definition.key}`]="{ column }"
         >
            <button
               v-if="column.sortable"
               class="button warehouse-register__sort"
               type="button"
               :aria-disabled="disabled"
               :aria-label="`Сортировать: ${column.label}`"
            >
               <span>{{ column.label }}</span><span
                  class="pi warehouse-register__sort-icon"
                  :class="
                     sortField !== column.key
                        ? 'pi-sort-alt'
                        : sortDirection === 'desc'
                          ? 'pi-arrow-down'
                          : 'pi-arrow-up'
                  "
                  aria-hidden="true"
               ></span>
            </button>
            <template v-else>{{ column.label }}</template>
         </template>
         <template
            v-for="column in columns"
            :key="column.key"
            #[`cell-${column.key}`]="{ row }"
            ><slot :name="`cell-${column.key}`" :row="row">{{
               cellValue(row, column.key)
            }}</slot></template
         >
         <template #empty><slot name="empty" /></template>
      </DataTable>
   </div>
   <Teleport to="body">
      <div
         :id="menuId"
         ref="rowMenu"
         class="warehouse-register__row-menu"
         :style="menuPosition"
         data-warehouse-row-menu
         hidden
         inert
      >
         <div v-if="activeRow" class="warehouse-register__row-menu-body">
            <RouterLink
               v-if="rowLink"
               data-warehouse-menu-action
               class="warehouse-register__row-menu-item"
               :to="rowLink(activeRow)"
               @click="closeMenu"
               >Открыть</RouterLink
            >
            <button
               v-if="selected !== undefined"
               data-warehouse-menu-action
               class="button warehouse-register__row-menu-item"
               type="button"
               :disabled="disabled"
               @click="toggleMenuSelection"
            >
               <span>{{
                  selected.includes(rowKey(activeRow))
                     ? 'Снять выделение'
                     : 'Выбрать строку'
               }}</span>
            </button>
         </div>
      </div>
   </Teleport>
</template>
