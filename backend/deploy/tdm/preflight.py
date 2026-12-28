"""Проверка изолированной конфигурации TDM без сети, файлов секретов и миграций."""

import argparse
import json
import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from urllib.parse import unquote, urlsplit
from uuid import UUID

ISOLATED_DATABASE = "crystal_core_tdm_isolated"
ISOLATED_CLUSTER = "tdm-isolated"
ISOLATED_SECRET_PREFIX = "crystal/tdm-isolated/tenants"


@dataclass(frozen=True)
class Check:
    code: str
    passed: bool
    requirement: str


def configured(value: str | None) -> bool:
    if not value or not value.strip():
        return False
    normalized = value.upper()
    return not any(marker in normalized for marker in ("REPLACE_", "CHANGE_ME", "${"))


def check_environment(
    environment: Mapping[str, str],
    *,
    profile: str,
    core_host: str,
    vault_host: str,
    backup_bucket: str | None = None,
    find_tool: Callable[[str], str | None] = shutil.which,
) -> list[Check]:
    """Проверяет только переданные значения; не загружает .env или секреты Vault."""
    checks: list[Check] = []

    def add(code: str, passed: bool, requirement: str) -> None:
        checks.append(Check(code, passed, requirement))

    add("profile", profile in {"api", "worker"}, "Профиль api или worker.")
    add(
        "environment",
        environment.get("CRYSTAL_ENVIRONMENT") == "staging",
        "Изолированный staging: local/test выбирает другой SecretProvider.",
    )
    add("debug", environment.get("CRYSTAL_DEBUG", "").lower() == "false", "DEBUG=false.")
    add(
        "event_worker",
        environment.get("CRYSTAL_EVENT_WORKER_ENABLED", "").lower() == "false",
        "Legacy Event Worker выключен до TDM-5.",
    )
    add(
        "worker_flag",
        environment.get("CRYSTAL_TDM_WORKER_ENABLED", "").lower()
        == ("true" if profile == "worker" else "false"),
        "TDM Worker включён только в отдельном worker-процессе.",
    )
    add(
        "legacy_url",
        not environment.get("CRYSTAL_DATABASE_URL")
        and not environment.get("CRYSTAL_TENANT_DATABASE_URL"),
        "Legacy и отдельный миграционный Tenant URL не передаются этим процессам.",
    )

    valid_database = False
    try:
        database = urlsplit(environment.get("CRYSTAL_CORE_DATABASE_URL", ""))
        valid_database = (
            database.scheme == "postgresql+asyncpg"
            and bool(core_host)
            and database.hostname == core_host.lower()
            and unquote(database.path) == f"/{ISOLATED_DATABASE}"
            and (database.port is None or 1 <= database.port <= 65535)
            and configured(unquote(database.username or ""))
            and configured(unquote(database.password or ""))
            and not database.fragment
        )
    except ValueError:
        pass
    add(
        "core_database",
        valid_database,
        "Core URL: согласованный host, crystal_core_tdm_isolated и заполненные credentials.",
    )

    valid_vault = False
    try:
        vault = urlsplit(environment.get("CRYSTAL_VAULT_ADDRESS", ""))
        valid_vault = (
            vault.scheme == "https"
            and bool(vault_host)
            and vault.hostname == vault_host.lower()
            and (vault.port is None or 1 <= vault.port <= 65535)
            and vault.username is None
            and vault.password is None
            and not vault.query
            and not vault.fragment
        )
    except ValueError:
        pass
    add("vault_address", valid_vault, "Vault HTTPS на согласованном host без credentials в URL.")
    add(
        "vault_identity",
        configured(environment.get("CRYSTAL_VAULT_TOKEN_FILE"))
        and not environment.get("CRYSTAL_VAULT_TOKEN"),
        "Отдельный Vault Agent token file; его содержимое здесь не читается.",
    )
    add(
        "vault_mount",
        configured(environment.get("CRYSTAL_VAULT_KV_MOUNT")),
        "Явно задан KV mount изолированного Vault.",
    )
    add(
        "tenant_prefix",
        environment.get("CRYSTAL_TDM_TENANT_SECRET_PREFIX", "").rstrip("/")
        == ISOLATED_SECRET_PREFIX,
        "Tenant secrets используют выделенный prefix crystal/tdm-isolated/tenants.",
    )
    add(
        "default_cluster",
        environment.get("CRYSTAL_TDM_DEFAULT_CLUSTER_CODE") == ISOLATED_CLUSTER,
        "В обоих процессах задан default cluster tdm-isolated.",
    )

    if profile == "api":
        add(
            "api_secret",
            configured(environment.get("CRYSTAL_SECRET_KEY")),
            "Задан отдельный секрет API вместо значения-заглушки.",
        )
        operators: list[UUID] = []
        try:
            operators = [
                UUID(value.strip())
                for value in environment.get("CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS", "").split(",")
            ]
        except ValueError:
            pass
        add(
            "operators",
            len(operators) >= 2 and len(operators) == len(set(operators)),
            "Заданы минимум два различных UUID Platform Operators.",
        )
    elif profile == "worker":
        add(
            "backup_bucket",
            configured(backup_bucket)
            and environment.get("CRYSTAL_TDM_BACKUP_S3_BUCKET") == backup_bucket,
            "Bucket совпадает с отдельно согласованным изолированным bucket.",
        )
        add(
            "kms_key",
            configured(environment.get("CRYSTAL_TDM_BACKUP_S3_KMS_KEY_ID")),
            "Задан изолированный KMS key вместо заглушки; права здесь не проверяются.",
        )
        for tool in ("pg_dump", "pg_restore"):
            add(f"tool_{tool}", find_tool(tool) is not None, f"{tool} найден в PATH Worker.")
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("api", "worker"), required=True)
    parser.add_argument("--core-host", required=True)
    parser.add_argument("--vault-host", required=True)
    parser.add_argument("--backup-bucket")
    arguments = parser.parse_args()
    checks = check_environment(
        os.environ,
        profile=arguments.profile,
        core_host=arguments.core_host,
        vault_host=arguments.vault_host,
        backup_bucket=arguments.backup_bucket,
    )
    passed = all(check.passed for check in checks)
    print(
        json.dumps(
            {
                "scope": "configuration_only",
                "configuration_valid": passed,
                "migration_permission": False,
                "checks": [asdict(check) for check in checks],
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
