import type { DataTableColumnPreference } from './data-table.types';

export type ListViewResource =
   'tasks' | 'companies' | 'contacts' | 'leads' | 'deals';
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
