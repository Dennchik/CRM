export interface LegalHold {
   id: string;
   reference: string;
   reason: string;
   created_by: string;
   created_at: string;
   released_by: string | null;
   released_at: string | null;
   release_reason: string | null;
}

export interface DeletionApproval {
   id: string;
   tenant_id: string;
   reference: string;
   reason: string;
   status: 'pending' | 'approved' | 'rejected' | 'revoked' | 'executing' | 'executed';
   requested_by: string;
   approved_by: string | null;
   approved_reason: string | null;
   close_reason: string | null;
   created_at: string;
   expires_at: string;
   retention_not_before: string;
   operation_id: string | null;
   target: {
      database_name: string;
      database_cluster_id: string;
      backup_operation_id: string;
      backup_database_instance_id: string;
      source_database: boolean;
   };
}

export function isTdmUuid(value: string): boolean {
   return /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(value);
}

export function formatTdmDate(value: string | null): string {
   return value ? new Date(value).toLocaleString('ru-RU') : '—';
}
