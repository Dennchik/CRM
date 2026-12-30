import type { RouteLocationRaw } from 'vue-router';
import type { StockDraftKind } from './types';

export interface WarehouseNavItem {
   label: string;
   to?: RouteLocationRaw;
   kind?: StockDraftKind;
   children?: WarehouseNavItem[];
}

export const warehouseNavigation: WarehouseNavItem[] = [
   { label: 'Приход', kind: 'receipt' },
   { label: 'Расход', kind: 'issue' },
   { label: 'Перемещение', kind: 'transfer' },
   { label: 'Корректировка', kind: 'adjustment' },
   {
      label: 'Клиенты',
      children: [
         { label: 'Компании', to: { name: 'companies' } },
         { label: 'Контакты', to: { name: 'contacts' } },
      ],
   },
   { label: 'Товары', to: { name: 'warehouse-products' } },
   { label: 'Остатки', to: { name: 'warehouse-stock' } },
   {
      label: 'Настройки',
      children: [
         { label: 'Склады', to: { name: 'warehouse-warehouses' } },
         { label: 'Продукты организации', to: { name: 'platform-products' } },
      ],
   },
].map((item) =>
   item.kind
      ? {
           ...item,
           to: { name: 'warehouse-documents', query: { kind: item.kind } },
        }
      : item
) as WarehouseNavItem[];

export const documentSections = {
   receipt: {
      title: 'Документы прихода',
      empty: 'Добавьте первый приход товара',
      description:
         'Зафиксируйте поступление товаров от поставщика или начальные остатки на складе.',
   },
   issue: {
      title: 'Расходные документы',
      empty: 'Добавьте первый расход товара',
      description:
         'Оформите выдачу товаров со склада. После проведения документа остатки уменьшатся.',
   },
   transfer: {
      title: 'Документы перемещения',
      empty: 'Создайте первое перемещение товара',
      description:
         'Перемещайте товары между складами организации, сохраняя историю каждой операции.',
   },
   adjustment: {
      title: 'Документы корректировки',
      empty: 'Добавьте корректировку остатков',
      description:
         'Укажите фактическое количество товаров после пересчёта и объясните причину расхождения.',
   },
};

export function documentSection(value: unknown): StockDraftKind | '' {
   return typeof value === 'string' && Object.hasOwn(documentSections, value)
      ? (value as StockDraftKind)
      : '';
}

// Оставляем видимый префикс меню, резервируя место для «Ещё» и промежутков.
export function fittingNavigationCount(
   widths: number[],
   available: number,
   more: number,
   gap: number
): number {
   let used = more;
   let count = 0;
   for (const width of widths) {
      if (used + gap + width > available) break;
      used += gap + width;
      count++;
   }
   return count;
}
