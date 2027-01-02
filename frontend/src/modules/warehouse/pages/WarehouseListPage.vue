<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from 'vue';
import { useRouter } from 'vue-router';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import { useTableLayout } from '@/assets/table-layout';
import type { ListViewBinding } from '@/components/list-views';
import { WAREHOUSE_PAGE_SIZES } from '../composables/useStockQuery';
import { catalogColumns } from '../warehouseColumns';
import WarehouseTable from '../components/WarehouseTable.vue';
import WarehousePagination from '../components/WarehousePagination.vue';
import type { Warehouse, WarehouseProduct, WarehouseList } from '../types';
import '@/scss/components/warehouse-register.scss';

const props = defineProps<{ entityType: 'warehouse' | 'product' }>();
const auth = useAuthStore();
const router = useRouter();
const items = ref<(Warehouse | WarehouseProduct)[]>([]);
const search = shallowRef('');
const searchInput = shallowRef('');
const includeArchived = shallowRef(false);
const loading = shallowRef(false);
const saving = shallowRef(false);
const error = shallowRef('');
const total = shallowRef(0);
let request: AbortController | undefined;
let alive = true;
const isWarehouse = () => props.entityType === 'warehouse';
const endpoint = () =>
   isWarehouse() ? '/warehouse/warehouses' : '/warehouse/products';
const title = () => (isWarehouse() ? 'Склады' : 'Каталог товаров');
const layout = useTableLayout({
   rows: items,
   total,
   getRowKey: (item) => item.id,
   defaultPageSize: 10,
   pageSizeOptions: WAREHOUSE_PAGE_SIZES,
   defaultSortField: 'name',
   defaultSortDirections: {
      name: 'asc',
      code: 'asc',
      detail: 'asc',
      state: 'asc',
   },
});
const {
   pageSize,
   offset,
   pageNumber: page,
   selectedKeys: selected,
   sortField,
   sortDirection,
} = layout;
const columns = computed(() => catalogColumns(props.entityType));
const formatDate = (value: string) => new Date(value).toLocaleString('ru-RU');
function sort(field: string) {
   if (
      !loading.value &&
      layout.toggleSort(field as 'name' | 'code' | 'detail' | 'state')
   )
      void load();
}
function create() {
   void router.push({
      name: isWarehouse() ? 'warehouse-create' : 'warehouse-product-create',
   });
}
async function load() {
   request?.abort();
   layout.clearSelection();
   const pending = new AbortController();
   request = pending;
   const tenantId = auth.tenantId;
   if (!tenantId) {
      items.value = [];
      total.value = 0;
      loading.value = false;
      return;
   }
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<
         WarehouseList<Warehouse | WarehouseProduct>
      >(endpoint(), {
         params: {
            limit: pageSize.value,
            offset: offset.value,
            search: search.value || undefined,
            include_archived: includeArchived.value,
            sort_by:
               sortField.value === 'code'
                  ? isWarehouse()
                     ? 'code'
                     : 'sku'
                  : sortField.value === 'detail'
                    ? isWarehouse()
                       ? 'address'
                       : 'unit'
                    : sortField.value === 'state'
                      ? 'archived_at'
                      : 'name',
            order: sortDirection.value,
         },
         signal: pending.signal,
         headers: { 'X-Tenant-ID': tenantId },
      });
      if (pending.signal.aborted) return;
      items.value = data.items;
      total.value = data.total;
   } catch (e) {
      if (!pending.signal.aborted) error.value = extractApiError(e);
   } finally {
      if (request === pending) loading.value = false;
   }
}

async function toggleArchive(item: Warehouse | WarehouseProduct) {
   if (saving.value || !auth.tenantId) return;
   const tenantId = auth.tenantId;
   saving.value = true;
   const path = isWarehouse() ? 'warehouses' : 'products';
   try {
      await api.post(
         `/warehouse/${path}/${item.id}/${item.archived_at ? 'restore' : 'archive'}`,
         null,
         { headers: { 'X-Tenant-ID': tenantId } }
      );
      if (alive && auth.tenantId === tenantId) await load();
   } catch (e) {
      if (auth.tenantId === tenantId) error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

watch(
   () => [props.entityType, auth.tenantId],
   () => {
      items.value = [];
      total.value = 0;
      offset.value = 0;
      void load();
   },
   { immediate: true, flush: 'sync' }
);
function searchItems() {
   search.value = searchInput.value.trim();
   offset.value = 0;
   void load();
}
function turnPage(delta: number) {
   if (loading.value) return;
   if (delta > 0 ? layout.nextPage() : layout.previousPage()) void load();
}
function setPageSize(value: number) {
   if (!loading.value && layout.setPageSize(value)) void load();
}
const views = computed<ListViewBinding>(() => ({
   resource: isWarehouse() ? 'warehouse-warehouses' : 'warehouse-products',
   capture: () => ({
      search: search.value,
      archived: includeArchived.value ? 'true' : undefined,
      sort: sortField.value,
      dir: sortDirection.value,
      size: String(pageSize.value),
   }),
   apply: async (values) => {
      search.value = searchInput.value = values.search ?? '';
      includeArchived.value = values.archived === 'true';
      sortField.value = ['name', 'code', 'detail', 'state'].includes(
         values.sort ?? ''
      )
         ? (values.sort as typeof sortField.value)
         : 'name';
      sortDirection.value = values.dir === 'desc' ? 'desc' : 'asc';
      layout.setPageSize(Number(values.size ?? 10));
      offset.value = 0;
      await load();
   },
}));
onBeforeUnmount(() => {
   alive = false;
   request?.abort();
});
</script>
<template>
   <section class="warehouse-register" :aria-busy="loading || saving">
      <header class="warehouse-register__header">
         <h1 class="warehouse-register__title">{{ title() }}</h1>
         <button
            class="button button--primary warehouse-register__create"
            type="button"
            @click="create"
         >
            <span aria-hidden="true">＋</span><span>Создать</span>
         </button>
         <form
            class="warehouse-register__search"
            role="search"
            @submit.prevent="searchItems"
         >
            <input
               v-model="searchInput"
               type="search"
               maxlength="200"
               aria-label="Поиск по коду и названию"
               placeholder="Поиск по коду и названию"
            /><button
               class="button warehouse-register__search-button"
               type="submit"
               aria-label="Найти"
            >
               <span aria-hidden="true">⌕</span>
            </button>
         </form>
      </header>
      <div class="warehouse-register__panel">
         <div class="warehouse-register__toolbar">
            <label class="warehouse-register__archive"
               ><input
                  v-model="includeArchived"
                  type="checkbox"
                  @change="searchItems"
               />Показывать архивные</label
            ><button
               class="button warehouse-register__refresh"
               type="button"
               :disabled="loading"
               @click="load"
            >
               <span>Обновить</span>
            </button>
         </div>
         <p v-if="error" class="warehouse-register__error" role="alert">
            {{ error }}
         </p>
         <WarehouseTable
            :views="views"
            :loading="loading"
            :row-link="
               (row) => ({
                  name: isWarehouse()
                     ? 'warehouse-edit'
                     : 'warehouse-product-edit',
                  params: { id: row.id },
               })
            "
            v-model:selected="selected"
            :sort-field="sortField"
            :sort-direction="sortDirection"
            :disabled="loading || saving"
            @sort="sort"
            :rows="items"
            :columns="columns"
            :row-key="(item) => item.id"
            :table-key="entityType"
            :label="title()"
         >
            <template #cell-created_at="{ row }">{{
               formatDate(row.created_at)
            }}</template>
            <template #cell-updated_at="{ row }">{{
               formatDate(row.updated_at)
            }}</template>
            <template #cell-code="{ row }">{{
               'code' in row ? row.code : row.sku
            }}</template>
            <template #cell-name="{ row }"
               ><RouterLink
                  :to="{
                     name: isWarehouse()
                        ? 'warehouse-edit'
                        : 'warehouse-product-edit',
                     params: { id: row.id },
                  }"
                  >{{ row.name }}</RouterLink
               ></template
            >
            <template #cell-detail="{ row }">{{
               'unit' in row ? row.unit : row.address || '—'
            }}</template>
            <template #cell-state="{ row }">{{
               row.archived_at ? 'В архиве' : 'Активен'
            }}</template>
            <template #cell-actions="{ row }"
               ><button
                  class="button warehouse-register__text-button"
                  type="button"
                  :disabled="saving"
                  @click="toggleArchive(row)"
               >
                  <span>{{
                     row.archived_at ? 'Восстановить' : 'В архив'
                  }}</span>
               </button></template
            >
            <template #empty>
               <div class="warehouse-register__empty" role="status">
                  <h2>
                     {{
                        loading
                           ? 'Загрузка…'
                           : error
                             ? 'Не удалось загрузить список'
                             : search
                               ? 'Ничего не найдено'
                               : isWarehouse()
                                 ? 'Добавьте первый склад'
                                 : 'Добавьте первый товар'
                     }}
                  </h2>
                  <p>
                     {{
                        search
                           ? 'Попробуйте другое название или код.'
                           : isWarehouse()
                             ? 'Создайте склад, чтобы оформлять поступления и учитывать остатки товаров.'
                             : 'Сохраните название, артикул и единицу измерения. Затем товар можно добавлять в складские документы.'
                     }}
                  </p>
                  <button
                     v-if="!loading && !error && !search"
                     class="button warehouse-register__text-button"
                     type="button"
                     @click="create"
                  >
                     <span>{{
                        isWarehouse() ? 'Создать склад' : 'Создать товар'
                     }}</span>
                  </button>
               </div>
            </template>
         </WarehouseTable>
         <WarehousePagination
            :selected-count="selected.length"
            :row-count="items.length"
            :page="page"
            :page-size="pageSize"
            :total="total"
            :has-more="offset + items.length < total"
            :loading="loading"
            @previous="turnPage(-1)"
            @next="turnPage(1)"
            @size="setPageSize"
         />
      </div>
   </section>
</template>
