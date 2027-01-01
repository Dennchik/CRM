import {
   TASK_STATUS_LABELS,
   TASK_PRIORITY_LABELS,
} from '@/modules/tasks/types';
export interface TaskTimelineEntry {
   id: string;
   task_id: string;
   position: number;
   kind: 'message' | 'event';
   author_id: string;
   author_name: string | null;
   body: string | null;
   client_message_id: string | null;
   event_code: string | null;
   event_data: {
      fields?: string[];
      changes?: Record<string, { before: unknown; after: unknown }>;
      name?: string;
      status?: string;
   };
   created_at: string;
}
export interface TaskTimelineResponse {
   items: TaskTimelineEntry[];
   has_more: boolean;
   can_send: boolean;
}
export type TaskTimelinePreview = Pick<
   TaskTimelineEntry,
   'kind' | 'author_name' | 'body' | 'event_code' | 'event_data' | 'created_at'
>;
const FIELD_LABELS: Record<string, string> = {
   title: 'название',
   description: 'описание',
   status: 'статус',
   priority: 'приоритет',
   due_date: 'срок',
   time_spent_minutes: 'затраченное время',
   is_pinned: 'важность',
   owner_id: 'исполнитель',
   helper_ids: 'соисполнители',
   observer_ids: 'наблюдатели',
   deal_id: 'сделка',
   company_id: 'компания',
   contact_id: 'контакт',
   lead_id: 'лид',
};
function valueLabel(field: string, value: unknown): string {
   if (value === null || value === undefined) return 'не задан';
   if (typeof value === 'boolean') return value ? 'да' : 'нет';
   if (field === 'status' || field === 'priority') {
      const labels: Readonly<Record<string, string>> =
         field === 'status' ? TASK_STATUS_LABELS : TASK_PRIORITY_LABELS;
      return labels[String(value)] ?? String(value);
   }
   if (field === 'due_date' && typeof value === 'string') {
      const date = new Date(`${value}T00:00:00`);
      if (!Number.isNaN(date.getTime()))
         return new Intl.DateTimeFormat('ru-RU').format(date);
   }
   return String(value);
}
export function eventDescription(
   entry: Pick<TaskTimelineEntry, 'event_code' | 'event_data'>
): string {
   const data = entry.event_data;
   const descriptions: Record<string, string> = {
      'task.created': 'Создал(а) задачу',
      'task.archived': 'Отправил(а) задачу в архив',
      'task.restored': 'Восстановил(а) задачу из архива',
      'task.project_cleared': 'Убрал(а) задачу из проекта',
      'task.project_set': `Назначил(а) проект: ${data.name ?? '—'}`,
      'task.tag_added': `Добавил(а) тег: ${data.name ?? '—'}`,
      'task.tag_removed': 'Убрал(а) тег',
   };
   if (entry.event_code !== 'task.updated')
      return descriptions[entry.event_code ?? ''] ?? 'Изменил(а) задачу';
   return (
      (data.fields ?? [])
         .map((field) => {
            const change = data.changes?.[field];
            const label = FIELD_LABELS[field] ?? 'данные задачи';
            return change
               ? `${label}: ${valueLabel(field, change.before)} → ${valueLabel(field, change.after)}`
               : label;
         })
         .join('; ') || 'Изменены данные задачи'
   );
}
export function mergeTimeline(
   previous: TaskTimelineEntry[],
   incoming: TaskTimelineEntry[]
) {
   return [
      ...new Map(
         [...previous, ...incoming].map((entry) => [entry.id, entry])
      ).values(),
   ].sort((a, b) => a.position - b.position);
}
