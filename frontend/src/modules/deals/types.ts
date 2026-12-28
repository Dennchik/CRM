export type DealStatus = 'open' | 'won' | 'lost';
export type StageOutcome = 'won' | 'lost';

export const DEAL_STATUS_LABELS: Record<DealStatus, string> = {
   open: 'В работе',
   won: 'Закрыта успешно',
   lost: 'Закрыта без сделки',
};

export const DEAL_STATUS_OPTIONS = (
   Object.entries(DEAL_STATUS_LABELS) as [DealStatus, string][]
).map(([value, label]) => ({ value, label }));

export const STAGE_OUTCOME_OPTIONS: { value: StageOutcome | null; label: string }[] = [
   { value: null, label: 'Обычный' },
   { value: 'won', label: 'Закрыта успешно' },
   { value: 'lost', label: 'Закрыта без сделки' },
];

export function displayStageName(name: string | null): string | null {
   if (name === 'Выиграна') return DEAL_STATUS_LABELS.won;
   if (name === 'Проиграна') return DEAL_STATUS_LABELS.lost;
   return name;
}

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
   owner_id: string | null;
   owner_name: string | null;
   created_at: string;
   updated_at: string;
   archived_at: string | null;
   archived_by: string | null;
}

export interface DealList {
   items: Deal[];
   total: number;
   limit: number;
   offset: number;
}

export interface DealTransition {
   id: string;
   deal_id: string;
   from_stage_id: string | null;
   to_stage_id: string | null;
   from_stage_name: string | null;
   to_stage_name: string;
   to_status: DealStatus;
   actor_id: string | null;
   actor_name: string | null;
   created_at: string;
}

export interface DealTransitionList {
   items: DealTransition[];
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
   owner_id: string | null;
}

export type ParticipantRole = 'participant' | 'observer';

export const PARTICIPANT_ROLE_LABELS: Record<ParticipantRole, string> = {
   participant: 'Участник',
   observer: 'Наблюдатель',
};

export const PARTICIPANT_ROLE_OPTIONS = (
   Object.entries(PARTICIPANT_ROLE_LABELS) as [ParticipantRole, string][]
).map(([value, label]) => ({ value, label }));

export interface DealParticipant {
   id: string;
   deal_id: string;
   user_id: string;
   role: ParticipantRole;
   user_name: string | null;
   created_at: string;
}

export interface OrganizationMember {
   user_id: string;
   full_name: string | null;
   role_code: string;
}

export function formatDealAmount(amount: string | number | null): string {
   if (amount === null || amount === '') return '—';
   return new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(Number(amount));
}
