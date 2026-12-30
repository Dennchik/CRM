import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import axios from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { Warehouse, WarehouseProduct } from '../types';

const emptyForm = () => ({
   code: '',
   sku: '',
   name: '',
   address: '',
   unit: 'шт.',
   barcode: '',
   description: '',
});

export function useWarehouseEntity(
   entityType: () => 'warehouse' | 'product',
   entityId: () => string
) {
   const auth = useAuthStore();
   const entity = shallowRef<Warehouse | WarehouseProduct | null>(null);
   const form = ref(emptyForm());
   const baseline = shallowRef(JSON.stringify(form.value));
   const loading = shallowRef(false);
   const saving = shallowRef(false);
   const ready = shallowRef(false);
   const error = shallowRef('');
   const success = shallowRef('');
   const uncertain = shallowRef(false);
   const dirty = computed(() => baseline.value !== JSON.stringify(form.value));
   const endpoint = computed(
      () =>
         `/warehouse/${entityType() === 'warehouse' ? 'warehouses' : 'products'}`
   );
   let request: AbortController | undefined;
   let writeRequest: AbortController | undefined;

   function accept(data: Warehouse | WarehouseProduct) {
      entity.value = data;
      form.value = {
         ...emptyForm(),
         name: data.name,
         description: data.description ?? '',
         ...('code' in data
            ? { code: data.code, address: data.address ?? '' }
            : { sku: data.sku, unit: data.unit, barcode: data.barcode ?? '' }),
      };
      baseline.value = JSON.stringify(form.value);
   }
   async function load() {
      request?.abort();
      writeRequest?.abort();
      entity.value = null;
      form.value = emptyForm();
      baseline.value = JSON.stringify(form.value);
      ready.value = false;
      loading.value = false;
      saving.value = false;
      error.value = '';
      success.value = '';
      uncertain.value = false;
      const tenantId = auth.tenantId;
      if (!tenantId) return;
      if (!entityId()) {
         ready.value = true;
         return;
      }
      const pending = new AbortController();
      request = pending;
      loading.value = true;
      try {
         const { data } = await api.get<Warehouse | WarehouseProduct>(
            `${endpoint.value}/${entityId()}`,
            { signal: pending.signal, headers: { 'X-Tenant-ID': tenantId } }
         );
         if (pending.signal.aborted) return;
         accept(data);
         ready.value = true;
      } catch (failure) {
         if (!pending.signal.aborted) error.value = extractApiError(failure);
      } finally {
         if (request === pending) loading.value = false;
      }
   }
   async function save() {
      if (
         !ready.value ||
         saving.value ||
         loading.value ||
         uncertain.value ||
         !auth.tenantId
      )
         return null;
      const tenantId = auth.tenantId;
      const id = entityId();
      const pending = new AbortController();
      writeRequest = pending;
      saving.value = true;
      error.value = '';
      success.value = '';
      const fields = form.value;
      const common = {
         name: fields.name.trim(),
         description: fields.description.trim() || null,
      };
      const payload =
         entityType() === 'warehouse'
            ? {
                 ...common,
                 code: fields.code.trim(),
                 address: fields.address.trim() || null,
              }
            : {
                 ...common,
                 sku: fields.sku.trim(),
                 unit: fields.unit.trim(),
                 barcode: fields.barcode.trim() || null,
              };
      const config = {
         signal: pending.signal,
         headers: { 'X-Tenant-ID': tenantId },
      };
      try {
         const { data } = id
            ? await api.patch<Warehouse | WarehouseProduct>(
                 `${endpoint.value}/${id}`,
                 payload,
                 config
              )
            : await api.post<Warehouse | WarehouseProduct>(
                 endpoint.value,
                 payload,
                 config
              );
         if (pending.signal.aborted) return null;
         accept(data);
         success.value = 'Изменения сохранены.';
         return data;
      } catch (failure) {
         if (!pending.signal.aborted) {
            error.value = extractApiError(failure);
            const response = axios.isAxiosError(failure)
               ? failure.response
               : undefined;
            uncertain.value = !id && (!response || response.status >= 500);
         }
         return null;
      } finally {
         if (writeRequest === pending) saving.value = false;
      }
   }
   async function change(action: 'archive' | 'restore' | 'delete') {
      if (
         !entity.value ||
         saving.value ||
         loading.value ||
         dirty.value ||
         !auth.tenantId
      )
         return false;
      const pending = new AbortController();
      writeRequest = pending;
      const config = {
         signal: pending.signal,
         headers: { 'X-Tenant-ID': auth.tenantId },
      };
      const path = `${endpoint.value}/${entityId()}`;
      saving.value = true;
      error.value = '';
      success.value = '';
      try {
         if (action === 'delete') await api.delete(path, config);
         else {
            const { data } = await api.post<Warehouse | WarehouseProduct>(
               `${path}/${action}`,
               null,
               config
            );
            if (!pending.signal.aborted)
               entity.value = {
                  ...entity.value,
                  archived_at: data.archived_at,
               };
         }
         return !pending.signal.aborted;
      } catch (failure) {
         if (!pending.signal.aborted) error.value = extractApiError(failure);
         return false;
      } finally {
         if (writeRequest === pending) saving.value = false;
      }
   }
   watch(
      () => [auth.tenantId, entityType(), entityId()],
      () => {
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onBeforeUnmount(() => {
      request?.abort();
      writeRequest?.abort();
   });
   return {
      entity,
      form,
      loading,
      saving,
      ready,
      dirty,
      error,
      success,
      uncertain,
      save,
      change,
   };
}
