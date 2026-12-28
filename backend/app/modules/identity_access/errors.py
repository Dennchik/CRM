"""Backward-compatible exports for Platform Core Identity errors."""

from app.platform_core.identity.errors import (
    EmailAlreadyRegisteredError,
    IdentityError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    MemberNotFoundError,
    OrganizationSlugTakenError,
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
    "TenantAccessDeniedError",
]
