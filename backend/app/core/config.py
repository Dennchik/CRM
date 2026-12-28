from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CRYSTAL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Crystal CRM"
    app_version: str = "0.1.0"
    environment: Literal["local", "test", "staging", "production"] = "local"
    debug: bool = False
    api_prefix: str = "/api/v1"
    database_url: str | None = None
    core_database_url: str | None = None
    tenant_db_max_cached_engines: int = Field(default=8, ge=1, le=128)
    tenant_db_pool_size: int = Field(default=1, ge=1, le=20)
    tenant_db_max_overflow: int = Field(default=1, ge=0, le=20)
    tenant_db_pool_timeout_seconds: float = Field(default=5.0, ge=0.1, le=60)
    tenant_db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    tenant_db_idle_ttl_seconds: int = Field(default=300, ge=30, le=86400)
    secret_key: str | None = None
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    cookie_secure: bool = False
    log_level: str = "INFO"
    sql_echo: bool = False
    avatar_storage_path: str = "storage/avatars"
    relationship_history_retention_days: int = Field(default=2555, ge=1, le=36500)
    relationship_retention_batch_size: int = Field(default=500, ge=1, le=5000)
    relationship_retention_interval_seconds: int = Field(default=3600, ge=60, le=86400)
    event_worker_enabled: bool = True
    tdm_worker_enabled: bool = False
    tdm_worker_poll_interval_seconds: float = Field(default=2.0, ge=0.1, le=300)
    tdm_worker_batch_size: int = Field(default=2, ge=1, le=20)
    tdm_worker_lease_seconds: int = Field(default=1800, ge=60, le=7200)
    tdm_worker_retry_base_seconds: int = Field(default=10, ge=1, le=3600)
    tdm_worker_retry_max_seconds: int = Field(default=3600, ge=1, le=86400)
    tdm_worker_migration_timeout_seconds: int = Field(default=1200, ge=60, le=7200)
    event_worker_poll_interval_seconds: float = Field(default=2.0, ge=0.1, le=300)
    event_worker_batch_size: int = Field(default=25, ge=1, le=500)
    event_worker_max_attempts: int = Field(default=8, ge=1, le=100)
    event_worker_lease_seconds: int = Field(default=60, ge=5, le=3600)
    event_worker_retry_base_seconds: int = Field(default=5, ge=1, le=3600)
    event_worker_retry_max_seconds: int = Field(default=3600, ge=1, le=86400)
    event_worker_shutdown_timeout_seconds: int = Field(default=15, ge=1, le=120)

    def ensure_runtime_config(self) -> None:
        """Проверка обязательных настроек при запуске приложения (lifespan)."""
        database_url = self.core_database_url or self.database_url
        missing = [
            env_name
            for env_name, value in (
                ("CRYSTAL_CORE_DATABASE_URL или CRYSTAL_DATABASE_URL", database_url),
                ("CRYSTAL_SECRET_KEY", self.secret_key),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(
                "Не заданы обязательные настройки окружения: " + ", ".join(missing) + "."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
