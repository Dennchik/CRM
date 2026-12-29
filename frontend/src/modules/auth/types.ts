export const ROLE_LABELS: Record<string, string> = {
   owner: 'Администратор',
   admin: 'Администратор',
   member: 'Участник',
};

export interface Membership {
   tenant_id: string;
   role_code: string;
   is_active: boolean;
   organization_name: string;
   job_title: string | null;
   department: string | null;
}

export function otherOrganizations(
   memberships: readonly Membership[],
   currentTenantId: string | null
): Membership[] {
   const active = memberships.filter((membership) => membership.is_active);
   if (
      !currentTenantId ||
      active.length < 2 ||
      !active.some((membership) => membership.tenant_id === currentTenantId)
   )
      return [];
   return active.filter(
      (membership) => membership.tenant_id !== currentTenantId
   );
}

export interface MeResponse {
   id: string;
   email: string;
   full_name: string;
   first_name: string | null;
   last_name: string | null;
   middle_name: string | null;
   gender: string | null;
   notification_language: string | null;
   has_avatar: boolean;
   memberships: Membership[];
}

export interface ProfileUpdate {
   first_name: string;
   last_name: string;
   middle_name: string;
   job_title: string;
   department: string;
   gender: string;
   notification_language: string;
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

export interface CreateOrganizationPayload {
   organization_name: string;
   organization_slug: string;
}

export interface OrganizationProvisioningResponse {
   id: string;
   name: string;
   slug: string;
   provisioning_status: 'provisioning';
}
