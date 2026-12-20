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

export function otherOrganizations(memberships: readonly Membership[], currentTenantId: string | null): Membership[] {
   const active = memberships.filter((membership) => membership.is_active);
   if (!currentTenantId || active.length < 2 || !active.some((membership) => membership.tenant_id === currentTenantId)) return [];
   return active.filter((membership) => membership.tenant_id !== currentTenantId);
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
