"""Начальное заполнение только crystal_core_tdm_isolated; по умолчанию — план."""

import argparse
import asyncio
import ipaddress
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import UUID

from deploy.tdm.preflight import ISOLATED_CLUSTER, ISOLATED_DATABASE, configured


class BootstrapError(RuntimeError):
    """Безопасный код ошибки без параметров подключения и значений секретов."""


@dataclass(frozen=True)
class OperatorSeed:
    id: UUID
    email: str
    full_name: str


@dataclass(frozen=True)
class BootstrapConfig:
    core_host: str
    cluster_id: UUID
    tenant_host: str
    tenant_port: int
    tenant_ssl_mode: str
    provisioning_secret_ref: str
    operators: tuple[OperatorSeed, OperatorSeed]


def _host(value: object) -> str:
    if not isinstance(value, str) or not configured(value):
        raise BootstrapError("invalid_host")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,253}[A-Za-z0-9])?", value):
            raise BootstrapError("invalid_host") from None
    return value.lower()


def parse_config(payload: object) -> BootstrapConfig:
    """Принимает только несекретные поля; пароли в JSON запрещены."""
    expected = {
        "core_host",
        "cluster_id",
        "tenant_host",
        "tenant_port",
        "tenant_ssl_mode",
        "provisioning_secret_ref",
        "operators",
    }
    if not isinstance(payload, dict) or set(payload) != expected:
        raise BootstrapError("invalid_config_fields")
    port = payload["tenant_port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise BootstrapError("invalid_tenant_port")
    if not isinstance(payload["tenant_ssl_mode"], str) or payload["tenant_ssl_mode"] not in {
        "require",
        "verify-ca",
        "verify-full",
    }:
        raise BootstrapError("tenant_tls_required")
    reference = payload["provisioning_secret_ref"]
    if (
        not isinstance(reference, str)
        or not reference.startswith("crystal/tdm-isolated/")
        or len(reference) > 255
        or not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)+", reference)
    ):
        raise BootstrapError("invalid_isolated_secret_ref")
    raw_operators = payload["operators"]
    if not isinstance(raw_operators, list) or len(raw_operators) != 2:
        raise BootstrapError("two_operators_required")
    operators = []
    try:
        cluster_id = UUID(payload["cluster_id"])
        for item in raw_operators:
            if not isinstance(item, dict) or set(item) != {"id", "email", "full_name"}:
                raise BootstrapError("invalid_operator_fields")
            email = item["email"]
            name = item["full_name"]
            if (
                not isinstance(email, str)
                or len(email) > 320
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or not isinstance(name, str)
                or not 1 <= len(name.strip()) <= 160
            ):
                raise BootstrapError("invalid_operator")
            operators.append(OperatorSeed(UUID(item["id"]), email.lower(), name.strip()))
    except (ValueError, TypeError, AttributeError):
        raise BootstrapError("invalid_seed_identifiers") from None
    if (
        cluster_id.int == 0
        or any(operator.id.int == 0 for operator in operators)
        or len({operator.id for operator in operators}) != 2
        or len({operator.email for operator in operators}) != 2
    ):
        raise BootstrapError("distinct_nonzero_identifiers_required")
    return BootstrapConfig(
        _host(payload["core_host"]),
        cluster_id,
        _host(payload["tenant_host"]),
        port,
        payload["tenant_ssl_mode"],
        reference,
        (operators[0], operators[1]),
    )


def validate_target(config: BootstrapConfig, environment: Mapping[str, str]) -> str:
    """Проверяет изолированную цель до импорта драйвера или открытия соединения."""
    if environment.get("CRYSTAL_ENVIRONMENT") != "staging":
        raise BootstrapError("isolated_staging_required")
    if environment.get("CRYSTAL_DATABASE_URL") or environment.get("CRYSTAL_TENANT_DATABASE_URL"):
        raise BootstrapError("legacy_or_tenant_url_forbidden")
    database_url = environment.get("CRYSTAL_CORE_DATABASE_URL", "")
    try:
        parsed = urlsplit(database_url)
        if (
            parsed.scheme != "postgresql+asyncpg"
            or parsed.hostname != config.core_host
            or unquote(parsed.path) != f"/{ISOLATED_DATABASE}"
            or not configured(unquote(parsed.username or ""))
            or not configured(unquote(parsed.password or ""))
            or parsed.fragment
            or (parsed.port is not None and not 1 <= parsed.port <= 65535)
        ):
            raise BootstrapError("isolated_core_target_mismatch")
        allowed = [
            UUID(value.strip())
            for value in environment.get("CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS", "").split(",")
        ]
    except (ValueError, TypeError):
        raise BootstrapError("invalid_core_target_or_allowlist") from None
    if len(allowed) != 2 or set(allowed) != {operator.id for operator in config.operators}:
        raise BootstrapError("operator_allowlist_mismatch")
    return database_url


def record_exists(rows: list[Mapping[str, object]], expected: Mapping[str, object]) -> bool:
    """Повтор допускается только при точном совпадении; существующие записи не меняются."""
    if not rows:
        return False
    if len(rows) != 1 or any(rows[0].get(key) != value for key, value in expected.items()):
        raise BootstrapError("existing_record_conflict")
    return True


def operator_password(environment: Mapping[str, str], position: int) -> str:
    password = environment.get(f"CRYSTAL_TDM_ISOLATED_OPERATOR_{position}_PASSWORD", "")
    if not configured(password) or not 16 <= len(password) <= 128:
        raise BootstrapError("new_operator_password_required")
    return password


async def execute(
    config: BootstrapConfig, environment: Mapping[str, str], *, apply: bool
) -> dict[str, object]:
    database_url = validate_target(config, environment)
    # Зависимости приложения нужны только для явной проверки/применения, не для плана.
    from sqlalchemy import func, or_, select, text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.security import hash_password
    from app.platform_core.audit.service import identity_audit_recorder
    from app.platform_core.database_registry.models import DatabaseCluster
    from app.platform_core.identity.models import User

    engine = create_async_engine(
        database_url,
        poolclass=NullPool,
        echo=False,
        connect_args={"timeout": 5, "command_timeout": 10},
    )
    try:
        async with AsyncSession(engine) as session, session.begin():
            if not apply:
                await session.execute(text("SET TRANSACTION READ ONLY"))
            actual_database = await session.scalar(text("SELECT current_database()"))
            if actual_database != ISOLATED_DATABASE:
                raise BootstrapError("connected_database_mismatch")
            legacy = await session.scalar(text("SELECT to_regclass('public.alembic_version')"))
            version = await session.scalar(
                text("SELECT to_regclass('public.alembic_version_core')")
            )
            if legacy is not None or version is None:
                raise BootstrapError("core_migration_required_or_legacy_schema")
            revisions = list(
                (
                    await session.execute(text("SELECT version_num FROM alembic_version_core"))
                ).scalars()
            )
            if revisions != ["core_0001"]:
                raise BootstrapError("unsupported_core_revision")
            if apply:
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": "crystal:tdm-isolated:bootstrap"},
                )
            cluster_fields = {
                "id": config.cluster_id,
                "code": ISOLATED_CLUSTER,
                "host": config.tenant_host,
                "port": config.tenant_port,
                "ssl_mode": config.tenant_ssl_mode,
                "provisioning_secret_ref": config.provisioning_secret_ref,
                "is_active": True,
            }
            clusters = list(
                (
                    await session.scalars(
                        select(DatabaseCluster).where(
                            or_(
                                DatabaseCluster.id == config.cluster_id,
                                DatabaseCluster.code == ISOLATED_CLUSTER,
                            )
                        )
                    )
                ).all()
            )
            cluster_exists = record_exists(
                [{key: getattr(row, key) for key in cluster_fields} for row in clusters],
                cluster_fields,
            )
            if apply and not cluster_exists:
                session.add(DatabaseCluster(**cluster_fields))
            created_users = 0
            for position, operator in enumerate(config.operators, 1):
                expected = {
                    "id": operator.id,
                    "email": operator.email,
                    "full_name": operator.full_name,
                    "is_active": True,
                }
                users = list(
                    (
                        await session.scalars(
                            select(User).where(
                                or_(
                                    User.id == operator.id, func.lower(User.email) == operator.email
                                )
                            )
                        )
                    ).all()
                )
                exists = record_exists(
                    [{key: getattr(row, key) for key in expected} for row in users], expected
                )
                if not exists:
                    password = operator_password(environment, position)
                    created_users += 1
                    if apply:
                        session.add(User(**expected, password_hash=hash_password(password)))
            changed = not cluster_exists or created_users > 0
            if apply and changed:
                await session.flush()
                await identity_audit_recorder.record(
                    session,
                    "tdm.isolated.bootstrap",
                    actor_id=config.operators[0].id,
                    details={"cluster_id": str(config.cluster_id), "created_users": created_users},
                )
            return {
                "mode": "apply" if apply else "check",
                "target_verified": True,
                "pending_or_created_clusters": int(not cluster_exists),
                "pending_or_created_users": created_users,
                "changed": apply and changed,
            }
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-database")
    arguments = parser.parse_args()
    try:
        config = parse_config(json.loads(arguments.config.read_text(encoding="utf-8-sig")))
        if arguments.apply and arguments.confirm_database != ISOLATED_DATABASE:
            raise BootstrapError("explicit_isolated_database_confirmation_required")
        if arguments.check or arguments.apply:
            result = asyncio.run(execute(config, os.environ, apply=arguments.apply))
        else:
            result = {
                "mode": "plan",
                "database": ISOLATED_DATABASE,
                "cluster_id": str(config.cluster_id),
                "operator_ids": [str(operator.id) for operator in config.operators],
                "database_connection_opened": False,
            }
        print(json.dumps(result))
        return 0
    except BootstrapError as exc:
        print(json.dumps({"status": "blocked", "code": str(exc)}))
    except (OSError, ValueError, TypeError):
        print(json.dumps({"status": "blocked", "code": "config_unreadable_or_invalid"}))
    except ImportError:
        print(json.dumps({"status": "blocked", "code": "backend_dependencies_unavailable"}))
    except Exception:
        # Исключения драйвера могут содержать URL или параметры SQL — не выводим их.
        print(json.dumps({"status": "blocked", "code": "core_bootstrap_failed"}))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
