import {
   TASK_STATUS_LABELS,
   TASK_PRIORITY_LABELS,
} from '@/modules/tasks/types';
export interface TaskTimelineEntry {
   mentions?: TaskMention[];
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
      role?: string;
      title?: string;
   };
   created_at: string;
}
export type DiscussionEntry = Omit<TaskTimelineEntry, 'task_id'> & {
   task_id?: string;
   project_id?: string;
};
export type DiscussionResponse = Omit<TaskTimelineResponse, 'items'> & {
   items: DiscussionEntry[];
};
export interface TaskTimelineResponse {
   items: TaskTimelineEntry[];
   has_more: boolean;
   can_send: boolean;
   attention?: TaskAttention;
}
export interface TaskMention {
   user_id: string;
   name: string;
}
export interface TaskAttention {
   read_position: number;
   unread_count: number;
   mention_count: number;
}
export type ConversationFilter = 'all' | 'unread' | 'mentions';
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
      'channel.created': 'Создал(а) закрытый канал',
      'channel.role_changed': `Изменил(а) роль участника ${data.name ?? '—'}: ${data.role === 'editor' ? 'редактор' : 'подписчик'}`,
      'chat.created': 'Создал(а) беседу',
      'chat.renamed': `Переименовал(а) группу: ${data.name ?? '—'}`,
      'chat.member_added': `Добавил(а) участника: ${data.name ?? '—'}`,
      'chat.member_removed': `Исключил(а) участника: ${data.name ?? '—'}`,
      'chat.member_left': `Покинул(а) группу`,
      'chat.owner_changed': `Передал(а) владение: ${data.name ?? '—'}`,
      'project.created': 'Создал(а) проект',
      'project.updated': 'Изменил(а) сведения о проекте',
      'project.archived': 'Отправил(а) проект в архив',
      'project.restored': 'Восстановил(а) проект из архива',
      'project.task_added': `Добавил(а) задачу: ${data.title ?? '—'}`,
      'project.task_removed': `Убрал(а) задачу: ${data.title ?? '—'}`,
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
export function mergeTimeline<T extends { id: string; position: number }>(
   previous: T[],
   incoming: T[]
) {
   return [
      ...new Map(
         [...previous, ...incoming].map((entry) => [entry.id, entry])
      ).values(),
   ].sort((a, b) => a.position - b.position);
}
