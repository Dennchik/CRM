import type { TaskTimelinePreview } from './timeline';

export type TaskStatus =
   'open' | 'in_progress' | 'review' | 'deferred' | 'done' | 'canceled';
export type TaskPriority = 'low' | 'normal' | 'high';

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
   open: 'Новая',
   in_progress: 'В работе',
   review: 'Ждёт контроля',
   deferred: 'Отложена',
   done: 'Выполнена',
   canceled: 'Отменена',
};

export const TASK_STATUS_OPTIONS = (
   Object.entries(TASK_STATUS_LABELS) as [TaskStatus, string][]
).map(([value, label]) => ({ value, label }));

export const TASK_PRIORITY_LABELS: Record<TaskPriority, string> = {
   low: 'Низкий',
   normal: 'Обычный',
   high: 'Высокий',
};

export const TASK_PRIORITY_OPTIONS = (
   Object.entries(TASK_PRIORITY_LABELS) as [TaskPriority, string][]
).map(([value, label]) => ({ value, label }));

export interface Task {
   unread_count?: number;
   mention_count?: number;
   last_entry?: TaskTimelinePreview | null;
   id: string;
   tenant_id: string;
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
   due_date: string | null;
   completed_at: string | null;
   time_spent_minutes: number;
   is_pinned: boolean;
   is_muted: boolean;
   owner_id: string | null;
   owner_name: string | null;
   creator_id: string | null;
   creator_name: string | null;
   helper_ids: string[];
   observer_ids: string[];
   deal_id: string | null;
   deal_title: string | null;
   project_id: string | null;
   project_name: string | null;
   tags: TaskTagRef[];
   company_id: string | null;
   company_name: string | null;
   contact_id: string | null;
   contact_name: string | null;
   lead_id: string | null;
   lead_title: string | null;
   created_at: string;
   updated_at: string;
   archived_at: string | null;
   archived_by: string | null;
}

export interface TaskList {
   items: Task[];
   total: number;
   limit: number;
   offset: number;
}

export interface TaskTemplate {
   id: string;
   tenant_id: string;
   name: string;
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
   created_at: string;
   updated_at: string;
}

export interface TaskTemplateList {
   items: TaskTemplate[];
   total: number;
   limit: number;
   offset: number;
}

export interface TaskTemplatePayload {
   name: string;
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
}

export interface TaskTagRef {
   id: string;
   name: string;
}

export function formatTimeSpent(minutes: number | null | undefined): string {
   // Старый backend без поля времени или пустое значение — нулевое время, не NaN.
   const safe = Number.isFinite(Number(minutes))
      ? Math.max(0, Math.round(Number(minutes)))
      : 0;
   const hours = Math.floor(safe / 60);
   const rest = safe % 60;
   return `${String(hours).padStart(2, '0')}:${String(rest).padStart(2, '0')}`;
}

export interface TaskPayload {
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
   due_date: string | null;
   time_spent_minutes: number;
   // Флаги управляются из списка; карточка их не отправляет (PATCH частичный).
   is_pinned?: boolean;
   is_muted?: boolean;
   owner_id: string | null;
   helper_ids: string[];
   observer_ids: string[];
   deal_id: string | null;
   company_id: string | null;
   contact_id: string | null;
   lead_id: string | null;
}
