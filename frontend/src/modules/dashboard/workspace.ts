import type { ListViewResource } from '@/components/list-views';

export interface WorkspaceLayout {
   tool: 'all' | 'tasks' | 'projects' | 'chats' | 'channels';
   task_scope: 'all' | 'mine';
   task_filter: 'all' | 'active' | 'done';
   header_hidden?: HeaderNavigationKey[];
   list_defaults?: Partial<Record<ListViewResource, string>>;
}
export type HeaderNavigationKey =
   | 'chats'
   | 'calls'
   | 'calendar'
   | 'mail'
   | 'notifications'
   | 'documents'
   | 'disk'
   | 'boards'
   | 'feed';
export interface WorkspacePreference {
   version: number;
   layout: WorkspaceLayout;
}
export function defaultWorkspace(): WorkspaceLayout {
   return {
      tool: 'all',
      task_scope: 'mine',
      task_filter: 'active',
      header_hidden: ['boards', 'feed'],
      list_defaults: {},
   };
}
export function cloneWorkspace(layout: WorkspaceLayout): WorkspaceLayout {
   return {
      ...defaultWorkspace(),
      ...layout,
      header_hidden: [...(layout.header_hidden ?? ['boards', 'feed'])],
      list_defaults: { ...layout.list_defaults },
   };
}

export interface WorkspaceProject {
   id: string;
   name: string;
   task_count: number;
   updated_at: string;
   description?: string | null;
   archived_at?: string | null;
   creator_id?: string | null;
   version?: number;
   last_entry?: import('@/modules/tasks/timeline').TaskTimelinePreview | null;
   unread_count?: number;
   mention_count?: number;
}
