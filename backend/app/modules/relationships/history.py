"""Публичная история lifecycle и безопасное восстановление generic-связей."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.product_registry.service import ensure_product_active
from app.modules.relationships import service as relationships_service
from app.modules.relationships.definitions import get_definition
from app.modules.relationships.lifecycle import ENDPOINT_DELETED_REASON
from app.modules.relationships.models import ProductRelationship, RelationshipLifecycleEvent
from app.modules.relationships.providers import get_provider
from app.modules.relationships.schemas import (
    EntityReference,
    RelationshipLifecycleHistoryResponse,
    RelationshipResponse,
)


def _event_reference(event: RelationshipLifecycleEvent, side: str) -> EntityReference:
    return EntityReference(
        product_code=getattr(event, f"{side}_product"),
        entity_type=getattr(event, f"{side}_type"),
        entity_id=getattr(event, f"{side}_id"),
    )


async def list_lifecycle_history(
    session: AsyncSession,
    context: TenantContext,
    reference: EntityReference,
    query: ListQuery,
) -> tuple[list[RelationshipLifecycleHistoryResponse], int]:
    """Возвращает только историю, доступную пользователю с обеих сторон отношения."""
    await ensure_product_active(session, context.tenant_id, reference.product_code)
    root_provider = get_provider(reference)
    if root_provider is None or not root_provider.can_view(context.role_code):
        return [], 0
    await root_provider.get_preview(session, context.tenant_id, reference)

    endpoint_filter = or_(
        (
            (RelationshipLifecycleEvent.source_product == reference.product_code)
            & (RelationshipLifecycleEvent.source_type == reference.entity_type)
            & (RelationshipLifecycleEvent.source_id == reference.entity_id)
        ),
        (
            (RelationshipLifecycleEvent.target_product == reference.product_code)
            & (RelationshipLifecycleEvent.target_type == reference.entity_type)
            & (RelationshipLifecycleEvent.target_id == reference.entity_id)
        ),
    )
    rows = list(
        await session.scalars(
            select(RelationshipLifecycleEvent)
            .where(
                RelationshipLifecycleEvent.tenant_id == context.tenant_id,
                endpoint_filter,
            )
            .order_by(
                RelationshipLifecycleEvent.occurred_at.desc(),
                RelationshipLifecycleEvent.id.desc(),
            )
        )
    )

    visible: list[RelationshipLifecycleHistoryResponse] = []
    for event in rows:
        source_ref = _event_reference(event, "source")
        target_ref = _event_reference(event, "target")
        try:
            await ensure_product_active(session, context.tenant_id, source_ref.product_code)
            await ensure_product_active(session, context.tenant_id, target_ref.product_code)
            if event.endpoint_side == "source":
                source = relationships_service._tombstone_preview(context, event.endpoint_snapshot)
                target = await relationships_service._resolve_preview(
                    session, context, target_ref, manage=False
                )
            else:
                source = await relationships_service._resolve_preview(
                    session, context, source_ref, manage=False
                )
                target = relationships_service._tombstone_preview(context, event.endpoint_snapshot)
        except (HTTPException, ValueError):
            # История не раскрывает отношения, если вторая сторона недоступна.
            continue

        definition = get_definition(event.relation_code)
        can_restore = False
        if (
            event.relationship_id is not None
            and definition is not None
            and definition.storage == "generic"
            and await relationships_service._policy_enabled(
                session, context.tenant_id, event.relation_code
            )
        ):
            current_source = None
            current_target = None
            try:
                current_source = await relationships_service._resolve_preview(
                    session, context, source_ref, manage=False
                )
                current_target = await relationships_service._resolve_preview(
                    session, context, target_ref, manage=False
                )
            except HTTPException:
                pass
            row = await session.scalar(
                select(ProductRelationship).where(
                    ProductRelationship.id == event.relationship_id,
                    ProductRelationship.tenant_id == context.tenant_id,
                )
            )
            can_restore = (
                row is not None
                and (
                    row.deleted_at is not None
                    or row.source_deleted_at is not None
                    or row.target_deleted_at is not None
                )
                and current_source is not None
                and current_target is not None
                and current_source.lifecycle_state == "active"
                and current_target.lifecycle_state == "active"
            )

        visible.append(
            RelationshipLifecycleHistoryResponse(
                id=event.id,
                operation_id=event.operation_id,
                relationship_id=event.relationship_id,
                relation_code=event.relation_code,
                definition_version=event.definition_version,
                storage=definition.storage if definition is not None else None,
                source=source,
                target=target,
                endpoint_side=event.endpoint_side,
                policy=event.policy,
                reason=event.reason,
                actor_id=event.actor_id,
                occurred_at=event.occurred_at,
                can_restore=can_restore,
            )
        )

    total = len(visible)
    return visible[query.offset : query.offset + query.limit], total


async def restore_relationship(
    session: AsyncSession,
    context: TenantContext,
    relationship_id: UUID,
) -> RelationshipResponse:
    """Восстанавливает generic-связь только после восстановления обоих endpoint продуктами."""
    row = await session.scalar(
        select(ProductRelationship)
        .where(
            ProductRelationship.id == relationship_id,
            ProductRelationship.tenant_id == context.tenant_id,
        )
        .with_for_update()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "relationship_not_found", "message": "Связь не найдена."},
        )

    definition = get_definition(row.relation_code)
    if definition is None or definition.storage != "generic":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_restore_not_supported",
                "message": "Восстановление этого типа связи выполняет продукт-владелец.",
            },
        )
    if row.definition_version != definition.definition_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_definition_version_unsupported",
                "message": (
                    "Версия определения связи изменилась; автоматическое восстановление запрещено."
                ),
            },
        )
    if not await relationships_service._policy_enabled(
        session, context.tenant_id, row.relation_code
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "relationship_policy_denied",
                "message": "Этот тип взаимодействия отключён для организации.",
            },
        )
    if row.deleted_at is None and row.source_deleted_at is None and row.target_deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_already_active",
                "message": "Связь уже активна.",
            },
        )

    lifecycle_event = await session.scalar(
        select(RelationshipLifecycleEvent.id)
        .where(
            RelationshipLifecycleEvent.tenant_id == context.tenant_id,
            RelationshipLifecycleEvent.relationship_id == row.id,
            RelationshipLifecycleEvent.reason == ENDPOINT_DELETED_REASON,
        )
        .limit(1)
    )
    if lifecycle_event is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_restore_not_supported",
                "message": "Для этой связи нет подтверждённого события удаления endpoint.",
            },
        )

    source_ref = EntityReference(
        product_code=row.source_product,
        entity_type=row.source_type,
        entity_id=row.source_id,
    )
    target_ref = EntityReference(
        product_code=row.target_product,
        entity_type=row.target_type,
        entity_id=row.target_id,
    )
    for reference in sorted(
        (source_ref, target_ref),
        key=lambda item: (item.product_code, item.entity_type, str(item.entity_id)),
    ):
        provider = get_provider(reference)
        if provider is None or not provider.can_manage(context.role_code):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "relationship_endpoint_forbidden",
                    "message": "Один из объектов недоступен.",
                },
            )
        try:
            await provider.lock(session, context.tenant_id, reference)
        except HTTPException as exc:
            if exc.status_code == status.HTTP_404_NOT_FOUND:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "relationship_endpoint_not_restored",
                        "message": (
                            "Сначала восстановите оба объекта средствами продуктов-владельцев."
                        ),
                    },
                ) from exc
            raise

    source = await relationships_service._resolve_preview(session, context, source_ref, manage=True)
    target = await relationships_service._resolve_preview(session, context, target_ref, manage=True)
    if source.lifecycle_state != "active" or target.lifecycle_state != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_endpoint_not_restored",
                "message": "Сначала восстановите оба объекта средствами продуктов-владельцев.",
            },
        )

    duplicate = await session.scalar(
        select(ProductRelationship.id).where(
            ProductRelationship.tenant_id == context.tenant_id,
            ProductRelationship.id != row.id,
            ProductRelationship.relation_code == row.relation_code,
            ProductRelationship.source_product == row.source_product,
            ProductRelationship.source_type == row.source_type,
            ProductRelationship.source_id == row.source_id,
            ProductRelationship.target_product == row.target_product,
            ProductRelationship.target_type == row.target_type,
            ProductRelationship.target_id == row.target_id,
            ProductRelationship.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_duplicate",
                "message": "Активная связь с такой парой объектов уже существует.",
            },
        )

    if row.deleted_at is not None:
        await relationships_service._lock_cardinality_slots(
            session,
            context,
            row.relation_code,
            source_ref,
            target_ref,
            definition.source_max,
            definition.target_max,
        )
        for side, maximum, conditions in (
            (
                "source",
                definition.source_max,
                (
                    ProductRelationship.source_product == row.source_product,
                    ProductRelationship.source_type == row.source_type,
                    ProductRelationship.source_id == row.source_id,
                ),
            ),
            (
                "target",
                definition.target_max,
                (
                    ProductRelationship.target_product == row.target_product,
                    ProductRelationship.target_type == row.target_type,
                    ProductRelationship.target_id == row.target_id,
                ),
            ),
        ):
            if maximum is None:
                continue
            occupied = await session.scalar(
                select(func.count())
                .select_from(ProductRelationship)
                .where(
                    ProductRelationship.tenant_id == context.tenant_id,
                    ProductRelationship.relation_code == row.relation_code,
                    ProductRelationship.deleted_at.is_(None),
                    *conditions,
                )
            )
            if (occupied or 0) >= maximum:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "relationship_cardinality_exceeded",
                        "message": "После восстановления будет превышена кратность связи.",
                        "endpoint": side,
                        "maximum": maximum,
                    },
                )

    row.deleted_at = None
    row.deleted_by = None
    row.source_deleted_at = None
    row.target_deleted_at = None
    row.source_snapshot = None
    row.target_snapshot = None
    await audit_service.record(
        session,
        "relationship.restored",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "relationship_id": str(row.id),
            "relation_code": row.relation_code,
            "source": {
                "product_code": row.source_product,
                "entity_type": row.source_type,
                "entity_id": str(row.source_id),
            },
            "target": {
                "product_code": row.target_product,
                "entity_type": row.target_type,
                "entity_id": str(row.target_id),
            },
        },
    )
    await session.commit()
    await session.refresh(row)
    return relationships_service._relationship_response(row, source, target)
