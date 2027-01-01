export interface WorkspaceLayout {
   tool: 'all' | 'tasks' | 'projects';
   task_scope: 'all' | 'mine';
   task_filter: 'all' | 'active' | 'done';
}
export interface WorkspacePreference {
   version: number;
   layout: WorkspaceLayout;
}
export function defaultWorkspace(): WorkspaceLayout {
   return { tool: 'all', task_scope: 'mine', task_filter: 'active' };
}
export function cloneWorkspace(layout: WorkspaceLayout): WorkspaceLayout {
   return { ...defaultWorkspace(), ...layout };
}

export interface WorkspaceProject {
   id: string;
   name: string;
   task_count: number;
   updated_at: string;
}
