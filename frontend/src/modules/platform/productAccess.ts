import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import { defineStore } from 'pinia';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import {
   navigationTargets,
   productViewPermission,
} from '@/modules/platform/productRoutes';

export interface ProductAccess {
   capabilities?: string[];
   product_code: string;
   available: boolean;
   permissions: string[];
   name: string;
   navigation: {
      item_code: string;
      label: string;
      route: string;
      permission: string;
   }[];
}

export const useProductAccessStore = defineStore('product-access', () => {
   const auth = useAuthStore();
   const products = shallowRef<ProductAccess[]>([]);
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

   function hasProduct(product: string) {
      return products.value.some((item) => item.product_code === product);
   }
   function hasPermission(product: string, permission: string) {
      return products.value.some(
         (item) =>
            item.product_code === product &&
            item.available &&
            item.permissions.includes(permission)
      );
   }
   function canOpen(product: string, permission: string) {
      return (
         hasPermission(product, productViewPermission(product, permission)) &&
         hasPermission(product, permission)
      );
   }
   function hasCapability(product: string, capability: string) {
      return products.value.some(
         (item) =>
            item.product_code === product &&
            item.available &&
            item.capabilities?.includes(capability)
      );
   }
   const navigation = computed(() =>
      products.value.flatMap((product) =>
         product.available
            ? product.navigation
                 .filter((item) => {
                    const target = Object.hasOwn(
                       navigationTargets,
                       item.item_code
                    )
                       ? navigationTargets[item.item_code]
                       : undefined;
                    return (
                       item.item_code.startsWith(product.product_code + '.') &&
                       target?.path === item.route &&
                       product.permissions.includes(item.permission)
                    );
                 })
                 .map((item) => ({
                    ...item,
                    product: product.product_code,
                    to: item.route,
                    name: navigationTargets[item.item_code]!.name,
                 }))
            : []
      )
   );
   function menuItem(code: string) {
      return navigation.value.find((item) => item.item_code === code);
   }

   const mainNavigation = computed(() =>
      [
         'crm.companies',
         'crm.contacts',
         'crm.leads',
         'crm.deals',
         'crm.pipelines',
         'tasks.tasks',
         'crm.activities',
         'warehouse.documents',
      ].flatMap((code) => {
         const item = menuItem(code);
         if (!item) return [];
         return [
            {
               ...item,
               label:
                  code === 'warehouse.documents'
                     ? products.value.find(
                          (product) => product.product_code === 'warehouse'
                       )!.name
                     : item.label,
            },
         ];
      })
   );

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
            const { data } = await api.get<ProductAccess[]>(
               '/organizations/current/product-access',
               {
                  headers: { 'X-Tenant-ID': tenantId },
                  signal: controller.signal,
               }
            );
            if (controller.signal.aborted || identity.value !== currentIdentity)
               return;
            products.value = data;
            loadedIdentity = currentIdentity;
         } catch (failure) {
            if (controller.signal.aborted || identity.value !== currentIdentity)
               return;
            products.value = [];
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
         products.value = [];
         error.value = '';
         loading.value = false;
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onScopeDispose(() => request?.abort());
   return {
      navigation,
      mainNavigation,
      loading,
      error,
      load,
      hasProduct,
      hasPermission,
      canOpen,
      hasCapability,
      menuItem,
   };
});

export async function productRouteAccess(product: string, permission: string) {
   const auth = useAuthStore();
   const tenantId = auth.tenantId;
   const token = auth.token;
   const role = auth.currentMembership?.role_code;
   const access = useProductAccessStore();
   await access.load(true);
   if (
      auth.tenantId !== tenantId ||
      auth.token !== token ||
      auth.currentMembership?.role_code !== role ||
      !auth.currentMembership?.is_active ||
      !auth.isAuthenticated
   )
      return false;
   return access.canOpen(product, permission)
      ? true
      : {
           name:
              product === 'warehouse'
                 ? 'warehouse-unavailable'
                 : 'product-unavailable',
           replace: true,
        };
}
