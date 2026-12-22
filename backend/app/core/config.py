from functools import lru_cache
from typing import Literal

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
    secret_key: str | None = None
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    cookie_secure: bool = False
    log_level: str = "INFO"
    sql_echo: bool = False
    avatar_storage_path: str = "storage/avatars"

    def ensure_runtime_config(self) -> None:
        """Проверка обязательных настроек при запуске приложения (lifespan)."""
        missing = [
            env_name
            for env_name, value in (
                ("CRYSTAL_DATABASE_URL", self.database_url),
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
