<script setup lang="ts">
import { ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { api, extractApiError } from '@/core/api';
import type { Warehouse, WarehouseProduct, WarehouseList } from '@/modules/warehouse/types';

const props = defineProps<{ entityType: 'warehouse' | 'product' }>();
const router = useRouter();
const items = ref<(Warehouse | WarehouseProduct)[]>([]);
const search = ref('');
const includeArchived = ref(false);
const loading = ref(false);
const error = ref('');
const total = ref(0);
const form = ref({ code: '', name: '', address: '', sku: '', unit: 'шт.', barcode: '', description: '' });

const isWarehouse = () => props.entityType === 'warehouse';
const endpoint = () => isWarehouse() ? '/warehouse/warehouses' : '/warehouse/products';
const title = () => isWarehouse() ? 'Склады' : 'Каталог товаров';

async function load() {
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<WarehouseList<Warehouse | WarehouseProduct>>(endpoint(), {
         params: { limit: 100, offset: 0, search: search.value || undefined, include_archived: includeArchived.value, sort_by: 'name', order: 'asc' },
      });
      items.value = data.items;
      total.value = data.total;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

async function create() {
   loading.value = true;
   error.value = '';
   const payload = isWarehouse()
      ? { code: form.value.code.trim(), name: form.value.name.trim(), address: form.value.address || null, description: form.value.description || null }
      : { sku: form.value.sku.trim(), name: form.value.name.trim(), unit: form.value.unit.trim(), barcode: form.value.barcode || null, description: form.value.description || null };
   try {
      const { data } = await api.post(endpoint(), payload);
      await router.push({ name: isWarehouse() ? 'warehouse-edit' : 'warehouse-product-edit', params: { id: data.id } });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

function open(item: Warehouse | WarehouseProduct) {
   void router.push({ name: isWarehouse() ? 'warehouse-edit' : 'warehouse-product-edit', params: { id: item.id } });
}

async function toggleArchive(item: Warehouse | WarehouseProduct) {
   const path = isWarehouse() ? 'warehouses' : 'products';
   try {
      await api.post(`/warehouse/${path}/${item.id}/${item.archived_at ? 'restore' : 'archive'}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}

watch(() => props.entityType, () => { void load(); }, { immediate: true });
</script>

<template>
   <section class="warehouse-page">
      <header class="warehouse-page__header">
         <div>
            <p class="warehouse-page__eyebrow">Crystal · WMS</p>
            <h1 class="warehouse-page__title">{{ title() }}</h1>
            <p class="warehouse-page__description">
               {{ isWarehouse() ? 'Управление складскими площадками организации.' : 'Единый справочник номенклатуры для складских операций.' }}
            </p>
         </div>
         <nav class="warehouse-page__switch" aria-label="Разделы WMS">
            <RouterLink :to="{ name: 'warehouse-warehouses' }">Склады</RouterLink>
            <RouterLink :to="{ name: 'warehouse-products' }">Товары</RouterLink>
         </nav>
      </header>

      <form class="warehouse-page__create" @submit.prevent="create">
         <h2>{{ isWarehouse() ? 'Новый склад' : 'Новый товар' }}</h2>
         <div class="warehouse-page__fields">
            <label v-if="isWarehouse()">Код склада<input v-model="form.code" required maxlength="40" /></label>
            <label v-else>Артикул<input v-model="form.sku" required maxlength="64" /></label>
            <label>Наименование<input v-model="form.name" required maxlength="200" /></label>
            <label v-if="isWarehouse()">Адрес<input v-model="form.address" maxlength="500" /></label>
            <label v-else>Единица измерения<input v-model="form.unit" required maxlength="24" /></label>
            <label v-if="!isWarehouse()">Штрихкод<input v-model="form.barcode" maxlength="128" /></label>
            <label class="warehouse-page__wide">Описание<textarea v-model="form.description" rows="2" maxlength="4000" /></label>
         </div>
         <button class="button button--primary" type="submit" :disabled="loading || !form.name.trim()">
            Создать {{ isWarehouse() ? 'склад' : 'товар' }}
         </button>
      </form>

      <div class="warehouse-page__toolbar">
         <input v-model="search" aria-label="Поиск" placeholder="Поиск по коду и названию" @keydown.enter.prevent="load" />
         <button class="button button--primary" type="button" @click="load">Найти</button>
         <button class="button button--primary" type="button" @click="includeArchived = !includeArchived; load()">
            {{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}
         </button>
         <span>{{ total }} записей</span>
      </div>

      <p v-if="error" class="warehouse-page__error" role="alert">{{ error }}</p>
      <div class="workspace__table-scroll">
         <table class="warehouse-page__table">
            <thead>
               <tr>
                  <th>{{ isWarehouse() ? 'Код' : 'Артикул' }}</th>
                  <th>Наименование</th>
                  <th>{{ isWarehouse() ? 'Адрес' : 'Ед. изм.' }}</th>
                  <th>Состояние</th>
                  <th>Действия</th>
               </tr>
            </thead>
            <tbody>
               <tr v-for="item in items" :key="item.id">
                  <td>{{ isWarehouse() ? (item as Warehouse).code : (item as WarehouseProduct).sku }}</td>
                  <td><button class="warehouse-page__link" type="button" @click="open(item)">{{ item.name }}</button></td>
                  <td>{{ isWarehouse() ? ((item as Warehouse).address || '—') : (item as WarehouseProduct).unit }}</td>
                  <td>{{ item.archived_at ? 'В архиве' : 'Активен' }}</td>
                  <td><button class="button button--primary" type="button" @click="toggleArchive(item)">{{ item.archived_at ? 'Восстановить' : 'В архив' }}</button></td>
               </tr>
               <tr v-if="!loading && !items.length"><td colspan="5" class="warehouse-page__empty">Записей пока нет.</td></tr>
            </tbody>
         </table>
      </div>
      <p v-if="loading" role="status">Загрузка…</p>
   </section>
</template>

<style scoped>
.warehouse-page { display: grid; gap: 1.25rem; }
.warehouse-page__header { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; flex-wrap: wrap; }
.warehouse-page__eyebrow { margin: 0 0 .3rem; color: var(--text-color-secondary); font-size: .78rem; letter-spacing: .08em; text-transform: uppercase; }
.warehouse-page__title { margin: 0; font-size: 1.6rem; }
.warehouse-page__description { margin: .4rem 0 0; color: var(--text-color-secondary); }
.warehouse-page__switch { display: flex; gap: .4rem; }
.warehouse-page__switch a { padding: .55rem .85rem; border: 1px solid var(--surface-border); border-radius: .5rem; color: inherit; text-decoration: none; }
.warehouse-page__switch a.router-link-active { background: var(--surface-ground); border-color: var(--primary-color); }
.warehouse-page__create { display: grid; gap: .85rem; padding: 1rem; border: 1px solid var(--surface-border); border-radius: .75rem; background: var(--surface-card); }
.warehouse-page__create h2 { margin: 0; font-size: 1rem; }
.warehouse-page__fields { display: grid; grid-template-columns: repeat(auto-fit,minmax(13rem,1fr)); gap: .75rem; }
.warehouse-page__fields label { display: grid; gap: .35rem; font-size: .85rem; color: var(--text-color-secondary); }
.warehouse-page__fields input,.warehouse-page__fields textarea,.warehouse-page__toolbar input { width: 100%; min-height: 2.5rem; padding: .55rem .7rem; border: 1px solid var(--surface-border); border-radius: .45rem; background: var(--surface-card); color: var(--text-color); font: inherit; }
.warehouse-page__wide { grid-column: 1 / -1; }
.warehouse-page__toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: .6rem; }
.warehouse-page__toolbar input { flex: 1 1 16rem; }
.warehouse-page__toolbar span { margin-left: auto; color: var(--text-color-secondary); font-size: .85rem; }
.warehouse-page__table { width: 100%; border-collapse: collapse; }
.warehouse-page__table th,.warehouse-page__table td { padding: .8rem; border-bottom: 1px solid var(--surface-border); text-align: left; }
.warehouse-page__table th { color: var(--text-color-secondary); font-size: .8rem; font-weight: 600; }
.warehouse-page__link { padding: 0; border: 0; background: none; color: var(--primary-color); font: inherit; font-weight: 600; cursor: pointer; }
.warehouse-page__empty { padding: 2rem; color: var(--text-color-secondary); text-align: center; }
.warehouse-page__error { color: var(--red-500); }
@media (max-width: 640px) { .warehouse-page__toolbar { align-items: stretch; } .warehouse-page__toolbar span { width: 100%; margin-left: 0; } }
</style>
