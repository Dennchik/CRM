ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"

PERMISSION_ORGANIZATION_VIEW = "organization.view"
PERMISSION_ORGANIZATION_MANAGE = "organization.manage"
PERMISSION_MEMBERSHIP_MANAGE = "membership.manage"
PERMISSION_AUDIT_VIEW = "audit.view"
PERMISSION_COMPANY_VIEW = "company.view"
PERMISSION_COMPANY_MANAGE = "company.manage"
PERMISSION_COMPANY_DELETE = "company.delete"
PERMISSION_CONTACT_VIEW = "contact.view"
PERMISSION_CONTACT_MANAGE = "contact.manage"
PERMISSION_CONTACT_DELETE = "contact.delete"
PERMISSION_LEAD_VIEW = "lead.view"
PERMISSION_LEAD_MANAGE = "lead.manage"
PERMISSION_LEAD_DELETE = "lead.delete"
PERMISSION_DEAL_VIEW = "deal.view"
PERMISSION_DEAL_MANAGE = "deal.manage"
PERMISSION_DEAL_DELETE = "deal.delete"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    ROLE_OWNER: frozenset(
        {
            PERMISSION_ORGANIZATION_VIEW,
            PERMISSION_ORGANIZATION_MANAGE,
            PERMISSION_MEMBERSHIP_MANAGE,
            PERMISSION_AUDIT_VIEW,
            PERMISSION_COMPANY_VIEW,
            PERMISSION_COMPANY_MANAGE,
            PERMISSION_COMPANY_DELETE,
            PERMISSION_CONTACT_VIEW,
            PERMISSION_CONTACT_MANAGE,
            PERMISSION_CONTACT_DELETE,
            PERMISSION_LEAD_VIEW,
            PERMISSION_LEAD_MANAGE,
            PERMISSION_LEAD_DELETE,
            PERMISSION_DEAL_VIEW,
            PERMISSION_DEAL_MANAGE,
            PERMISSION_DEAL_DELETE,
        }
    ),
    ROLE_ADMIN: frozenset(
        {
            PERMISSION_ORGANIZATION_VIEW,
            PERMISSION_ORGANIZATION_MANAGE,
            PERMISSION_AUDIT_VIEW,
            PERMISSION_COMPANY_VIEW,
            PERMISSION_COMPANY_MANAGE,
            PERMISSION_COMPANY_DELETE,
            PERMISSION_CONTACT_VIEW,
            PERMISSION_CONTACT_MANAGE,
            PERMISSION_CONTACT_DELETE,
            PERMISSION_LEAD_VIEW,
            PERMISSION_LEAD_MANAGE,
            PERMISSION_LEAD_DELETE,
            PERMISSION_DEAL_VIEW,
            PERMISSION_DEAL_MANAGE,
            PERMISSION_DEAL_DELETE,
        }
    ),
    ROLE_MEMBER: frozenset(
        {
            PERMISSION_ORGANIZATION_VIEW,
            PERMISSION_COMPANY_VIEW,
            PERMISSION_COMPANY_MANAGE,
            PERMISSION_CONTACT_VIEW,
            PERMISSION_CONTACT_MANAGE,
            PERMISSION_LEAD_VIEW,
            PERMISSION_LEAD_MANAGE,
            PERMISSION_DEAL_VIEW,
            PERMISSION_DEAL_MANAGE,
        }
    ),
}


def has_permission(role_code: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role_code, frozenset())
