import type { RouteLocationRaw } from 'vue-router';
import type { StockDraftKind } from './types';

export interface WarehouseNavItem {
   label: string;
   to?: RouteLocationRaw;
   kind?: StockDraftKind;
   children?: WarehouseNavItem[];
}

export function buildWarehouseNavigation(
   resolve: (
      key: string
   ) => { label: string; to: RouteLocationRaw } | undefined,
   canManageProducts: boolean
): WarehouseNavItem[] {
   const leaf = (key: string, kind?: StockDraftKind): WarehouseNavItem[] => {
      const item = resolve(key);
      return item
         ? [{ label: item.label, to: item.to, ...(kind ? { kind } : {}) }]
         : [];
   };
   const clients = [...leaf('crm.companies'), ...leaf('crm.contacts')];
   const settings = [...leaf('warehouse.warehouses')];
   if (canManageProducts)
      settings.push({
         label: 'Продукты организации',
         to: { name: 'platform-products' },
      });
   return [
      ...leaf('warehouse.receipt', 'receipt'),
      ...leaf('warehouse.issue', 'issue'),
      ...leaf('warehouse.transfer', 'transfer'),
      ...leaf('warehouse.adjustment', 'adjustment'),
      ...(clients.length ? [{ label: 'Клиенты', children: clients }] : []),
      ...leaf('warehouse.products'),
      ...leaf('warehouse.stock'),
      ...(settings.length ? [{ label: 'Настройки', children: settings }] : []),
   ];
}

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
