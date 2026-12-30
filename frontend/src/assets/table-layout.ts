import { computed, ref, shallowRef, type Ref } from 'vue';

export type TableSortDirection = 'asc' | 'desc';
export type TableRowKey = string | number;

export interface TableLayoutOptions<
   TRow,
   TSortField extends string,
   TKey extends TableRowKey,
> {
   /** Текущая страница данных. Источник данных принадлежит вызывающему модулю. */
   rows: Ref<TRow[]>;
   /** Общее количество записей, полученное от источника данных. */
   total: Ref<number>;
   /** Возвращает стабильный уникальный ключ строки. */
   getRowKey: (row: TRow) => TKey;
   /** Начальный размер страницы. */
   defaultPageSize: number;
   /** Допустимые размеры страницы. */
   pageSizeOptions: readonly number[];
   /** Начальное поле сортировки. */
   defaultSortField: TSortField;
   /** Направление сортировки по умолчанию для каждого поля. */
   defaultSortDirections: Readonly<Record<TSortField, TableSortDirection>>;
}

/**
 * Универсальное состояние табличного представления.
 *
 * Отвечает только за сортировку, пагинацию и выбор строк.
 * Не знает об API, маршрутах, фильтрах, конкретной модели данных
 * и компонентах интерфейса — эти обязанности остаются у вызывающего модуля.
 */
export function useTableLayout<
   TRow,
   TSortField extends string,
   TKey extends TableRowKey = string,
>(options: TableLayoutOptions<TRow, TSortField, TKey>) {
   const pageSize = ref(normalizePageSize(options.defaultPageSize, options.pageSizeOptions));
   const offset = ref(0);
   const sortField = ref<TSortField>(options.defaultSortField);
   const sortDirection = ref<TableSortDirection>(
      options.defaultSortDirections[options.defaultSortField]
   );
   const selectedKeys = shallowRef<TKey[]>([]);

   const pageNumber = computed(
      () => Math.floor(offset.value / pageSize.value) + 1
   );
   const pageCount = computed(() =>
      Math.max(1, Math.ceil(options.total.value / pageSize.value))
   );
   const allPageSelected = computed(
      () =>
         options.rows.value.length > 0 &&
         options.rows.value.every((row) =>
            selectedKeys.value.includes(options.getRowKey(row))
         )
   );

   function isDefaultSort() {
      return (
         sortField.value === options.defaultSortField &&
         sortDirection.value ===
            options.defaultSortDirections[options.defaultSortField]
      );
   }

   /** Переключает направление активного поля или включает новое поле. */
   function toggleSort(field: TSortField) {
      const nextDirection =
         sortField.value === field
            ? sortDirection.value === 'asc'
               ? 'desc'
               : 'asc'
            : options.defaultSortDirections[field];

      if (sortField.value === field && sortDirection.value === nextDirection) {
         return false;
      }

      sortField.value = field;
      sortDirection.value = nextDirection;
      offset.value = 0;
      return true;
   }

   /** Устанавливает поле сортировки в его стандартном направлении. */
   function applySortPreset(field: TSortField) {
      const nextDirection = options.defaultSortDirections[field];
      if (
         sortField.value === field &&
         sortDirection.value === nextDirection
      ) {
         return false;
      }

      sortField.value = field;
      sortDirection.value = nextDirection;
      offset.value = 0;
      return true;
   }

   function ariaSort(field: TSortField): 'none' | 'ascending' | 'descending' {
      if (sortField.value !== field) return 'none';
      return sortDirection.value === 'asc' ? 'ascending' : 'descending';
   }

   function setPageSize(value: number) {
      if (!options.pageSizeOptions.includes(value) || value === pageSize.value) {
         return false;
      }

      pageSize.value = value;
      offset.value = 0;
      return true;
   }

   function previousPage() {
      const nextOffset = Math.max(0, offset.value - pageSize.value);
      if (nextOffset === offset.value) return false;
      offset.value = nextOffset;
      return true;
   }

   function nextPage() {
      if (offset.value + pageSize.value >= options.total.value) return false;
      offset.value += pageSize.value;
      return true;
   }

   function togglePageSelection() {
      selectedKeys.value = allPageSelected.value
         ? []
         : options.rows.value.map(options.getRowKey);
   }

   function clearSelection() {
      selectedKeys.value = [];
   }

   function isSelected(key: TKey) {
      return selectedKeys.value.includes(key);
   }

   return {
      pageSize,
      pageSizeOptions: options.pageSizeOptions,
      offset,
      pageNumber,
      pageCount,
      sortField,
      sortDirection,
      selectedKeys,
      allPageSelected,
      isDefaultSort,
      toggleSort,
      applySortPreset,
      ariaSort,
      setPageSize,
      previousPage,
      nextPage,
      togglePageSelection,
      clearSelection,
      isSelected,
   };
}

function normalizePageSize(value: number, allowedValues: readonly number[]) {
   if (allowedValues.includes(value)) return value;
   return allowedValues[0] ?? Math.max(1, value);
}
