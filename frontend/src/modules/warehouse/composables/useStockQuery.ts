import { onScopeDispose, shallowRef, watch } from 'vue';

import { useTableLayout } from '@/assets/table-layout';
import { api, extractApiError } from '@/core/api';
import type { WarehouseList } from '@/modules/warehouse/types';
import { useAuthStore } from '@/stores/auth';

interface StockQuery {
   resource: 'balances' | 'movements' | 'documents';
   params: Record<string, string | undefined>;
   enabled?: boolean;
}

export const WAREHOUSE_PAGE_SIZES = [5, 10, 20, 50, 100] as const;

// Владеет только чтением и страницами: смена организации сразу убирает прежние данные.
export function useStockQuery<T extends object>(query: () => StockQuery) {
   const auth = useAuthStore();
   const items = shallowRef<T[]>([]);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const total = shallowRef<number | null>(null);
   const paginationTotal = shallowRef(0);
   const layout = useTableLayout({
      rows: items,
      total: paginationTotal,
      getRowKey: (row: T) =>
         'id' in row
            ? String(row.id)
            : `${Reflect.get(row, 'warehouse_id')}:${Reflect.get(row, 'product_id')}`,
      defaultPageSize: 10,
      pageSizeOptions: WAREHOUSE_PAGE_SIZES,
      defaultSortField: 'default',
      defaultSortDirections: Object.fromEntries(
         [
            'default',
            'name',
            'status',
            'date',
            'warehouse',
            'lines',
            'comment',
            'product',
            'warehouse_name',
            'unit',
            'on_hand',
            'reserved',
            'available',
            'quantity',
         ].map((key) => [key, 'asc' as const])
      ),
   });
   const { offset, pageSize, pageNumber: page } = layout;
   const hasMore = shallowRef(false);
   let controller: AbortController | undefined;
   let restoringView = false;

   function captureView() {
      return {
         ...query().params,
         sort: layout.sortField.value,
         dir: layout.sortDirection.value,
         size: String(pageSize.value),
      };
   }
   async function applyView(
      values: Record<string, string>,
      restoreFilters: () => void = () => {}
   ) {
      restoringView = true;
      try {
         layout.sortField.value = values.sort ?? 'default';
         layout.sortDirection.value = values.dir === 'desc' ? 'desc' : 'asc';
         layout.setPageSize(Number(values.size ?? 10));
         offset.value = 0;
         restoreFilters();
      } finally {
         restoringView = false;
      }
      await load(0);
   }

   function clear() {
      controller?.abort();
      items.value = [];
      total.value = null;
      paginationTotal.value = 0;
      hasMore.value = false;
      error.value = '';
      loading.value = false;
   }

   async function load(targetOffset = offset.value) {
      controller?.abort();
      error.value = '';
      layout.clearSelection();
      const tenantId = auth.tenantId;
      const target = query();
      if (!tenantId || target.enabled === false) {
         clear();
         return;
      }
      const request = new AbortController();
      controller = request;
      loading.value = true;
      try {
         const { data } = await api.get<WarehouseList<T> | T[]>(
            `/warehouse/${target.resource}`,
            {
               headers: { 'X-Tenant-ID': tenantId },
               signal: request.signal,
               params: {
                  ...target.params,
                  ...(layout.sortField.value === 'default'
                     ? {}
                     : {
                          sort_by: layout.sortField.value,
                          order: layout.sortDirection.value,
                       }),
                  limit:
                     target.resource === 'movements'
                        ? pageSize.value + 1
                        : pageSize.value,
                  offset: targetOffset,
               },
            }
         );
         if (request.signal.aborted) return;
         items.value = Array.isArray(data)
            ? data.slice(0, pageSize.value)
            : data.items;
         total.value = Array.isArray(data) ? null : data.total;
         hasMore.value = Array.isArray(data)
            ? data.length > pageSize.value
            : targetOffset + data.items.length < data.total;
         paginationTotal.value = Array.isArray(data)
            ? targetOffset + items.value.length + (hasMore.value ? 1 : 0)
            : data.total;
         offset.value = targetOffset;
      } catch (failure) {
         if (!request.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (controller === request) loading.value = false;
      }
   }

   function next() {
      if (!loading.value && hasMore.value && layout.nextPage()) void load();
   }

   function previous() {
      if (!loading.value && layout.previousPage()) void load();
   }

   function sort(field: string) {
      if (!loading.value && layout.toggleSort(field)) void load(0);
   }

   function setPageSize(value: number) {
      if (!loading.value && layout.setPageSize(value)) void load(0);
   }

   watch(
      () => [auth.tenantId, query()] as const,
      (value, previous) => {
         if (restoringView) return;
         if (!previous || value[0] !== previous[0]) clear();
         offset.value = 0;
         void load(0);
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(clear);

   return {
      items,
      loading,
      error,
      total,
      page,
      pageSize,
      selected: layout.selectedKeys,
      sortField: layout.sortField,
      sortDirection: layout.sortDirection,
      sort,
      setPageSize,
      hasMore,
      load,
      next,
      previous,
      captureView,
      applyView,
   };
}
