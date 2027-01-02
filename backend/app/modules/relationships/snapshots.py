"""Публичный внутренний снимок прямых связей для доверенных обработчиков продуктов."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.relationships.definitions import get_definition
from app.modules.relationships.models import ProductRelationship, TenantRelationshipPolicy
from app.modules.relationships.schemas import EntityReference


async def outgoing_target_snapshot(
    session: AsyncSession, tenant_id: UUID, source: EntityReference, relation_codes: tuple[str, ...]
) -> list[EntityReference]:
    """Только действующие разрешённые связи; не предоставляет пользователю права чтения целей.

    Не запрашивает сведения другого продукта, поэтому его временная недоступность
    не блокирует основную операцию источника. Проверка целей выполняется получателем.
    """
    for code in relation_codes:
        definition = get_definition(code)
        if (
            definition is None
            or definition.storage != "generic"
            or (definition.source_product, definition.source_type)
            != (source.product_code, source.entity_type)
        ):
            raise ValueError("Связь не соответствует источнику снимка.")
    rows = await session.scalars(
        select(ProductRelationship)
        .join(
            TenantRelationshipPolicy,
            (TenantRelationshipPolicy.tenant_id == ProductRelationship.tenant_id)
            & (TenantRelationshipPolicy.relation_code == ProductRelationship.relation_code),
        )
        .where(
            ProductRelationship.tenant_id == tenant_id,
            ProductRelationship.source_product == source.product_code,
            ProductRelationship.source_type == source.entity_type,
            ProductRelationship.source_id == source.entity_id,
            ProductRelationship.relation_code.in_(relation_codes),
            ProductRelationship.deleted_at.is_(None),
            ProductRelationship.source_deleted_at.is_(None),
            ProductRelationship.target_deleted_at.is_(None),
            TenantRelationshipPolicy.is_enabled.is_(True),
        )
        .order_by(
            ProductRelationship.target_product,
            ProductRelationship.target_type,
            ProductRelationship.target_id,
        )
        .with_for_update(of=ProductRelationship, read=True)
    )
    unique = {(row.target_product, row.target_type, row.target_id) for row in rows}
    return [
        EntityReference(product_code=product, entity_type=kind, entity_id=identifier)
        for product, kind, identifier in sorted(unique)
    ]
