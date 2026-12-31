import { computed } from 'vue';
import { defineStore } from 'pinia';
import {
   useProductAccessStore,
   productRouteAccess,
} from '@/modules/platform/productAccess';

// Совместимый фасад для складских форм: состояние принадлежит общему реестру.
export const useWarehouseAccessStore = defineStore('warehouse-access', () => {
   const products = useProductAccessStore();
   const hasPermission = (permission: string) =>
      products.hasPermission('warehouse', permission);
   return {
      canView: computed(() => hasPermission('warehouse.view')),
      loading: computed(() => products.loading),
      error: computed(() => products.error),
      load: products.load,
      hasPermission,
   };
});
export const warehouseRouteAccess = (permission: string) =>
   productRouteAccess('warehouse', permission);
