"""Backward-compatible exports for Platform Core Identity errors."""

from app.platform_core.identity.errors import (
    EmailAlreadyRegisteredError,
    IdentityError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    MemberNotFoundError,
    OrganizationNotFoundError,
    OrganizationSlugTakenError,
    OwnershipTransferConflictError,
    TenantAccessDeniedError,
)

__all__ = [
    "EmailAlreadyRegisteredError",
    "IdentityError",
    "InactiveUserError",
    "InvalidCredentialsError",
    "InvalidRefreshTokenError",
    "MemberNotFoundError",
    "OrganizationSlugTakenError",
    "OrganizationNotFoundError",
    "OwnershipTransferConflictError",
    "TenantAccessDeniedError",
]
