from datetime import UTC, datetime
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_current_user, get_core_db_session
from app.core.config import get_settings
from app.core.database import get_core_session_factory
from app.core.security import decode_access_token
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import (
    OperationIdempotencyConflict,
    enqueue_operation,
)
from app.platform_core.identity.models import Organization, User
from app.platform_core.database_registry.schemas import (
    TDMDecommissionRequest,
    TDMMoveRequest,
    TDMOperationResponse,
    TDMRestoreRequest,
)

router = APIRouter(prefix="/platform/tdm", tags=["Platform TDM"])


def _configured_platform_operator_ids() -> set[UUID]:
    configured = get_settings().tdm_platform_admin_user_ids
    allowed_ids: set[UUID] = set()
    for raw_id in (configured or "").split(","):
        value = raw_id.strip()
        if not value:
            continue
        try:
            allowed_ids.add(UUID(value))
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "tdm_admin_allowlist_invalid",
                    "message": "Список platform operators настроен некорректно.",
                },
            ) from None
    if not allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "tdm_admin_not_configured",
                "message": "Административный доступ TDM не настроен.",
            },
        )
    return allowed_ids


async def require_platform_operator(
    user: Annotated[User, Depends(get_core_current_user)],
) -> User:
    if user.id not in _configured_platform_operator_ids():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "platform_operator_required",
                "message": "Операция доступна только назначенному platform operator.",
            },
        )
    return user


async def require_distinct_platform_approver(
    actor: Annotated[User, Depends(require_platform_operator)],
    approver_authorization: Annotated[str, Header(alias="X-TDM-Approver-Authorization")],
) -> User:
    scheme, _, token = approver_authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_tdm_approver_token", "message": "Требуется отдельная авторизация согласующего."},
        )
    try:
        approver_id = decode_access_token(token.strip())
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_tdm_approver_token", "message": "Токен согласующего недействителен."},
        ) from None
    async with get_core_session_factory()() as session:
        approver = await session.get(User, approver_id)
        if approver is None or not approver.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "invalid_tdm_approver", "message": "Согласующий не является активным пользователем."},
            )
        session.expunge(approver)
    if approver.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "tdm_dual_control_required", "message": "Согласующий должен отличаться от инициатора."},
        )
    if approver.id not in _configured_platform_operator_ids():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "tdm_approver_not_authorized", "message": "Согласующий не назначен platform operator."},
        )
    return approver


def _validate_idempotency_key(value: str, *, tenant_id: UUID, actor_id: UUID) -> str:
    normalized = value.strip()
    if not normalized or len(normalized) > 78 or any(ord(char) < 33 for char in normalized):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "invalid_idempotency_key",
                "message": "Заголовок Idempotency-Key должен содержать 1–78 печатных символов.",
            },
        )
    return f"tdm:{tenant_id.hex}:{actor_id.hex}:{normalized}"


async def _enqueue(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    operation_type: str,
    payload: dict[str, object],
    actor: User,
    idempotency_key: str,
    operation_id: UUID | None = None,
) -> TDMOperationResponse:
    async with session.begin():
        existing_operation = await session.scalar(
            select(TenantDatabaseOperation)
            .where(TenantDatabaseOperation.idempotency_key == idempotency_key)
            .with_for_update()
        )
        if existing_operation is not None:
            if (
                existing_operation.tenant_id != tenant_id
                or existing_operation.operation_type != operation_type
                or existing_operation.payload != payload
                or (operation_id is not None and existing_operation.id != operation_id)
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "idempotency_key_conflict",
                        "message": "Этот Idempotency-Key уже использован для другой операции.",
                    },
                )
            return TDMOperationResponse.from_operation(existing_operation)
        placement = await session.scalar(
            select(TenantDatabasePlacement)
            .where(TenantDatabasePlacement.tenant_id == tenant_id)
            .with_for_update()
        )
        if placement is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tenant_placement_not_found", "message": "Размещение Tenant DB не найдено."},
            )
        if operation_type != "decommission" and placement.status != "ready":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "tenant_placement_not_ready",
                    "message": "Операция требует размещения Tenant DB в состоянии ready.",
                },
            )
        try:
            operation = await enqueue_operation(
                session,
                idempotency_key=idempotency_key,
                tenant_id=tenant_id,
                placement_id=placement.id,
                operation_type=operation_type,
                payload=payload,
                operation_id=operation_id,
                requested_by=actor.id,
                correlation_id=uuid4(),
            )
        except OperationIdempotencyConflict:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "idempotency_key_conflict",
                    "message": "Этот Idempotency-Key уже использован для другой операции.",
                },
            ) from None
        await identity_audit_recorder.record(
            session,
            f"tdm.{operation_type}.requested",
            actor_id=actor.id,
            tenant_id=tenant_id,
            details={"operation_id": str(operation.id), "placement_id": str(placement.id)},
        )
        return TDMOperationResponse.from_operation(operation)


@router.get(
    "/operations",
    response_model=list[TDMOperationResponse],
    summary="Журнал административных операций TDM",
)
async def list_tdm_operations(
    _actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    tenant_id: UUID | None = None,
    operation_status: str | None = Query(default=None, alias="status", pattern="^(queued|running|retry|succeeded|failed|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[TDMOperationResponse]:
    statement = select(TenantDatabaseOperation).order_by(
        TenantDatabaseOperation.created_at.desc()
    ).limit(limit)
    if tenant_id is not None:
        statement = statement.where(TenantDatabaseOperation.tenant_id == tenant_id)
    if operation_status is not None:
        statement = statement.where(TenantDatabaseOperation.status == operation_status)
    operations = list((await session.scalars(statement)).all())
    return [TDMOperationResponse.from_operation(item) for item in operations]


@router.post(
    "/tenants/{tenant_id}/validate",
    response_model=TDMOperationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Поставить проверку Tenant DB в очередь",
)
async def validate_tenant_database(
    tenant_id: UUID,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TDMOperationResponse:
    return await _enqueue(
        session, tenant_id=tenant_id, operation_type="validate", payload={},
        actor=actor, idempotency_key=_validate_idempotency_key(
            idempotency_key, tenant_id=tenant_id, actor_id=actor.id
        ),
    )


@router.post(
    "/tenants/{tenant_id}/backup",
    response_model=TDMOperationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Поставить резервное копирование Tenant DB в очередь",
)
async def backup_tenant_database(
    tenant_id: UUID,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TDMOperationResponse:
    return await _enqueue(
        session, tenant_id=tenant_id, operation_type="backup", payload={},
        actor=actor, idempotency_key=_validate_idempotency_key(
            idempotency_key, tenant_id=tenant_id, actor_id=actor.id
        ),
    )


@router.post(
    "/tenants/{tenant_id}/restore",
    response_model=TDMOperationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Поставить восстановление Tenant DB в очередь",
)
async def restore_tenant_database(
    tenant_id: UUID,
    body: TDMRestoreRequest,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TDMOperationResponse:
    scoped_key = _validate_idempotency_key(
        idempotency_key, tenant_id=tenant_id, actor_id=actor.id
    )
    operation_id = uuid5(NAMESPACE_URL, f"crystal:tdm:{scoped_key}")
    target_name = f"crystal_restore_{operation_id.hex[:16]}"
    async with session.begin():
        placement = await session.scalar(
            select(TenantDatabasePlacement)
            .where(TenantDatabasePlacement.tenant_id == tenant_id)
            .with_for_update()
        )
        if placement is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tenant_placement_not_found", "message": "Размещение Tenant DB не найдено."},
            )
        await _require_verified_backup(
            session,
            tenant_id=tenant_id,
            placement_id=placement.id,
            backup_operation_id=body.backup_operation_id,
        )
    return await _enqueue(
        session, tenant_id=tenant_id, operation_type="restore",
        payload={"backup_operation_id": str(body.backup_operation_id), "target_database_name": target_name},
        actor=actor, idempotency_key=scoped_key, operation_id=operation_id,
    )


@router.post(
    "/tenants/{tenant_id}/move",
    response_model=TDMOperationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Поставить перенос Tenant DB на другой кластер в очередь",
)
async def move_tenant_database(
    tenant_id: UUID,
    body: TDMMoveRequest,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TDMOperationResponse:
    scoped_key = _validate_idempotency_key(
        idempotency_key, tenant_id=tenant_id, actor_id=actor.id
    )
    operation_id = uuid5(NAMESPACE_URL, f"crystal:tdm:{scoped_key}")
    target_name = f"crystal_move_{operation_id.hex[:16]}"
    async with session.begin():
        existing_operation = await session.scalar(
            select(TenantDatabaseOperation)
            .where(TenantDatabaseOperation.idempotency_key == scoped_key)
            .with_for_update()
        )
        if existing_operation is not None:
            if (
                existing_operation.tenant_id != tenant_id
                or existing_operation.operation_type != "move"
                or existing_operation.payload.get("target_cluster_id") != str(body.target_cluster_id)
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "idempotency_key_conflict",
                        "message": "Этот Idempotency-Key уже использован для другой операции.",
                    },
                )
            return TDMOperationResponse.from_operation(existing_operation)
        target_cluster = await session.scalar(
            select(DatabaseCluster).where(
                DatabaseCluster.id == body.target_cluster_id,
                DatabaseCluster.is_active.is_(True),
            )
        )
        if target_cluster is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "target_cluster_not_found", "message": "Активный целевой кластер не найден."},
            )
        current_placement = await session.scalar(
            select(TenantDatabasePlacement)
            .where(TenantDatabasePlacement.tenant_id == tenant_id)
            .with_for_update()
        )
        if current_placement is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tenant_placement_not_found", "message": "Размещение Tenant DB не найдено."},
            )
        if current_placement.cluster_id == target_cluster.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "move_target_is_current_cluster",
                    "message": "Целевой кластер должен отличаться от текущего.",
                },
            )
        source_cluster_id = current_placement.cluster_id
        source_database_name = current_placement.database_name
        source_runtime_secret_ref = current_placement.secret_ref
        source_migration_secret_ref = current_placement.migration_secret_ref
    key = scoped_key
    settings = get_settings()
    secret_prefix = settings.tdm_tenant_secret_prefix.rstrip("/")
    secret_base = f"{secret_prefix}/{tenant_id}/placements/{operation_id.hex}"
    result = await _enqueue(
        session, tenant_id=tenant_id, operation_type="move",
        payload={
            "target_cluster_id": str(body.target_cluster_id),
            "target_database_name": target_name,
            "target_secret_ref": f"{secret_base}/runtime",
            "target_migration_secret_ref": f"{secret_base}/migration",
            "source_cluster_id": str(source_cluster_id),
            "source_database_name": source_database_name,
            "source_runtime_secret_ref": source_runtime_secret_ref,
            "source_migration_secret_ref": source_migration_secret_ref,
        },
        actor=actor, idempotency_key=key, operation_id=operation_id,
    )
    return result


@router.post(
    "/tenants/{tenant_id}/decommission",
    response_model=TDMOperationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Поставить удаление Tenant DB в очередь",
)
async def decommission_tenant_database(
    tenant_id: UUID,
    body: TDMDecommissionRequest,
    actor: Annotated[User, Depends(require_platform_operator)],
    approver: Annotated[User, Depends(require_distinct_platform_approver)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TDMOperationResponse:
    key = _validate_idempotency_key(
        idempotency_key, tenant_id=tenant_id, actor_id=actor.id
    )
    async with session.begin():
        organization = await session.get(Organization, tenant_id)
        placement = await session.scalar(
            select(TenantDatabasePlacement)
            .where(TenantDatabasePlacement.tenant_id == tenant_id)
            .with_for_update()
        )
        if organization is None or placement is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tenant_not_found", "message": "Организация или размещение не найдены."},
            )
        backup_operation = await _require_verified_backup(
            session,
            tenant_id=tenant_id,
            placement_id=placement.id,
            backup_operation_id=body.backup_operation_id,
            allow_move=True,
        )
        source_payload: dict[str, object] = {}
        if body.source_database:
            if backup_operation.operation_type != "move":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "source_decommission_requires_move",
                        "message": "Для вывода старой БД после переноса требуется успешная move operation.",
                    },
                )
            move_payload = dict(backup_operation.payload)
            move_result = dict(backup_operation.result or {})
            source_cluster_raw = move_result.get("source_cluster_id") or move_payload.get("source_cluster_id")
            source_database_name = move_result.get("source_database_name") or move_payload.get("source_database_name")
            source_runtime_ref = move_payload.get("source_runtime_secret_ref")
            source_migration_ref = move_payload.get("source_migration_secret_ref")
            try:
                source_cluster_id = UUID(str(source_cluster_raw))
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={"code": "move_source_metadata_invalid", "message": "Move operation не содержит исходный кластер."},
                ) from None
            if (
                source_cluster_id == placement.cluster_id
                or not isinstance(source_database_name, str)
                or not isinstance(source_runtime_ref, str)
                or not isinstance(source_migration_ref, str)
                or placement.status != "ready"
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "move_source_metadata_invalid",
                        "message": "Исходное размещение отсутствует или уже не является отдельной БД.",
                    },
                )
            decommission_database_name = source_database_name
            organization_deactivated = False
            source_payload = {
                "database_cluster_id": str(source_cluster_id),
                "source_runtime_secret_ref": source_runtime_ref,
                "source_migration_secret_ref": source_migration_ref,
            }
        else:
            if organization.is_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "organization_still_active",
                        "message": "Сначала необходимо деактивировать организацию.",
                    },
                )
            if placement.status not in {"ready", "deleting"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "placement_not_decommissionable",
                        "message": "Текущее размещение нельзя вывести из эксплуатации в этом состоянии.",
                    },
                )
            decommission_database_name = placement.database_name
            organization_deactivated = True
            placement.status = "deleting"
        try:
            operation = await enqueue_operation(
                session,
                idempotency_key=key,
                tenant_id=tenant_id,
                placement_id=placement.id,
                operation_type="decommission",
                payload={
                    "database_name": decommission_database_name,
                    "approval_reference": body.approval_reference,
                    "backup_operation_id": str(body.backup_operation_id),
                    "retention_confirmed": True,
                    "legal_hold_cleared": True,
                    "organization_deactivated": organization_deactivated,
                    **source_payload,
                    "approved_by_user_id": str(approver.id),
                },
                requested_by=actor.id,
                correlation_id=uuid4(),
            )
        except OperationIdempotencyConflict:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "idempotency_key_conflict",
                    "message": "Этот Idempotency-Key уже использован для другой операции.",
                },
            ) from None
        await identity_audit_recorder.record(
            session, "tdm.decommission.requested", actor_id=actor.id,
            tenant_id=tenant_id,
            details={
                "operation_id": str(operation.id),
                "approval_reference": body.approval_reference,
                "approved_by_user_id": str(approver.id),
            },
        )
        return TDMOperationResponse.from_operation(operation)


@router.get(
    "/operations/{operation_id}",
    response_model=TDMOperationResponse,
    summary="Получить состояние операции TDM",
)
async def get_tdm_operation(
    operation_id: UUID,
    _actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
) -> TDMOperationResponse:
    operation = await session.get(TenantDatabaseOperation, operation_id)
    if operation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "tdm_operation_not_found", "message": "Операция TDM не найдена."},
        )
    return TDMOperationResponse.from_operation(operation)


@router.post(
    "/operations/{operation_id}/retry",
    response_model=TDMOperationResponse,
    summary="Повторно поставить завершившуюся ошибкой операцию TDM в очередь",
)
async def retry_tdm_operation(
    operation_id: UUID,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
) -> TDMOperationResponse:
    async with session.begin():
        operation = await session.scalar(
            select(TenantDatabaseOperation)
            .where(TenantDatabaseOperation.id == operation_id)
            .with_for_update()
        )
        if operation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tdm_operation_not_found", "message": "Операция TDM не найдена."},
            )
        if operation.status != "failed" or operation.operation_type not in {
            "validate", "backup", "restore", "move", "decommission"
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "tdm_operation_not_retryable",
                    "message": "Повтор разрешён только для завершившейся ошибкой lifecycle-операции.",
                },
            )
        placement = await session.scalar(
            select(TenantDatabasePlacement)
            .where(TenantDatabasePlacement.id == operation.placement_id)
            .with_for_update()
        )
        if operation.operation_type == "decommission" and "database_cluster_id" not in operation.payload:
            required_placement_status = "deleting"
        else:
            required_placement_status = "ready"
        if placement is None or placement.status != required_placement_status:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "tdm_placement_not_retryable",
                    "message": "Состояние Tenant DB не позволяет безопасно повторить операцию.",
                },
            )
        operation.status = "queued"
        operation.attempt_count = 0
        operation.available_at = datetime.now(UTC)
        operation.started_at = None
        operation.completed_at = None
        operation.lease_owner = None
        operation.lease_expires_at = None
        operation.error_code = None
        operation.error_message = None
        operation.result = None
        await identity_audit_recorder.record(
            session,
            "tdm.operation.retried",
            actor_id=actor.id,
            tenant_id=operation.tenant_id,
            details={"operation_id": str(operation.id), "operation_type": operation.operation_type},
        )
        return TDMOperationResponse.from_operation(operation)


@router.post(
    "/operations/{operation_id}/cancel",
    response_model=TDMOperationResponse,
    summary="Отменить ещё не начатую операцию TDM",
)
async def cancel_tdm_operation(
    operation_id: UUID,
    actor: Annotated[User, Depends(require_platform_operator)],
    session: Annotated[AsyncSession, Depends(get_core_db_session)],
) -> TDMOperationResponse:
    async with session.begin():
        operation = await session.scalar(
            select(TenantDatabaseOperation)
            .where(TenantDatabaseOperation.id == operation_id)
            .with_for_update()
        )
        if operation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "tdm_operation_not_found", "message": "Операция TDM не найдена."},
            )
        if operation.status not in {"queued", "retry"} or operation.operation_type not in {
            "validate", "backup", "restore", "move", "decommission"
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "tdm_operation_not_cancellable",
                    "message": "Можно отменить только ожидающую операцию, которая ещё не выполняется.",
                },
            )
        operation.status = "cancelled"
        operation.completed_at = datetime.now(UTC)
        if operation.operation_type == "decommission":
            placement = await session.scalar(
                select(TenantDatabasePlacement)
                .where(TenantDatabasePlacement.id == operation.placement_id)
                .with_for_update()
            )
            if placement is not None and placement.status == "deleting":
                placement.status = "ready"
        operation.lease_owner = None
        operation.lease_expires_at = None
        await identity_audit_recorder.record(
            session,
            "tdm.operation.cancelled",
            actor_id=actor.id,
            tenant_id=operation.tenant_id,
            details={"operation_id": str(operation.id), "operation_type": operation.operation_type},
        )
        return TDMOperationResponse.from_operation(operation)

async def _require_verified_backup(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    placement_id: UUID,
    backup_operation_id: UUID,
    allow_move: bool = False,
) -> TenantDatabaseOperation:
    operation = await session.scalar(
        select(TenantDatabaseOperation)
        .where(TenantDatabaseOperation.id == backup_operation_id)
        .with_for_update()
    )
    allowed_types = {"backup", "move"} if allow_move else {"backup"}
    if (
        operation is None
        or operation.tenant_id != tenant_id
        or operation.placement_id != placement_id
        or operation.operation_type not in allowed_types
        or operation.status != "succeeded"
        or not isinstance(operation.result, dict)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "tdm_backup_not_verified",
                "message": "Требуется успешно завершённая резервная копия этого размещения.",
            },
        )
    result = dict(operation.result)
    artifact_fields = (
        ("object_key", "sha256", "database_instance_id")
        if operation.operation_type == "backup"
        else ("backup_object_key", "backup_sha256", "backup_database_instance_id")
    )
    if any(not isinstance(result.get(field), str) or not result[field] for field in artifact_fields):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "tdm_backup_artifact_incomplete",
                "message": "Операция резервного копирования не содержит проверяемые метаданные артефакта.",
            },
        )
    return operation


@router.get(
    "/access",
    summary="Проверить административный доступ TDM",
)
async def get_tdm_admin_access(
    _actor: Annotated[User, Depends(require_platform_operator)],
) -> dict[str, bool]:
    return {"is_platform_operator": True}
