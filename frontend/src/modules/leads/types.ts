export type LeadStatus = 'new' | 'in_progress' | 'qualified' | 'converted' | 'rejected';

export const LEAD_STATUS_LABELS: Record<LeadStatus, string> = {
   new: 'Новый',
   in_progress: 'В работе',
   qualified: 'Квалифицирован',
   converted: 'Конвертирован',
   rejected: 'Отклонён',
};

export const LEAD_STATUS_OPTIONS = (
   Object.entries(LEAD_STATUS_LABELS) as [LeadStatus, string][]
).map(([value, label]) => ({ value, label }));

export interface Lead {
   id: string;
   tenant_id: string;
   title: string;
   status: LeadStatus;
   company_id: string | null;
   company_name: string | null;
   contact_id: string | null;
   contact_name: string | null;
   source: string | null;
   comment: string | null;
   created_at: string;
   updated_at: string;
   archived_at: string | null;
   archived_by: string | null;
}

export interface LeadList {
   items: Lead[];
   total: number;
   limit: number;
   offset: number;
}

export interface LeadPayload {
   title: string;
   status: LeadStatus;
   company_id: string | null;
   contact_id: string | null;
   source: string | null;
   comment: string | null;
}
