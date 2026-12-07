ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"

PERMISSION_ORGANIZATION_VIEW = "organization.view"
PERMISSION_ORGANIZATION_MANAGE = "organization.manage"
PERMISSION_MEMBERSHIP_MANAGE = "membership.manage"
PERMISSION_AUDIT_VIEW = "audit.view"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    ROLE_OWNER: frozenset(
        {
            PERMISSION_ORGANIZATION_VIEW,
            PERMISSION_ORGANIZATION_MANAGE,
            PERMISSION_MEMBERSHIP_MANAGE,
            PERMISSION_AUDIT_VIEW,
        }
    ),
    ROLE_ADMIN: frozenset(
        {
            PERMISSION_ORGANIZATION_VIEW,
            PERMISSION_ORGANIZATION_MANAGE,
            PERMISSION_AUDIT_VIEW,
        }
    ),
    ROLE_MEMBER: frozenset({PERMISSION_ORGANIZATION_VIEW}),
}


def has_permission(role_code: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role_code, frozenset())
