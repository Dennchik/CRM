<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api, extractApiError } from '@/core/api';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import type { Warehouse, WarehouseProduct } from '@/modules/warehouse/types';

const props = defineProps<{ entityType: 'warehouse' | 'product' }>();
const route = useRoute();
const router = useRouter();
const id = computed(() => route.params.id as string);
const isWarehouse = computed(() => props.entityType === 'warehouse');
const endpoint = computed(() => isWarehouse.value ? '/warehouse/warehouses' : '/warehouse/products');
const entity = ref<Warehouse | WarehouseProduct | null>(null);
const loading = ref(false);
const error = ref('');
const form = reactive({ code: '', sku: '', name: '', address: '', unit: 'шт.', barcode: '', description: '' });
const archivedAt = ref<string | null>(null);

async function load() {
   loading.value = true;
   error.value = '';
   try {
      const { data } = await api.get<Warehouse | WarehouseProduct>(`${endpoint.value}/${id.value}`);
      entity.value = data;
      form.name = data.name;
      form.description = data.description ?? '';
      archivedAt.value = data.archived_at;
      if (isWarehouse.value) {
         const warehouse = data as Warehouse;
         form.code = warehouse.code;
         form.address = warehouse.address ?? '';
      } else {
         const product = data as WarehouseProduct;
         form.sku = product.sku;
         form.unit = product.unit;
         form.barcode = product.barcode ?? '';
      }
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

async function save() {
   loading.value = true;
   error.value = '';
   const payload = isWarehouse.value
      ? { code: form.code, name: form.name, address: form.address || null, description: form.description || null }
      : { sku: form.sku, name: form.name, unit: form.unit, barcode: form.barcode || null, description: form.description || null };
   try {
      await api.patch(`${endpoint.value}/${id.value}`, payload);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

async function remove() {
   if (!window.confirm('Физически удалить объект? История межпродуктовых связей будет сохранена согласно политике.')) return;
   try {
      await api.delete(`${endpoint.value}/${id.value}`);
      await router.push({ name: isWarehouse.value ? 'warehouse-warehouses' : 'warehouse-products' });
   } catch (e) {
      error.value = extractApiError(e);
   }
}

watch([id, endpoint], () => { void load(); }, { immediate: true });
</script>

<template>
   <section class="warehouse-form">
      <header class="warehouse-form__header">
         <div>
            <p class="warehouse-form__eyebrow">Crystal · WMS</p>
            <h1>{{ isWarehouse ? 'Карточка склада' : 'Карточка товара' }}</h1>
         </div>
         <button class="button button--primary" type="button" @click="router.push({ name: isWarehouse ? 'warehouse-warehouses' : 'warehouse-products' })">К списку</button>
      </header>
      <p v-if="error" class="warehouse-form__error" role="alert">{{ error }}</p>
      <form v-if="entity" class="warehouse-form__body" @submit.prevent="save">
         <label v-if="isWarehouse">Код склада<input v-model="form.code" required maxlength="40" /></label>
         <label v-else>Артикул<input v-model="form.sku" required maxlength="64" /></label>
         <label>Наименование<input v-model="form.name" required maxlength="200" /></label>
         <label v-if="isWarehouse">Адрес<input v-model="form.address" maxlength="500" /></label>
         <label v-else>Единица измерения<input v-model="form.unit" required maxlength="24" /></label>
         <label v-if="!isWarehouse">Штрихкод<input v-model="form.barcode" maxlength="128" /></label>
         <label class="warehouse-form__wide">Описание<textarea v-model="form.description" rows="3" maxlength="4000" /></label>
         <div class="warehouse-form__actions">
            <button class="button button--primary" type="submit" :disabled="loading">Сохранить</button>
            <ArchiveRestoreAction v-model:archived-at="archivedAt" :endpoint="endpoint" :entity-id="id" :entity-name="isWarehouse ? 'склад' : 'товар'" />
            <button class="button button--primary" type="button" @click="remove">Удалить</button>
         </div>
      </form>
      <p v-else-if="loading" role="status">Загрузка…</p>
      <RelationshipPanel
         v-if="entity"
         product-code="warehouse"
         :entity-type="entityType"
         :entity-id="id"
         :is-archived="archivedAt !== null"
      />
   </section>
</template>

<style scoped>
.warehouse-form { display: grid; gap: 1rem; }
.warehouse-form__header { display: flex; justify-content: space-between; align-items: center; gap: 1rem; }
.warehouse-form__header h1 { margin: 0; font-size: 1.5rem; }
.warehouse-form__eyebrow { margin: 0 0 .25rem; color: var(--text-color-secondary); font-size: .78rem; text-transform: uppercase; letter-spacing: .08em; }
.warehouse-form__body { display: grid; grid-template-columns: repeat(auto-fit,minmax(15rem,1fr)); gap: .85rem; padding: 1rem; border: 1px solid var(--surface-border); border-radius: .75rem; }
.warehouse-form__body label { display: grid; gap: .35rem; color: var(--text-color-secondary); font-size: .85rem; }
.warehouse-form__body input,.warehouse-form__body textarea { min-height: 2.5rem; padding: .55rem .7rem; border: 1px solid var(--surface-border); border-radius: .45rem; background: var(--surface-card); color: var(--text-color); font: inherit; }
.warehouse-form__wide,.warehouse-form__actions { grid-column: 1 / -1; }
.warehouse-form__actions { display: flex; flex-wrap: wrap; gap: .6rem; }
.warehouse-form__error { color: var(--red-500); }
</style>
