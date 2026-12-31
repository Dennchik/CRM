import { createRouter, createWebHistory } from 'vue-router';

import { useAuthStore } from '@/stores/auth';
import { warehouseRouteAccess } from '@/modules/warehouse/access';

const router = createRouter({
   history: createWebHistory(import.meta.env.BASE_URL),
   routes: [
      // Группа 1: рабочее пространство
      {
         path: '/',
         component: () =>
            import('@/modules/workspace/components/WorkspaceLayout.vue'),
         meta: { requiresAuth: true },
         children: [
            {
               path: '',
               name: 'dashboard',
               component: () =>
                  import('@/modules/dashboard/pages/DashboardPage.vue'),
            },
            {
               path: 'overview',
               name: 'overview',
               component: () =>
                  import('@/modules/overview/pages/OverviewPage.vue'),
            },
            {
               path: 'platform/tdm',
               name: 'platform-tdm',
               component: () =>
                  import('@/modules/platform/pages/TDMAdminPage.vue'),
               meta: { requiresPlatformOperator: true },
            },
            {
               path: 'platform/products',
               name: 'platform-products',
               component: () =>
                  import('@/modules/platform/pages/ProductsPage.vue'),
            },
            {
               path: 'companies',
               name: 'companies',
               component: () =>
                  import('@/modules/companies/pages/CompaniesPage.vue'),
            },
            {
               path: 'companies/new',
               name: 'company-create',
               component: () =>
                  import('@/modules/companies/pages/CompanyFormPage.vue'),
            },
            {
               path: 'companies/:id',
               name: 'company-edit',
               component: () =>
                  import('@/modules/companies/pages/CompanyFormPage.vue'),
            },
            {
               path: 'contacts',
               name: 'contacts',
               component: () =>
                  import('@/modules/contacts/pages/ContactsPage.vue'),
            },
            {
               path: 'contacts/new',
               name: 'contact-create',
               component: () =>
                  import('@/modules/contacts/pages/ContactFormPage.vue'),
            },
            {
               path: 'contacts/:id',
               name: 'contact-edit',
               component: () =>
                  import('@/modules/contacts/pages/ContactFormPage.vue'),
            },
            {
               path: 'leads',
               name: 'leads',
               component: () => import('@/modules/leads/pages/LeadsPage.vue'),
            },
            {
               path: 'leads/new',
               name: 'lead-create',
               component: () =>
                  import('@/modules/leads/pages/LeadFormPage.vue'),
            },
            {
               path: 'leads/:id',
               name: 'lead-edit',
               component: () =>
                  import('@/modules/leads/pages/LeadFormPage.vue'),
            },
            {
               path: 'deals',
               name: 'deals',
               component: () => import('@/modules/deals/pages/DealsPage.vue'),
            },
            {
               path: 'deals/new',
               name: 'deal-create',
               component: () =>
                  import('@/modules/deals/pages/DealFormPage.vue'),
            },
            {
               path: 'deals/:id',
               name: 'deal-edit',
               component: () =>
                  import('@/modules/deals/pages/DealFormPage.vue'),
            },
            {
               path: 'pipelines',
               name: 'pipelines',
               component: () =>
                  import('@/modules/deals/pages/PipelinesPage.vue'),
            },
            {
               path: 'tasks',
               name: 'tasks',
               component: () => import('@/modules/tasks/pages/TasksPage.vue'),
            },
            {
               path: 'tasks/new',
               name: 'task-create',
               component: () =>
                  import('@/modules/tasks/pages/TaskFormPage.vue'),
            },
            {
               path: 'tasks/templates',
               name: 'task-templates',
               component: () =>
                  import('@/modules/tasks/pages/TaskTemplatesPage.vue'),
            },
            {
               path: 'tasks/templates/new',
               name: 'task-template-create',
               component: () =>
                  import('@/modules/tasks/pages/TaskTemplateFormPage.vue'),
            },
            {
               path: 'tasks/templates/:id',
               name: 'task-template-edit',
               component: () =>
                  import('@/modules/tasks/pages/TaskTemplateFormPage.vue'),
            },
            {
               path: 'tasks/:id',
               name: 'task-edit',
               component: () =>
                  import('@/modules/tasks/pages/TaskFormPage.vue'),
            },
            {
               path: 'activities',
               name: 'activities',
               component: () =>
                  import('@/modules/activities/pages/ActivitiesPage.vue'),
            },
            {
               path: 'warehouse/unavailable',
               name: 'warehouse-unavailable',
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseUnavailablePage.vue'),
            },
            {
               path: 'warehouse/documents',
               name: 'warehouse-documents',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/StockDocumentListPage.vue'),
            },
            {
               path: 'warehouse/documents/new',
               name: 'warehouse-document-create',
               meta: { warehousePermission: 'warehouse.document.manage' },
               component: () =>
                  import('@/modules/warehouse/pages/StockDocumentFormPage.vue'),
            },
            {
               path: 'warehouse/documents/:id',
               name: 'warehouse-document-edit',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/StockDocumentFormPage.vue'),
            },
            {
               path: 'warehouse/stock',
               name: 'warehouse-stock',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseStockPage.vue'),
            },
            {
               path: 'warehouse/stock/:warehouseId/:productId',
               name: 'warehouse-stock-movements',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/StockMovementPage.vue'),
            },
            {
               path: 'warehouse/warehouses',
               name: 'warehouse-warehouses',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseListPage.vue'),
               props: { entityType: 'warehouse' },
            },
            {
               path: 'warehouse/warehouses/new',
               name: 'warehouse-create',
               meta: { warehousePermission: 'warehouse.manage' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseFormPage.vue'),
               props: { entityType: 'warehouse' },
            },
            {
               path: 'warehouse/warehouses/:id',
               name: 'warehouse-edit',
               meta: { warehousePermission: 'warehouse.manage' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseFormPage.vue'),
               props: { entityType: 'warehouse' },
            },
            {
               path: 'warehouse/products',
               name: 'warehouse-products',
               meta: { warehousePermission: 'warehouse.view' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseListPage.vue'),
               props: { entityType: 'product' },
            },
            {
               path: 'warehouse/products/new',
               name: 'warehouse-product-create',
               meta: { warehousePermission: 'warehouse.manage' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseFormPage.vue'),
               props: { entityType: 'product' },
            },
            {
               path: 'warehouse/products/:id',
               name: 'warehouse-product-edit',
               meta: { warehousePermission: 'warehouse.manage' },
               component: () =>
                  import('@/modules/warehouse/pages/WarehouseFormPage.vue'),
               props: { entityType: 'product' },
            },
         ],
      },

      // Группа 2: страницы входа
      {
         path: '/auth',
         component: () => import('@/modules/auth/components/AuthShell.vue'),
         meta: { guestOnly: true },
         children: [
            {
               path: 'login',
               name: 'login',
               component: () => import('@/modules/auth/pages/LoginPage.vue'),
            },
            {
               path: 'register',
               name: 'register',
               component: () => import('@/modules/auth/pages/RegisterPage.vue'),
            },
         ],
      },
   ],
});

router.beforeEach(async (to) => {
   const authStore = useAuthStore();
   if (!authStore.isAuthenticated) {
      await authStore.restoreSession();
   }
   if (to.meta.requiresAuth && !authStore.isAuthenticated) {
      return { name: 'login' };
   }
   if (to.meta.requiresPlatformOperator && !authStore.isPlatformOperator) {
      return { name: 'dashboard' };
   }
   if (typeof to.meta.warehousePermission === 'string') {
      const result = await warehouseRouteAccess(to.meta.warehousePermission);
      if (result !== true) return result;
   }
   if (to.meta.guestOnly && authStore.isAuthenticated) {
      return { name: 'dashboard' };
   }
   return true;
});

export default router;
