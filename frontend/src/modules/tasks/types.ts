export type TaskStatus = 'open' | 'in_progress' | 'review' | 'deferred' | 'done' | 'canceled';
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
   id: string;
   tenant_id: string;
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
   due_date: string | null;
   completed_at: string | null;
   owner_id: string | null;
   owner_name: string | null;
   creator_id: string | null;
   creator_name: string | null;
   helper_ids: string[];
   observer_ids: string[];
   deal_id: string | null;
   deal_title: string | null;
   company_id: string | null;
   company_name: string | null;
   contact_id: string | null;
   contact_name: string | null;
   lead_id: string | null;
   lead_title: string | null;
   created_at: string;
   updated_at: string;
}

export interface TaskList {
   items: Task[];
   total: number;
   limit: number;
   offset: number;
}

export interface TaskPayload {
   title: string;
   description: string | null;
   status: TaskStatus;
   priority: TaskPriority;
   due_date: string | null;
   owner_id: string | null;
   helper_ids: string[];
   observer_ids: string[];
   deal_id: string | null;
   company_id: string | null;
   contact_id: string | null;
   lead_id: string | null;
}
