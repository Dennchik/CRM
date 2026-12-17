export type DealStatus = 'open' | 'won' | 'lost';
export type StageOutcome = 'won' | 'lost';

export const DEAL_STATUS_LABELS: Record<DealStatus, string> = {
   open: 'В работе',
   won: 'Выиграна',
   lost: 'Проиграна',
};

export const DEAL_STATUS_OPTIONS = (
   Object.entries(DEAL_STATUS_LABELS) as [DealStatus, string][]
).map(([value, label]) => ({ value, label }));

export const STAGE_OUTCOME_OPTIONS: { value: StageOutcome | null; label: string }[] = [
   { value: null, label: 'Обычный' },
   { value: 'won', label: 'Выиграна' },
   { value: 'lost', label: 'Проиграна' },
];

export interface PipelineStage {
   id: string;
   tenant_id: string;
   pipeline_id: string;
   name: string;
   position: number;
   outcome: StageOutcome | null;
   created_at: string;
   updated_at: string;
}

export interface Pipeline {
   id: string;
   tenant_id: string;
   name: string;
   stages: PipelineStage[];
   created_at: string;
   updated_at: string;
}

export interface PipelineList {
   items: Pipeline[];
   total: number;
   limit: number;
   offset: number;
}

export interface Deal {
   id: string;
   tenant_id: string;
   title: string;
   status: DealStatus;
   stage_id: string;
   stage_name: string | null;
   pipeline_id: string | null;
   pipeline_name: string | null;
   amount: string | number | null;
   expected_close_date: string | null;
   company_id: string | null;
   company_name: string | null;
   contact_id: string | null;
   contact_name: string | null;
   lead_id: string | null;
   lead_title: string | null;
   comment: string | null;
   created_at: string;
   updated_at: string;
}

export interface DealList {
   items: Deal[];
   total: number;
   limit: number;
   offset: number;
}

export interface DealPayload {
   title: string;
   stage_id: string;
   amount: string | null;
   expected_close_date: string | null;
   company_id: string | null;
   contact_id: string | null;
   lead_id: string | null;
   comment: string | null;
}

export function formatDealAmount(amount: string | number | null): string {
   if (amount === null || amount === '') return '—';
   return new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(Number(amount));
}
