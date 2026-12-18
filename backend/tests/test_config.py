import pytest

from app.core.config import Settings


def _settings(**overrides: object) -> Settings:
    base = {
        "database_url": "postgresql+asyncpg://u:p@localhost:5432/db",
        "secret_key": "test-secret-key-0123456789abcdef",
        "_env_file": None,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_ensure_runtime_config_accepts_full_settings() -> None:
    _settings().ensure_runtime_config()


def test_ensure_runtime_config_requires_database_and_secret() -> None:
    with pytest.raises(RuntimeError, match="CRYSTAL_DATABASE_URL"):
        _settings(database_url=None).ensure_runtime_config()
    with pytest.raises(RuntimeError, match="CRYSTAL_SECRET_KEY"):
        _settings(secret_key=None).ensure_runtime_config()
