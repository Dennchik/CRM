"""Два оператора и запреты удаления на локальной приёмочной организации.

Без --apply выполняется только предварительная проверка чтением.
Применение сохраняет историю двух тестовых запретов и снимает только их.
Операции физического удаления не создаются; настоящие резервные копии не подменяются.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token
from app.platform_core.audit.models import PlatformAuditLog
from app.platform_core.database_registry.deletion_governance import configured_operator_ids
from app.platform_core.database_registry.deletion_models import TenantDeletionApproval
from app.platform_core.database_registry.models import TenantDatabaseOperation
from app.platform_core.identity.models import Membership, User
from deploy.warehouse_p14_preflight import preflight, require_local_core

TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")


async def counts() -> tuple[int, int]:
    async with get_core_session_factory()() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        approvals = await session.scalar(
            select(func.count())
            .select_from(TenantDeletionApproval)
            .where(TenantDeletionApproval.tenant_id == TENANT)
        )
        removals = await session.scalar(
            select(func.count())
            .select_from(TenantDatabaseOperation)
            .where(
                TenantDatabaseOperation.tenant_id == TENANT,
                TenantDatabaseOperation.operation_type == "decommission",
            )
        )
        return int(approvals or 0), int(removals or 0)


async def run(*, apply: bool) -> dict[str, Any]:
    settings = get_settings()
    require_local_core(settings.environment, settings.core_database_url)
    if not (await preflight(TENANT))["ready"]:
        raise RuntimeError("isolated_organization_not_ready")
    configured = configured_operator_ids()
    async with get_core_session_factory()() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        operators = list(
            await session.scalars(
                select(User.id)
                .where(User.id.in_(configured), User.is_active.is_(True))
                .order_by(User.id)
            )
        )
        owner = await session.scalar(
            select(Membership.user_id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == TENANT,
                Membership.role_code == "owner",
                Membership.is_active.is_(True),
                User.is_active.is_(True),
                Membership.user_id.not_in(configured),
            )
        )
    if len(operators) < 2 or owner is None:
        raise RuntimeError("two_operators_and_independent_owner_required")
    if not apply:
        return {"mode": "plan", "tenant_id": str(TENANT), "operators_ready": True, "writes": False}
    before = await counts()
    checks: list[dict[str, object]] = []
    nonce = uuid4().hex
    key = "p4-governance-" + nonce
    reference = "P4-WINDOWS-" + nonce
    body = {"reference": reference, "reason": "Приёмка двух операторов без удаления баз"}
    path = f"/platform/tdm/tenants/{TENANT}"
    headers = [
        {"Authorization": "Bearer " + create_access_token(user)} for user in (*operators[:2], owner)
    ]
    created: list[str] = []

    def check(code: str, condition: bool) -> None:
        checks.append({"code": code, "passed": bool(condition)})
        if not condition:
            raise RuntimeError("acceptance_check_failed")

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8001/api/v1", trust_env=False, timeout=15
    ) as client:

        async def send(
            actor: int | None,
            method: str,
            suffix: str,
            *,
            payload: dict[str, Any] | None = None,
            idempotency: str | None = None,
        ) -> httpx.Response:
            selected = dict(headers[actor]) if actor is not None else {}
            if idempotency:
                selected["Idempotency-Key"] = idempotency
            return await client.request(method, path + suffix, json=payload, headers=selected)

        existing = await send(0, "GET", "/legal-holds")
        check("initial_holds_readable", existing.status_code == 200)
        check(
            "no_initial_active_holds",
            not any(row["released_at"] is None for row in existing.json()),
        )
        try:
            response = await send(2, "POST", "/legal-holds", payload=body, idempotency=key)
            check("organization_owner_denied_write", response.status_code == 403)
            response = await send(None, "POST", "/legal-holds", payload=body, idempotency=key)
            check("anonymous_denied_write", response.status_code == 401)
            response = await send(0, "POST", "/legal-holds", payload=body, idempotency=key)
            check(
                "operator_one_creates_hold",
                response.status_code == 201 and response.json()["created_by"] == str(operators[0]),
            )
            first = response.json()
            created.append(first["id"])
            response = await send(0, "POST", "/legal-holds", payload=body, idempotency=key)
            check(
                "same_actor_same_key_same_hold",
                response.status_code == 201 and response.json()["id"] == first["id"],
            )
            response = await send(
                0,
                "POST",
                "/legal-holds",
                payload={**body, "reason": "Изменённая причина с прежним ключом"},
                idempotency=key,
            )
            check(
                "same_key_other_payload_conflict",
                response.status_code == 409
                and response.json()["error"]["code"] == "idempotency_key_conflict",
            )
            response = await send(1, "POST", "/legal-holds", payload=body, idempotency=key)
            check(
                "second_actor_has_separate_key_scope",
                response.status_code == 201
                and response.json()["id"] != first["id"]
                and response.json()["created_by"] == str(operators[1]),
            )
            second = response.json()
            created.append(second["id"])
            response = await send(1, "GET", "/legal-holds")
            check(
                "second_operator_observes_first_hold",
                response.status_code == 200
                and any(
                    row["id"] == first["id"] and row["released_at"] is None
                    for row in response.json()
                ),
            )
            response = await send(
                2,
                "POST",
                f"/legal-holds/{first['id']}/release",
                payload={"reason": "Владелец пытается снять операторский запрет"},
            )
            check("owner_cannot_release_hold", response.status_code == 403)
            approval = {
                **body,
                "backup_operation_id": str(uuid4()),
                "retention_not_before": datetime.now(UTC).isoformat(),
            }
            response = await send(
                1, "POST", "/deletion-approvals", payload=approval, idempotency=key
            )
            check(
                "active_hold_blocks_deletion_request",
                response.status_code == 409
                and response.json()["error"]["code"] == "tenant_legal_hold",
            )
            response = await send(
                1,
                "POST",
                f"/legal-holds/{first['id']}/release",
                payload={"reason": "Второй оператор завершил проверку первого запрета"},
            )
            check(
                "second_operator_releases_first_hold",
                response.status_code == 200 and response.json()["released_by"] == str(operators[1]),
            )
            released = response.json()
            response = await send(
                0,
                "POST",
                f"/legal-holds/{first['id']}/release",
                payload={"reason": "Повтор снятия не должен менять первого автора решения"},
            )
            check(
                "release_retry_preserves_original_actor_and_time",
                response.status_code == 200
                and all(
                    response.json()[field] == released[field]
                    for field in ("released_by", "released_at", "release_reason")
                ),
            )
            response = await send(
                0,
                "POST",
                f"/legal-holds/{second['id']}/release",
                payload={"reason": "Первый оператор завершил проверку второго запрета"},
            )
            check(
                "first_operator_releases_second_hold",
                response.status_code == 200 and response.json()["released_by"] == str(operators[0]),
            )
            response = await send(
                1, "POST", "/deletion-approvals", payload=approval, idempotency=key
            )
            check(
                "unverified_backup_blocks_approval",
                response.status_code == 409
                and response.json()["error"]["code"] == "tdm_backup_not_verified",
            )
            response = await send(
                2, "POST", "/deletion-approvals", payload=approval, idempotency=key
            )
            check("owner_cannot_request_deletion_approval", response.status_code == 403)
        finally:
            # Снимаются только собственные приёмочные запреты по уникальной ссылке.
            response = await send(0, "GET", "/legal-holds")
            if response.status_code != 200:
                raise RuntimeError("own_holds_cleanup_read_failed")
            for hold in response.json():
                if hold["reference"] == reference and hold["released_at"] is None:
                    response = await send(
                        1,
                        "POST",
                        f"/legal-holds/{hold['id']}/release",
                        payload={"reason": "Снятие только собственного запрета после приёмки"},
                    )
                    if response.status_code != 200:
                        raise RuntimeError("own_hold_cleanup_failed")
        history = await send(0, "GET", "/legal-holds")
        check(
            "both_closed_holds_remain_in_history",
            history.status_code == 200
            and all(
                any(row["id"] == identifier and row["released_at"] for row in history.json())
                for identifier in created
            ),
        )
    check("no_approval_or_deletion_operation_created", await counts() == before)
    async with get_core_session_factory()() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        records = list(
            await session.scalars(
                select(PlatformAuditLog).where(
                    PlatformAuditLog.tenant_id == TENANT,
                    PlatformAuditLog.details["record_id"].astext.in_(created),
                )
            )
        )
        check(
            "one_create_and_release_audit_per_hold",
            len(records) == 4
            and all(
                sum(
                    record.action == action
                    and (record.details or {}).get("record_id") == identifier
                    for record in records
                )
                == 1
                for identifier in created
                for action in ("tdm.legal_hold.created", "tdm.legal_hold.released")
            ),
        )
    expected_actors = {
        (created[0], "tdm.legal_hold.created"): operators[0],
        (created[0], "tdm.legal_hold.released"): operators[1],
        (created[1], "tdm.legal_hold.created"): operators[1],
        (created[1], "tdm.legal_hold.released"): operators[0],
    }
    check(
        "audit_preserves_actual_operator",
        all(
            record.actor_id
            == expected_actors.get((str((record.details or {}).get("record_id")), record.action))
            for record in records
        ),
    )
    result = {
        "checked_at": datetime.now(UTC).isoformat(),
        "tenant_id": str(TENANT),
        "checks": checks,
        "passed": len(checks),
        "holds_created_and_released": created,
        "deletion_operations_created": 0,
        "approval_records_created": 0,
        "roles_changed": False,
        "databases_deleted": False,
        "limitations": ["full_deletion_approval_requires_genuine_platform_backup"],
    }
    output = (
        Path(__file__).resolve().parents[3]
        / "Instructions/_archive/2027-01-01/P4 — Административные запреты Windows.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"passed": len(checks), "databases_deleted": False, "test_holds_released": True}


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    try:
        print(json.dumps(await run(apply=arguments.apply)))
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    asyncio.run(main())
