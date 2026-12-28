"""Транзакционная обработка lifecycle отношений перед удалением endpoint."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.events.service import publish_event
from app.modules.relationships.definitions import RelationshipDefinition, get_definition
from app.modules.relationships.models import ProductRelationship, RelationshipLifecycleEvent

if TYPE_CHECKING:
    from app.modules.relationships.providers import TypedRelationshipRecord
from app.modules.relationships.schemas import EntityReference

SNAPSHOT_SCHEMA_VERSION = 1
ENDPOINT_DELETED_REASON = "endpoint_deleted"


def _snapshot(reference: EntityReference, display_name: str) -> dict[str, object]:
    """Минимальный allowlist: идентичность endpoint и отображаемое имя."""
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "product_code": reference.product_code,
        "entity_type": reference.entity_type,
        "entity_id": str(reference.entity_id),
        "display_name": display_name,
    }


def _typed_side(record: TypedRelationshipRecord, reference: EntityReference) -> str:
    if record.source == reference:
        return "source"
    if record.target == reference:
        return "target"
    raise ValueError("Provider returned a relationship unrelated to the requested endpoint")


def _policy_for(definition: RelationshipDefinition, side: str) -> str:
    attribute = "source_delete_policy" if side == "source" else "target_delete_policy"
    return str(getattr(definition, attribute))


def _restricted_error(reference: EntityReference, count: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "relationship_lifecycle_restricted",
            "message": "Удаление объекта запрещено правилами связанных отношений.",
            "endpoint_type": reference.entity_type,
            "blocked_count": count,
        },
    )


def _event(
    *,
    operation_id: UUID,
    tenant_id: UUID,
    relation_code: str,
    definition_version: int,
    source: EntityReference,
    target: EntityReference,
    side: str,
    policy: str,
    snapshot: dict[str, object],
    metadata: dict[str, object] | None,
    actor_id: UUID,
    relationship_id: UUID | None = None,
) -> RelationshipLifecycleEvent:
    return RelationshipLifecycleEvent(
        operation_id=operation_id,
        relationship_id=relationship_id,
        tenant_id=tenant_id,
        relation_code=relation_code,
        definition_version=definition_version,
        source_product=source.product_code,
        source_type=source.entity_type,
        source_id=source.entity_id,
        target_product=target.product_code,
        target_type=target.entity_type,
        target_id=target.entity_id,
        endpoint_side=side,
        policy=policy,
        snapshot_schema_version=SNAPSHOT_SCHEMA_VERSION,
        endpoint_snapshot=snapshot,
        metadata_json=metadata or {},
        reason=ENDPOINT_DELETED_REASON,
        actor_id=actor_id,
    )


async def prepare_endpoint_deletion(
    session: AsyncSession,
    context: TenantContext,
    reference: EntityReference,
) -> dict[str, int]:
    """Проверяет lifecycle policy и сохраняет историю в текущей транзакции.

    Функция не выполняет commit: физическое удаление endpoint, его аудит и
    история отношений должны фиксироваться атомарно вызывающим продуктовым сервисом.
    """
    from app.modules.relationships.providers import get_provider

    provider = get_provider(reference)
    if provider is None:
        return {"typed": 0, "generic": 0}
    await provider.lock(session, context.tenant_id, reference)
    preview = await provider.get_preview(session, context.tenant_id, reference)
    snapshot = _snapshot(reference, preview.display_name)

    typed_records = await provider.list_typed_relationships(
        session, context.tenant_id, reference, "both"
    )
    generic_rows = list(
        await session.scalars(
            select(ProductRelationship)
            .where(
                ProductRelationship.tenant_id == context.tenant_id,
                ProductRelationship.deleted_at.is_(None),
                or_(
                    (
                        (ProductRelationship.source_product == reference.product_code)
                        & (ProductRelationship.source_type == reference.entity_type)
                        & (ProductRelationship.source_id == reference.entity_id)
                    ),
                    (
                        (ProductRelationship.target_product == reference.product_code)
                        & (ProductRelationship.target_type == reference.entity_type)
                        & (ProductRelationship.target_id == reference.entity_id)
                    ),
                ),
            )
            .order_by(ProductRelationship.id)
            .with_for_update()
        )
    )

    typed_actions: list[tuple[TypedRelationshipRecord, str, RelationshipDefinition, str]] = []
    generic_actions: list[tuple[ProductRelationship, str, RelationshipDefinition, str]] = []
    blocked = 0

    for record in typed_records:
        side = _typed_side(record, reference)
        definition = get_definition(record.relation_code)
        if definition is None or definition.storage != "typed":
            blocked += 1
            continue
        policy = _policy_for(definition, side)
        if policy == "restrict":
            blocked += 1
        typed_actions.append((record, side, definition, policy))

    for row in generic_rows:
        side = (
            "source"
            if (
                row.source_product == reference.product_code
                and row.source_type == reference.entity_type
                and row.source_id == reference.entity_id
            )
            else "target"
        )
        definition = get_definition(row.relation_code)
        if definition is None or definition.storage != "generic":
            blocked += 1
            continue
        policy = _policy_for(definition, side)
        if policy == "restrict":
            blocked += 1
        generic_actions.append((row, side, definition, policy))

    if blocked:
        raise _restricted_error(reference, blocked)

    now = datetime.now(UTC)
    operation_id = uuid4()
    for record, side, definition, policy in typed_actions:
        session.add(
            _event(
                operation_id=operation_id,
                tenant_id=context.tenant_id,
                relation_code=record.relation_code,
                definition_version=definition.definition_version,
                source=record.source,
                target=record.target,
                side=side,
                policy=policy,
                snapshot=snapshot,
                metadata=record.metadata,
                actor_id=context.user_id,
            )
        )

    for row, side, _definition, policy in generic_actions:
        if side == "source":
            row.source_deleted_at = now
            row.source_snapshot = snapshot
            source = EntityReference(
                product_code=row.source_product,
                entity_type=row.source_type,
                entity_id=row.source_id,
            )
            target = EntityReference(
                product_code=row.target_product,
                entity_type=row.target_type,
                entity_id=row.target_id,
            )
        else:
            row.target_deleted_at = now
            row.target_snapshot = snapshot
            source = EntityReference(
                product_code=row.source_product,
                entity_type=row.source_type,
                entity_id=row.source_id,
            )
            target = EntityReference(
                product_code=row.target_product,
                entity_type=row.target_type,
                entity_id=row.target_id,
            )
        if policy == "detach":
            row.deleted_at = now
            row.deleted_by = context.user_id
        session.add(
            _event(
                operation_id=operation_id,
                tenant_id=context.tenant_id,
                relation_code=row.relation_code,
                definition_version=row.definition_version,
                source=source,
                target=target,
                side=side,
                policy=policy,
                snapshot=snapshot,
                metadata=row.metadata_json,
                actor_id=context.user_id,
                relationship_id=row.id,
            )
        )

    await audit_service.record(
        session,
        "relationship.endpoint_lifecycle",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "operation_id": str(operation_id),
            "endpoint": {
                "product_code": reference.product_code,
                "entity_type": reference.entity_type,
                "entity_id": str(reference.entity_id),
            },
            "typed_count": len(typed_actions),
            "generic_count": len(generic_actions),
        },
    )
    await publish_event(
        session,
        tenant_id=context.tenant_id,
        event_type="entity.deleted",
        producer=reference.product_code,
        payload={
            "product_code": reference.product_code,
            "entity_type": reference.entity_type,
            "entity_id": str(reference.entity_id),
            "typed_relationships": len(typed_actions),
            "generic_relationships": len(generic_actions),
        },
    )
    await session.flush()
    return {"typed": len(typed_actions), "generic": len(generic_actions)}
