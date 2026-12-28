"""Application-scoped Tenant Database Manager runtime composition."""

from pathlib import Path

from app.core.config import Settings
from app.core.database import get_core_session_factory
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.provisioner import TenantDatabaseProvisioner
from app.platform_core.database_registry.resolver import TenantDatabaseResolver
from app.platform_core.database_registry.secrets import EnvironmentSecretProvider
from app.platform_core.database_registry.worker import TenantProvisionOperationHandler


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


def create_tenant_database_provisioning_handler(
    settings: Settings,
) -> TenantProvisionOperationHandler:
    """Build the local/test TDM worker; production stays closed without managed secrets."""
    if settings.environment not in {"local", "test"}:
        raise RuntimeError(
            "TDM provisioning worker запрещён без managed Provisioning SecretProvider."
        )
    backend_dir = Path(__file__).resolve().parents[3]
    baseline = backend_dir / "migrations_tenant" / "versions" / "0001_tenant_baseline.py"
    if not baseline.is_file():
        raise RuntimeError(
            "TDM provisioning worker запрещён: Tenant baseline migration ещё не создан."
        )
    return TenantProvisionOperationHandler(
        core_session_factory=get_core_session_factory(),
        provisioner=TenantDatabaseProvisioner(
            secret_provider=EnvironmentSecretProvider(environment=settings.environment),
            migration_timeout_seconds=settings.tdm_worker_migration_timeout_seconds,
        ),
    )
