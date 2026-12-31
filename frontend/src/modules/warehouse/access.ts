import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { defineStore } from 'pinia';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';

interface ProductAccess {
   product_code: string;
   available: boolean;
   permissions: string[];
}

export const useWarehouseAccessStore = defineStore('warehouse-access', () => {
   const auth = useAuthStore();
   const access = shallowRef<ProductAccess | null>(null);
   const loading = shallowRef(false);
   const error = shallowRef('');
   const identity = computed(() =>
      auth.token && auth.currentMembership?.is_active
         ? [auth.token, auth.tenantId, auth.currentMembership.role_code].join(
              ':'
           )
         : ''
   );
   let request: AbortController | undefined;
   let pending: Promise<void> | undefined;
   let loadedIdentity = '';

   function hasPermission(permission: string) {
      return (
         access.value?.available === true &&
         access.value.permissions.includes(permission)
      );
   }
   const canView = computed(() => hasPermission('warehouse.view'));

   async function load(force = false): Promise<void> {
      const currentIdentity = identity.value;
      const tenantId = auth.tenantId;
      if (!currentIdentity || !tenantId) return;
      if (pending) return pending;
      if (!force && loadedIdentity === currentIdentity) return;
      const controller = new AbortController();
      request = controller;
      loading.value = true;
      error.value = '';
      pending = (async () => {
         try {
            const { data } = await api.get<ProductAccess>(
               '/organizations/current/products/warehouse/access',
               {
                  headers: { 'X-Tenant-ID': tenantId },
                  signal: controller.signal,
               }
            );
            if (controller.signal.aborted || identity.value !== currentIdentity)
               return;
            access.value = data.product_code === 'warehouse' ? data : null;
            loadedIdentity = currentIdentity;
         } catch (failure) {
            if (controller.signal.aborted || identity.value !== currentIdentity)
               return;
            access.value = null;
            loadedIdentity = '';
            error.value = extractApiError(failure);
         } finally {
            if (request === controller) {
               loading.value = false;
               pending = undefined;
               request = undefined;
            }
         }
      })();
      return pending;
   }

   watch(
      identity,
      () => {
         request?.abort();
         request = undefined;
         pending = undefined;
         loadedIdentity = '';
         access.value = null;
         error.value = '';
         loading.value = false;
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => request?.abort());
   return { canView, loading, error, load, hasPermission };
});

export async function warehouseRouteAccess(permission: string) {
   const auth = useAuthStore();
   const tenantId = auth.tenantId;
   const token = auth.token;
   const access = useWarehouseAccessStore();
   await access.load(true);
   if (
      auth.tenantId !== tenantId ||
      auth.token !== token ||
      !auth.isAuthenticated
   )
      return false;
   return access.canView && access.hasPermission(permission)
      ? true
      : { name: 'warehouse-unavailable', replace: true };
}
