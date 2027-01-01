import type { HeaderNavigationKey } from './workspace';
export interface HeaderNavigationItem {
   key: HeaderNavigationKey;
   label: string;
   dropdown?: boolean;
   available: boolean;
}
export const headerNavigation: HeaderNavigationItem[] = [
   { key: 'chats', label: 'Чаты', available: true },
   { key: 'calls', label: 'Звонки', available: false },
   { key: 'calendar', label: 'Календарь', dropdown: true, available: false },
   { key: 'mail', label: 'Почта', available: false },
   { key: 'notifications', label: 'Уведомления', available: false },
   { key: 'documents', label: 'Документы', available: false },
   { key: 'disk', label: 'Диск', dropdown: true, available: false },
   { key: 'boards', label: 'Доски', available: false },
   { key: 'feed', label: 'Лента', available: false },
];
export function fittingWorkspaceNavigation(
   widths: number[],
   available: number,
   more: number,
   gap = 4
) {
   let used = more;
   let count = 0;
   for (const width of widths) {
      if (used + gap + width > available) break;
      used += gap + width;
      count++;
   }
   return count;
}
