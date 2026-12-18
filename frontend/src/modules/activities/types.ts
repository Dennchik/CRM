export type ActivityKind = 'call' | 'email' | 'meeting' | 'note' | 'other';

export const ACTIVITY_KIND_LABELS: Record<ActivityKind, string> = {
   call: 'Звонок',
   email: 'Письмо',
   meeting: 'Встреча',
   note: 'Заметка',
   other: 'Другое',
};

export const ACTIVITY_KIND_OPTIONS = (
   Object.entries(ACTIVITY_KIND_LABELS) as [ActivityKind, string][]
).map(([value, label]) => ({ value, label }));

export interface Activity {
   id: string;
   tenant_id: string;
   kind: ActivityKind;
   description: string;
   happened_at: string;
   author_id: string | null;
   author_name: string | null;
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

export interface ActivityList {
   items: Activity[];
   total: number;
   limit: number;
   offset: number;
}

export interface ActivityPayload {
   kind: ActivityKind;
   description: string;
   deal_id: string | null;
   company_id: string | null;
   contact_id: string | null;
   lead_id: string | null;
}

export interface Comment {
   id: string;
   tenant_id: string;
   body: string;
   author_id: string | null;
   author_name: string | null;
   deal_id: string | null;
   company_id: string | null;
   contact_id: string | null;
   lead_id: string | null;
   created_at: string;
   updated_at: string;
}

export interface CommentList {
   items: Comment[];
   total: number;
   limit: number;
   offset: number;
}
