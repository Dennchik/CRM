"""Application-scoped Tenant Database Manager runtime composition."""

from app.core.config import Settings
from app.core.database import get_core_session_factory
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.resolver import TenantDatabaseResolver
from app.platform_core.database_registry.secrets import EnvironmentSecretProvider


def create_tenant_database_resolver(settings: Settings) -> TenantDatabaseResolver:
    """Build the process-local resolver; production requires a managed SecretProvider."""
    if settings.environment not in {"local", "test"}:
        raise RuntimeError(
            "Tenant DB runtime запрещён без production SecretProvider adapter."
        )
    return TenantDatabaseResolver(
        core_session_factory=get_core_session_factory(),
        secret_provider=EnvironmentSecretProvider(environment=settings.environment),
        pool_manager=TenantEnginePoolManager(
            TenantEnginePoolSettings.from_settings(settings)
        ),
    )
