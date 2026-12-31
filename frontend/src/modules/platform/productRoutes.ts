export const navigationTargets: Record<string, { name: string; path: string }> =
   {
      'crm.companies': { name: 'companies', path: '/companies' },
      'crm.contacts': { name: 'contacts', path: '/contacts' },
      'crm.leads': { name: 'leads', path: '/leads' },
      'crm.deals': { name: 'deals', path: '/deals' },
      'crm.pipelines': { name: 'pipelines', path: '/pipelines' },
      'crm.activities': { name: 'activities', path: '/activities' },
      'tasks.tasks': { name: 'tasks', path: '/tasks' },
      'tasks.templates': { name: 'task-templates', path: '/tasks/templates' },
      'warehouse.documents': {
         name: 'warehouse-documents',
         path: '/warehouse/documents',
      },
      'warehouse.receipt': {
         name: 'warehouse-documents',
         path: '/warehouse/documents?kind=receipt',
      },
      'warehouse.issue': {
         name: 'warehouse-documents',
         path: '/warehouse/documents?kind=issue',
      },
      'warehouse.transfer': {
         name: 'warehouse-documents',
         path: '/warehouse/documents?kind=transfer',
      },
      'warehouse.adjustment': {
         name: 'warehouse-documents',
         path: '/warehouse/documents?kind=adjustment',
      },
      'warehouse.stock': { name: 'warehouse-stock', path: '/warehouse/stock' },
      'warehouse.warehouses': {
         name: 'warehouse-warehouses',
         path: '/warehouse/warehouses',
      },
      'warehouse.products': {
         name: 'warehouse-products',
         path: '/warehouse/products',
      },
   };

export interface ProductRoutePolicy {
   product: string;
   permission: string;
}
export const productRoutePolicies: Record<string, ProductRoutePolicy> = {};
for (const [section, entity] of [
   ['companies', 'company'],
   ['contacts', 'contact'],
   ['leads', 'lead'],
   ['deals', 'deal'],
] as const) {
   productRoutePolicies[section] = {
      product: 'crm',
      permission: `${entity}.view`,
   };
   for (const action of ['create', 'edit'])
      productRoutePolicies[`${entity}-${action}`] = {
         product: 'crm',
         permission: `${entity}.manage`,
      };
}
productRoutePolicies.pipelines = { product: 'crm', permission: 'deal.view' };
productRoutePolicies.activities = {
   product: 'crm',
   permission: 'activity.view',
};
for (const [list, entity] of [
   ['tasks', 'task'],
   ['task-templates', 'task-template'],
]) {
   productRoutePolicies[list!] = { product: 'tasks', permission: 'task.view' };
   for (const action of ['create', 'edit'])
      productRoutePolicies[`${entity}-${action}`] = {
         product: 'tasks',
         permission: 'task.manage',
      };
}
for (const name of [
   'warehouse-documents',
   'warehouse-document-edit',
   'warehouse-stock',
   'warehouse-stock-movements',
   'warehouse-warehouses',
   'warehouse-products',
])
   productRoutePolicies[name] = {
      product: 'warehouse',
      permission: 'warehouse.view',
   };
productRoutePolicies['warehouse-document-create'] = {
   product: 'warehouse',
   permission: 'warehouse.document.manage',
};
for (const name of [
   'warehouse-create',
   'warehouse-edit',
   'warehouse-product-create',
   'warehouse-product-edit',
])
   productRoutePolicies[name] = {
      product: 'warehouse',
      permission: 'warehouse.manage',
   };

export function productViewPermission(product: string, permission: string) {
   if (product === 'warehouse') return 'warehouse.view';
   if (product === 'tasks') return 'task.view';
   return permission.split('.')[0] + '.view';
}

export const relationshipRouteNames: Record<string, string | null> = {
   'crm.company.detail': 'company-edit',
   'crm.contact.detail': 'contact-edit',
   'crm.lead.detail': 'lead-edit',
   'crm.deal.detail': 'deal-edit',
   'tasks.task.detail': 'task-edit',
   'warehouse.warehouse.detail': 'warehouse-edit',
   'warehouse.document.detail': 'warehouse-document-edit',
   'warehouse.product.detail': 'warehouse-product-edit',
   // Резервы доступны через серверный контракт; отдельной страницы пока нет.
   'warehouse.reservation.detail': null,
};

export function relationshipRouteTarget(endpoint: {
   product_code: string;
   entity_type: string;
   route_key: string;
   entity_id: string;
}) {
   if (
      !Object.hasOwn(relationshipRouteNames, endpoint.route_key) ||
      endpoint.route_key !==
         `${endpoint.product_code}.${endpoint.entity_type}.detail`
   )
      return null;
   const name = relationshipRouteNames[endpoint.route_key];
   if (!name) return null;
   return { name, params: { id: endpoint.entity_id } };
}
