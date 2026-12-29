from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.relationships.providers import TypedRelationshipRecord
from app.modules.relationships.schemas import EntityPreview, EntityReference
from app.modules.warehouse import service
from app.modules.warehouse.stock_models import StockDocument, StockReservation
from app.platform_core.authorization.permissions import has_permission


class _WarehouseProvider:
    product_code = "warehouse"
    entity_type = ""

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await service.lock_entity_for_lifecycle(
                session, tenant_id, self.entity_type, reference.entity_id
            )
        except HTTPException as exc:
            if exc.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "code": "relationship_endpoint_not_found",
                        "message": "Объект недоступен.",
                    },
                ) from exc
            raise

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            item = await (
                service.get_warehouse(session, tenant_id, reference.entity_id)
                if self.entity_type == "warehouse"
                else service.get_product(session, tenant_id, reference.entity_id)
            )
        except HTTPException as exc:
            if exc.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "code": "relationship_endpoint_not_found",
                        "message": "Складской объект не найден.",
                    },
                ) from exc
            raise
        route_key = (
            "warehouse.warehouse.detail"
            if self.entity_type == "warehouse"
            else "warehouse.product.detail"
        )
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=item.id,
            display_name=item.name,
            route_key=route_key,
            lifecycle_state="archived" if item.archived_at else "active",
        )

    async def list_typed_relationships(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference, direction: str
    ) -> list[TypedRelationshipRecord]:
        await self.get_preview(session, tenant_id, reference)
        return []

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, "warehouse.view")

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, "warehouse.manage")


class WarehouseProvider(_WarehouseProvider):
    entity_type = "warehouse"


class WarehouseProductProvider(_WarehouseProvider):
    entity_type = "product"


class WarehouseDocumentProvider:
    product_code = "warehouse"
    entity_type = "document"
    manage_permission = "warehouse.document.manage"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        await self._item(session, tenant_id, reference.entity_id, lock=True)

    async def _item(
        self, session: AsyncSession, tenant_id: UUID, entity_id: UUID, *, lock: bool = False
    ) -> StockDocument | StockReservation:
        from app.modules.warehouse.domain import StockError
        from app.modules.warehouse.stock_models import StockDocument, StockReservation
        from app.modules.warehouse.stock_service import _get

        try:
            if self.entity_type == "document":
                return await _get(session, StockDocument, tenant_id, entity_id, lock=lock)
            return await _get(session, StockReservation, tenant_id, entity_id, lock=lock)
        except StockError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "relationship_endpoint_not_found",
                    "message": "Складской объект не найден.",
                },
            ) from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        item = await self._item(session, tenant_id, reference.entity_id)
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=item.id,
            display_name=getattr(item, "number", f"Резерв {item.id}"),
            route_key=f"warehouse.{self.entity_type}.detail",
            lifecycle_state="active",
        )

    async def list_typed_relationships(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference, direction: str
    ) -> list[TypedRelationshipRecord]:
        await self.get_preview(session, tenant_id, reference)
        return []

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, "warehouse.view")

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, self.manage_permission)


class WarehouseReservationProvider(WarehouseDocumentProvider):
    entity_type = "reservation"
    manage_permission = "warehouse.reservation.manage"
