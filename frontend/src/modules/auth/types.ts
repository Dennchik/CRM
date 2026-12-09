export const ROLE_LABELS: Record<string, string> = {
   owner: 'Владелец',
   admin: 'Администратор',
   member: 'Участник',
};

export interface Membership {
   tenant_id: string;
   role_code: string;
   is_active: boolean;
   organization_name: string;
}

export interface MeResponse {
   id: string;
   email: string;
   full_name: string;
   memberships: Membership[];
}

export interface LoginPayload {
   email: string;
   password: string;
}

export interface RegisterPayload {
   organization_name: string;
   organization_slug: string;
   email: string;
   password: string;
   full_name: string;
}