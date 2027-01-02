import type { DataTableColumnPreference } from './data-table.types';

export type ListViewResource =
   | 'tasks'
   | 'companies'
   | 'contacts'
   | 'leads'
   | 'deals'
   | 'activities'
   | 'warehouse-warehouses'
   | 'warehouse-products'
   | 'warehouse-balances'
   | 'warehouse-movements'
   | `warehouse-documents-${'all' | 'receipt' | 'issue' | 'transfer' | 'adjustment'}`;
export interface ListViewBinding {
   resource: ListViewResource;
   capture: () => Record<string, string | undefined>;
   apply: (query: Record<string, string>) => Promise<void>;
}
export interface ListViewConfiguration {
   query: Record<string, string>;
   columns: DataTableColumnPreference[];
}
export interface SavedListView {
   id: string;
   name: string;
   scope: 'personal' | 'shared';
   version: number;
   configuration: ListViewConfiguration;
}
const QUERY_KEYS: Record<ListViewResource, readonly string[]> = {
   tasks: [
      'search',
      'status',
      'roles',
      'priority',
      'due',
      'sort',
      'dir',
      'size',
      'archived',
   ],
   companies: ['search', 'archived'],
   contacts: ['search', 'archived'],
   leads: ['search', 'status', 'archived'],
   deals: ['search', 'status', 'pipeline', 'archived'],
   activities: ['kind', 'deal'],
   'warehouse-warehouses': ['search', 'archived', 'sort', 'dir', 'size'],
   'warehouse-products': ['search', 'archived', 'sort', 'dir', 'size'],
   'warehouse-balances': ['search', 'sort', 'dir', 'size'],
   'warehouse-movements': ['sort', 'dir', 'size'],
   'warehouse-documents-all': [
      'search',
      'kind',
      'status',
      'sort',
      'dir',
      'size',
   ],
   'warehouse-documents-receipt': ['search', 'status', 'sort', 'dir', 'size'],
   'warehouse-documents-issue': ['search', 'status', 'sort', 'dir', 'size'],
   'warehouse-documents-transfer': ['search', 'status', 'sort', 'dir', 'size'],
   'warehouse-documents-adjustment': [
      'search',
      'status',
      'sort',
      'dir',
      'size',
   ],
};

// Адрес, идентификатор организации, страница и посторонние параметры не сохраняются.
export function viewQuery(
   resource: ListViewResource,
   query: Record<string, unknown>
) {
   return Object.fromEntries(
      QUERY_KEYS[resource].flatMap((key) =>
         typeof query[key] === 'string' && query[key]
            ? [[key, query[key] as string]]
            : []
      )
   );
}
export function applyViewQuery(
   resource: ListViewResource,
   current: Record<string, unknown>,
   saved: Record<string, string>
) {
   const next = { ...current };
   for (const key of [...QUERY_KEYS[resource], 'page']) delete next[key];
   return { ...next, ...viewQuery(resource, saved) };
}

export function viewFingerprint(configuration: ListViewConfiguration) {
   return JSON.stringify({
      query: Object.entries(configuration.query).sort(([a], [b]) =>
         a.localeCompare(b)
      ),
      columns: [...configuration.columns]
         .sort((a, b) => a.order - b.order)
         .map(({ key, visible, order, label }) => ({
            key,
            visible,
            order,
            label: label ?? '',
         })),
   });
}

export function hasExplicitViewQuery(
   resource: ListViewResource,
   query: Record<string, unknown>
) {
   return (
      query.page !== undefined ||
      Object.keys(viewQuery(resource, query)).length > 0
   );
}
