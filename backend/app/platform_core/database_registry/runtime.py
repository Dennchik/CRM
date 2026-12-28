"""Application-scoped Tenant Database Manager runtime composition."""

from pathlib import Path

from app.core.config import Settings
from app.core.database import get_core_session_factory
from app.platform_core.database_registry.artifacts import S3BackupArtifactStore
from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.ports import SecretProvider
from app.platform_core.database_registry.provisioner import TenantDatabaseProvisioner
from app.platform_core.database_registry.resolver import TenantDatabaseResolver
from app.platform_core.database_registry.secrets import (
    FileSecretProvider,
    VaultSecretProvider,
)
from app.platform_core.database_registry.worker import TenantProvisionOperationHandler


def create_secret_provider(settings: Settings) -> SecretProvider:
    """Select the environment-appropriate adapter for the existing SecretProvider port."""
    if settings.environment in {"local", "test"}:
        root = Path(settings.tdm_local_secret_path)
        if not root.is_absolute():
            root = Path(__file__).resolve().parents[3] / root
        return FileSecretProvider(root=root, environment=settings.environment)
    if not settings.vault_address:
        raise RuntimeError("Production TDM requires CRYSTAL_VAULT_ADDRESS.")
    if settings.vault_token is None and not settings.vault_token_file:
        raise RuntimeError(
            "Production TDM requires CRYSTAL_VAULT_TOKEN_FILE or CRYSTAL_VAULT_TOKEN."
        )
    return VaultSecretProvider(
        address=settings.vault_address,
        token=settings.vault_token,
        token_file=settings.vault_token_file,
        kv_mount=settings.vault_kv_mount,
        namespace=settings.vault_namespace,
        ca_bundle=settings.vault_ca_bundle,
        timeout_seconds=settings.vault_timeout_seconds,
    )


def create_tenant_database_resolver(settings: Settings) -> TenantDatabaseResolver:
    return TenantDatabaseResolver(
        core_session_factory=get_core_session_factory(),
        secret_provider=create_secret_provider(settings),
        pool_manager=TenantEnginePoolManager(TenantEnginePoolSettings.from_settings(settings)),
    )


def create_tenant_database_provisioning_handler(
    settings: Settings,
) -> TenantProvisionOperationHandler:
    backend_dir = Path(__file__).resolve().parents[3]
    baseline = backend_dir / "migrations_tenant" / "versions" / "0001_tenant_baseline.py"
    if not baseline.is_file():
        raise RuntimeError(
            "TDM provisioning worker запрещён: Tenant baseline migration ещё не создан."
        )
    secret_provider = create_secret_provider(settings)
    core_session_factory = get_core_session_factory()
    artifact_store = None
    if bool(settings.tdm_backup_s3_bucket) != bool(settings.tdm_backup_s3_kms_key_id):
        raise RuntimeError(
            "TDM backup storage requires both CRYSTAL_TDM_BACKUP_S3_BUCKET and "
            "CRYSTAL_TDM_BACKUP_S3_KMS_KEY_ID."
        )
    if settings.tdm_backup_s3_bucket and settings.tdm_backup_s3_kms_key_id:
        artifact_store = S3BackupArtifactStore(
            bucket=settings.tdm_backup_s3_bucket,
            kms_key_id=settings.tdm_backup_s3_kms_key_id,
            prefix=settings.tdm_backup_s3_prefix,
            region_name=settings.tdm_backup_s3_region,
            endpoint_url=settings.tdm_backup_s3_endpoint_url,
            retention_days=settings.tdm_backup_retention_days,
        )
    lifecycle_service = TenantDatabaseLifecycleService(
        core_session_factory=core_session_factory,
        secret_provider=secret_provider,
        artifact_store=artifact_store,
        command_timeout_seconds=settings.tdm_database_command_timeout_seconds,
        connection_drain_seconds=settings.tdm_connection_drain_seconds,
        temp_dir=settings.tdm_backup_temp_dir,
    )
    return TenantProvisionOperationHandler(
        core_session_factory=core_session_factory,
        provisioner=TenantDatabaseProvisioner(
            secret_provider=secret_provider,
            migration_timeout_seconds=settings.tdm_worker_migration_timeout_seconds,
        ),
        lifecycle_service=lifecycle_service,
    )
