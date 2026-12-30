from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.events.service import publish_event
from app.modules.product_registry.service import ensure_product_active
from app.modules.relationships.definitions import get_definition, list_definitions
from app.modules.relationships.models import ProductRelationship, TenantRelationshipPolicy
from app.modules.relationships.providers import get_provider
from app.modules.relationships.schemas import (
    EntityPreview,
    EntityReference,
    RelationshipCreate,
    RelationshipDefinitionResponse,
    RelationshipPolicyResponse,
    RelationshipResponse,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_RELATIONSHIP_MANAGE,
    PERMISSION_RELATIONSHIP_POLICY_MANAGE,
    has_permission,
)


def _tombstone_preview(context: TenantContext, snapshot: dict[str, object] | None) -> EntityPreview:
    if snapshot is None or snapshot.get("schema_version") != 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "relationship_endpoint_not_found", "message": "Объект недоступен."},
        )
    reference = EntityReference(
        product_code=str(snapshot.get("product_code", "")),
        entity_type=str(snapshot.get("entity_type", "")),
        entity_id=UUID(str(snapshot.get("entity_id", ""))),
    )
    provider = get_provider(reference)
    if provider is None or not provider.can_view(context.role_code):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "relationship_endpoint_not_found", "message": "Объект недоступен."},
        )
    return EntityPreview(
        product_code=reference.product_code,
        entity_type=reference.entity_type,
        entity_id=reference.entity_id,
        display_name=str(snapshot.get("display_name", "Удалённый объект")),
        route_key="",
        lifecycle_state="deleted",
    )


def _relationship_response(
    row: ProductRelationship, source: EntityPreview, target: EntityPreview
) -> RelationshipResponse:
    return RelationshipResponse(
        id=row.id,
        relation_code=row.relation_code,
        storage="generic",
        definition_version=row.definition_version,
        source=source,
        target=target,
        metadata=row.metadata_json,
        created_at=row.created_at,
        created_by=row.created_by,
    )


async def _policy_enabled(session: AsyncSession, tenant_id: UUID, relation_code: str) -> bool:
    policy = await session.get(TenantRelationshipPolicy, (tenant_id, relation_code))
    return policy.is_enabled if policy is not None else False


async def _resolve_preview(
    session: AsyncSession,
    context: TenantContext,
    reference: EntityReference,
    *,
    manage: bool,
) -> EntityPreview:
    await ensure_product_active(session, context.tenant_id, reference.product_code)
    provider = get_provider(reference)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "relationship_endpoint_not_found", "message": "Объект не найден."},
        )
    allowed = (
        provider.can_manage(context.role_code) if manage else provider.can_view(context.role_code)
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "relationship_endpoint_forbidden", "message": "Объект недоступен."},
        )
    return await provider.get_preview(session, context.tenant_id, reference)


async def _list_typed_relationships(
    session: AsyncSession,
    context: TenantContext,
    reference: EntityReference,
    relation_code: str | None,
    direction: str,
) -> tuple[list[RelationshipResponse], int]:
    provider = get_provider(reference)
    if provider is None:
        return [], 0

    records = await provider.list_typed_relationships(
        session, context.tenant_id, reference, direction
    )
    result: list[RelationshipResponse] = []
    for record in records:
        if relation_code is not None and record.relation_code != relation_code:
            continue
        if not await _policy_enabled(session, context.tenant_id, record.relation_code):
            continue
        definition = get_definition(record.relation_code)
        if definition is None or definition.storage != "typed":
            continue
        try:
            source = await _resolve_preview(session, context, record.source, manage=False)
            target = await _resolve_preview(session, context, record.target, manage=False)
        except HTTPException:
            # Скрываем отношение целиком, если одна из сторон недоступна.
            continue
        result.append(
            RelationshipResponse(
                id=None,
                relation_code=record.relation_code,
                storage="typed",
                definition_version=definition.definition_version,
                source=source,
                target=target,
                metadata=record.metadata or {},
                created_at=record.created_at,
                created_by=record.created_by,
            )
        )
    return result, len(result)


async def list_relationships(
    session: AsyncSession,
    context: TenantContext,
    reference: EntityReference,
    query: ListQuery,
    relation_code: str | None = None,
    direction: str = "both",
) -> tuple[list[RelationshipResponse], int]:
    await ensure_product_active(session, context.tenant_id, reference.product_code)
    provider = get_provider(reference)
    if provider is None or not provider.can_view(context.role_code):
        return [], 0
    await provider.get_preview(session, context.tenant_id, reference)

    typed_items, typed_total = await _list_typed_relationships(
        session, context, reference, relation_code, direction
    )

    generic_items: list[RelationshipResponse] = []
    generic_total = 0
    eligible_definitions = [
        definition
        for definition in list_definitions()
        if definition.storage == "generic"
        and (relation_code is None or definition.relation_code == relation_code)
        and (
            (
                direction in ("outgoing", "both")
                and definition.source_product == reference.product_code
                and definition.source_type == reference.entity_type
            )
            or (
                direction in ("incoming", "both")
                and definition.target_product == reference.product_code
                and definition.target_type == reference.entity_type
            )
        )
    ]
    eligible_codes = [definition.relation_code for definition in eligible_definitions]
    if eligible_codes:
        conditions = [
            ProductRelationship.tenant_id == context.tenant_id,
            ProductRelationship.deleted_at.is_(None),
            ProductRelationship.relation_code.in_(eligible_codes),
        ]
        outgoing = (
            (ProductRelationship.source_product == reference.product_code)
            & (ProductRelationship.source_type == reference.entity_type)
            & (ProductRelationship.source_id == reference.entity_id)
        )
        incoming = (
            (ProductRelationship.target_product == reference.product_code)
            & (ProductRelationship.target_type == reference.entity_type)
            & (ProductRelationship.target_id == reference.entity_id)
        )
        if direction == "outgoing":
            conditions.append(outgoing)
        elif direction == "incoming":
            conditions.append(incoming)
        else:
            conditions.append(outgoing | incoming)

        statement = (
            select(ProductRelationship)
            .where(*conditions)
            .order_by(ProductRelationship.created_at.desc(), ProductRelationship.id)
        )
        rows = list(await session.scalars(statement))
        for row in rows:
            if not await _policy_enabled(session, context.tenant_id, row.relation_code):
                continue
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
            try:
                source = (
                    _tombstone_preview(context, row.source_snapshot)
                    if row.source_deleted_at is not None
                    else await _resolve_preview(session, context, source_ref, manage=False)
                )
                target = (
                    _tombstone_preview(context, row.target_snapshot)
                    if row.target_deleted_at is not None
                    else await _resolve_preview(session, context, target_ref, manage=False)
                )
            except (HTTPException, ValueError):
                # Не раскрываем факт связи, если endpoint или его snapshot недоступен.
                continue
            generic_items.append(_relationship_response(row, source, target))
        generic_total = len(generic_items)

    combined = sorted(
        [*typed_items, *generic_items],
        key=lambda item: (
            item.created_at,
            str(item.id) if item.id is not None else "",
        ),
        reverse=True,
    )
    return combined[query.offset : query.offset + query.limit], typed_total + generic_total


async def _lock_cardinality_slots(
    session: AsyncSession,
    context: TenantContext,
    relation_code: str,
    source: EntityReference,
    target: EntityReference,
    source_max: int | None,
    target_max: int | None,
) -> None:
    # Отдельная блокировка пары делает проверку дублей атомарной даже при
    # одновременном создании одинаковой связи из разных запросов.
    keys = [
        (
            f"{context.tenant_id}:{relation_code}:pair:"
            f"{source.product_code}:{source.entity_type}:{source.entity_id}:"
            f"{target.product_code}:{target.entity_type}:{target.entity_id}"
        )
    ]
    if source_max is not None:
        keys.append(
            f"{context.tenant_id}:{relation_code}:source:{source.product_code}:{source.entity_type}:{source.entity_id}"
        )
    if target_max is not None:
        keys.append(
            f"{context.tenant_id}:{relation_code}:target:{target.product_code}:{target.entity_type}:{target.entity_id}"
        )
    for key in sorted(set(keys)):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": key},
        )


async def create_relationship(
    session: AsyncSession, context: TenantContext, data: RelationshipCreate, *, commit: bool = True
) -> RelationshipResponse:
    definition = get_definition(data.relation_code)
    if definition is None or definition.storage != "generic":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "relationship_definition_not_found",
                "message": "Тип отношения не найден.",
            },
        )
    if (
        data.source.product_code != definition.source_product
        or data.source.entity_type != definition.source_type
        or data.target.product_code != definition.target_product
        or data.target.entity_type != definition.target_type
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "relationship_endpoint_type_invalid",
                "message": "Типы объектов не соответствуют определению отношения.",
            },
        )
    if not await _policy_enabled(session, context.tenant_id, data.relation_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "relationship_policy_denied",
                "message": "Этот тип взаимодействия отключён для организации.",
            },
        )

    unexpected_metadata = set(data.metadata) - definition.metadata_fields
    if unexpected_metadata:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "relationship_metadata_invalid",
                "message": "Переданы недопустимые атрибуты отношения.",
            },
        )

    # Блокируем endpoints в стабильном порядке: delete и create используют один контракт.
    for reference in sorted(
        (data.source, data.target),
        key=lambda item: (
            item.product_code,
            item.entity_type,
            str(item.entity_id),
        ),
    ):
        endpoint_provider = get_provider(reference)
        if endpoint_provider is not None:
            if not endpoint_provider.can_manage(context.role_code):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail={
                        "code": "relationship_endpoint_forbidden",
                        "message": "Объект недоступен.",
                    },
                )
            await endpoint_provider.lock(session, context.tenant_id, reference)

    source = await _resolve_preview(session, context, data.source, manage=True)
    target = await _resolve_preview(session, context, data.target, manage=True)
    if source.lifecycle_state == "archived" or target.lifecycle_state == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_endpoint_archived",
                "message": "Нельзя создавать новые связи с архивным объектом.",
            },
        )
    if (
        data.source.product_code == data.target.product_code
        and data.source.entity_type == data.target.entity_type
        and data.source.entity_id == data.target.entity_id
        and not definition.allow_self_reference
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "relationship_self_reference",
                "message": "Объект не может быть связан сам с собой.",
            },
        )

    await _lock_cardinality_slots(
        session,
        context,
        definition.relation_code,
        data.source,
        data.target,
        definition.source_max,
        definition.target_max,
    )

    duplicate = await session.scalar(
        select(ProductRelationship.id).where(
            ProductRelationship.tenant_id == context.tenant_id,
            ProductRelationship.relation_code == definition.relation_code,
            ProductRelationship.source_product == data.source.product_code,
            ProductRelationship.source_type == data.source.entity_type,
            ProductRelationship.source_id == data.source.entity_id,
            ProductRelationship.target_product == data.target.product_code,
            ProductRelationship.target_type == data.target.entity_type,
            ProductRelationship.target_id == data.target.entity_id,
            ProductRelationship.deleted_at.is_(None),
        )
    )
    if duplicate is not None and not definition.allow_duplicates:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "relationship_duplicate", "message": "Такая связь уже существует."},
        )

    cardinality_slots = (
        (
            "source",
            definition.source_max,
            ProductRelationship.source_product == data.source.product_code,
            ProductRelationship.source_type == data.source.entity_type,
            ProductRelationship.source_id == data.source.entity_id,
        ),
        (
            "target",
            definition.target_max,
            ProductRelationship.target_product == data.target.product_code,
            ProductRelationship.target_type == data.target.entity_type,
            ProductRelationship.target_id == data.target.entity_id,
        ),
    )
    for endpoint_name, maximum, *endpoint_conditions in cardinality_slots:
        if maximum is None:
            continue
        occupied = await session.scalar(
            select(func.count())
            .select_from(ProductRelationship)
            .where(
                ProductRelationship.tenant_id == context.tenant_id,
                ProductRelationship.relation_code == definition.relation_code,
                ProductRelationship.deleted_at.is_(None),
                *endpoint_conditions,
            )
        )
        if (occupied or 0) >= maximum:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "relationship_cardinality_exceeded",
                    "message": "Достигнуто максимальное количество связей для объекта.",
                    "endpoint": endpoint_name,
                    "maximum": maximum,
                },
            )

    row = ProductRelationship(
        id=uuid4(),
        tenant_id=context.tenant_id,
        relation_code=definition.relation_code,
        definition_version=definition.definition_version,
        source_product=data.source.product_code,
        source_type=data.source.entity_type,
        source_id=data.source.entity_id,
        target_product=data.target.product_code,
        target_type=data.target.entity_type,
        target_id=data.target.entity_id,
        metadata_json=data.metadata,
        created_by=context.user_id,
    )
    session.add(row)
    await audit_service.record(
        session,
        "relationship.created",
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
    await publish_event(
        session,
        tenant_id=context.tenant_id,
        event_type="relationship.created",
        producer="platform.relationships",
        payload={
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
    # Составные операции продуктов сохраняют объект и связь одной внешней транзакцией.
    if commit:
        await session.commit()
    else:
        await session.flush()
    await session.refresh(row)
    return _relationship_response(row, source, target)


async def delete_relationship(
    session: AsyncSession, context: TenantContext, relationship_id: UUID
) -> None:
    row = await session.scalar(
        select(ProductRelationship).where(
            ProductRelationship.id == relationship_id,
            ProductRelationship.tenant_id == context.tenant_id,
            ProductRelationship.deleted_at.is_(None),
        )
    )
    if row is None:
        return
    if not await _policy_enabled(session, context.tenant_id, row.relation_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "relationship_policy_denied",
                "message": "Этот тип взаимодействия отключён для организации.",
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
    await _resolve_preview(session, context, source_ref, manage=True)
    await _resolve_preview(session, context, target_ref, manage=True)
    row.deleted_at = datetime.now(UTC)
    row.deleted_by = context.user_id
    await audit_service.record(
        session,
        "relationship.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"relationship_id": str(row.id), "relation_code": row.relation_code},
    )
    await publish_event(
        session,
        tenant_id=context.tenant_id,
        event_type="relationship.deleted",
        producer="platform.relationships",
        payload={"relationship_id": str(row.id), "relation_code": row.relation_code},
    )
    await session.commit()


async def list_relationship_definitions(
    session: AsyncSession, context: TenantContext, reference: EntityReference
) -> list[RelationshipDefinitionResponse]:
    await ensure_product_active(session, context.tenant_id, reference.product_code)
    provider = get_provider(reference)
    if provider is None or not provider.can_view(context.role_code):
        return []
    await provider.get_preview(session, context.tenant_id, reference)
    result: list[RelationshipDefinitionResponse] = []
    for definition in list_definitions():
        try:
            await ensure_product_active(session, context.tenant_id, definition.source_product)
            await ensure_product_active(session, context.tenant_id, definition.target_product)
        except HTTPException:
            continue
        is_source = (
            definition.source_product == reference.product_code
            and definition.source_type == reference.entity_type
        )
        is_target = (
            definition.target_product == reference.product_code
            and definition.target_type == reference.entity_type
        )
        if not (is_source or is_target):
            continue
        result.append(
            RelationshipDefinitionResponse(
                relation_code=definition.relation_code,
                definition_version=definition.definition_version,
                source_product=definition.source_product,
                source_type=definition.source_type,
                target_product=definition.target_product,
                target_type=definition.target_type,
                source_label=definition.source_label,
                target_label=definition.target_label,
                storage=definition.storage,
                source_max=definition.source_max,
                target_max=definition.target_max,
                source_delete_policy=definition.source_delete_policy,
                target_delete_policy=definition.target_delete_policy,
                enabled=await _policy_enabled(session, context.tenant_id, definition.relation_code),
                can_manage=(
                    has_permission(context.role_code, PERMISSION_RELATIONSHIP_MANAGE)
                    and (
                        source_provider := get_provider(
                            EntityReference(
                                product_code=definition.source_product,
                                entity_type=definition.source_type,
                                entity_id=reference.entity_id,
                            )
                        )
                    )
                    is not None
                    and source_provider.can_manage(context.role_code)
                    and (
                        target_provider := get_provider(
                            EntityReference(
                                product_code=definition.target_product,
                                entity_type=definition.target_type,
                                entity_id=reference.entity_id,
                            )
                        )
                    )
                    is not None
                    and target_provider.can_manage(context.role_code)
                ),
                can_manage_policy=has_permission(
                    context.role_code, PERMISSION_RELATIONSHIP_POLICY_MANAGE
                ),
            )
        )
    return result


async def list_relationship_policies(
    session: AsyncSession, context: TenantContext
) -> list[RelationshipPolicyResponse]:
    result: list[RelationshipPolicyResponse] = []
    for definition in list_definitions():
        try:
            await ensure_product_active(session, context.tenant_id, definition.source_product)
            await ensure_product_active(session, context.tenant_id, definition.target_product)
        except HTTPException:
            continue
        result.append(
            RelationshipPolicyResponse(
                relation_code=definition.relation_code,
                is_enabled=await _policy_enabled(
                    session, context.tenant_id, definition.relation_code
                ),
            )
        )
    return result


async def update_relationship_policy(
    session: AsyncSession,
    context: TenantContext,
    relation_code: str,
    is_enabled: bool,
) -> RelationshipPolicyResponse:
    definition = get_definition(relation_code)
    if definition is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "relationship_definition_not_found",
                "message": "Тип отношения не найден.",
            },
        )
    await ensure_product_active(session, context.tenant_id, definition.source_product)
    await ensure_product_active(session, context.tenant_id, definition.target_product)
    if definition.storage == "typed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "relationship_policy_managed_by_product",
                "message": "Политику фиксированной доменной связи нельзя отключить отдельно.",
            },
        )
    if is_enabled:
        for reference in (
            EntityReference(
                product_code=definition.source_product,
                entity_type=definition.source_type,
                entity_id=UUID(int=0),
            ),
            EntityReference(
                product_code=definition.target_product,
                entity_type=definition.target_type,
                entity_id=UUID(int=0),
            ),
        ):
            if get_provider(reference) is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "relationship_not_available",
                        "message": "Один из продуктов не предоставляет необходимый контракт.",
                    },
                )
    statement = (
        insert(TenantRelationshipPolicy)
        .values(
            tenant_id=context.tenant_id,
            relation_code=relation_code,
            is_enabled=is_enabled,
            changed_by=context.user_id,
        )
        .on_conflict_do_update(
            index_elements=["tenant_id", "relation_code"],
            set_={
                "is_enabled": is_enabled,
                "changed_by": context.user_id,
                "updated_at": func.now(),
            },
        )
    )
    await session.execute(statement)
    await audit_service.record(
        session,
        "relationship.policy_updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"relation_code": relation_code, "is_enabled": is_enabled},
    )
    await session.commit()
    return RelationshipPolicyResponse(relation_code=relation_code, is_enabled=is_enabled)
