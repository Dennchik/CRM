"""Тестовый WMS provider: изолированный контракт без production-регистрации и ORM CRM/Tasks."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_access.permissions import (
    PERMISSION_RELATIONSHIP_MANAGE,
    PERMISSION_RELATIONSHIP_VIEW,
    has_permission,
)
from app.modules.product_registry.contracts import (
    ProductDependency,
    ProductManifest,
    ProductModuleManifest,
    RelationshipDefinition,
)
from app.modules.product_registry.registry import (
    get_product_manifest,
    register_product,
    validate_registry,
)
from app.modules.relationships.providers import TypedRelationshipRecord
from app.modules.relationships.schemas import EntityPreview, EntityReference

_PLATFORM = tuple(
    ProductDependency(code)
    for code in (
        "platform.identity",
        "platform.authorization",
        "platform.audit",
        "platform.events",
        "platform.relationships",
        "platform.configuration",
    )
)

WAREHOUSE_RELATIONSHIPS = (
    RelationshipDefinition(
        "warehouse.warehouse_company",
        1,
        "warehouse",
        "warehouse",
        "warehouse",
        "crm",
        "company",
        "Компания склада",
        "Склады компании",
        "generic",
        None,
        None,
        source_delete_policy="preserve_tombstone",
        target_delete_policy="preserve_tombstone",
    ),
    RelationshipDefinition(
        "warehouse.warehouse_deal",
        1,
        "warehouse",
        "warehouse",
        "warehouse",
        "crm",
        "deal",
        "Сделки склада",
        "Склады сделки",
        "generic",
        None,
        None,
        source_delete_policy="preserve_tombstone",
        target_delete_policy="preserve_tombstone",
    ),
    RelationshipDefinition(
        "warehouse.warehouse_contact",
        1,
        "warehouse",
        "warehouse",
        "warehouse",
        "crm",
        "contact",
        "Контакты склада",
        "Склады контакта",
        "generic",
        None,
        None,
        source_delete_policy="preserve_tombstone",
        target_delete_policy="preserve_tombstone",
    ),
    RelationshipDefinition(
        "warehouse.product_deal",
        1,
        "warehouse",
        "warehouse",
        "product",
        "crm",
        "deal",
        "Сделки товара",
        "Товары сделки",
        "generic",
        None,
        None,
        source_delete_policy="preserve_tombstone",
        target_delete_policy="preserve_tombstone",
    ),
)

WAREHOUSE_MANIFEST = ProductManifest(
    product_code="warehouse",
    name="WMS — тестовый складской продукт",
    description="Изолированный тестовый продукт для проверки контрактов межпродуктовых отношений.",
    version="0.1.0",
    product_type="business_product",
    platform_api_version="v1",
    platform_version_min="0.1.0",
    platform_version_max=None,
    dependencies=(*_PLATFORM, ProductDependency("crm", kind="product", minimum_version="1.0.0")),
    permissions=("relationship.view", "relationship.manage"),
    capabilities=("warehouse.entities", "warehouse.relationships"),
    modules=(ProductModuleManifest("warehouse.entities", "Складские объекты", "0.1.0"),),
    data_ownership=("test_warehouse_entities", "test_warehouse_products"),
    relationship_definitions=WAREHOUSE_RELATIONSHIPS,
    default_entitlement=False,
    default_install=False,
    default_activate=False,
)


class WarehouseTestProvider:
    """Тестовый provider двух типов объектов с tenant-scoped fixture-хранилищем."""

    product_code = "warehouse"

    def __init__(self, entity_type: str) -> None:
        self.entity_type = entity_type
        self._entities: dict[tuple[UUID, UUID], dict[str, object]] = {}

    def seed(self, tenant_id: UUID, entity_id: UUID, name: str) -> None:
        self._entities[(tenant_id, entity_id)] = {"name": name, "archived": False}

    def set_archived(self, tenant_id: UUID, entity_id: UUID, archived: bool) -> None:
        self._entities[(tenant_id, entity_id)]["archived"] = archived

    def delete(self, tenant_id: UUID, entity_id: UUID) -> None:
        self._entities.pop((tenant_id, entity_id), None)

    def clear(self) -> None:
        self._entities.clear()

    def _get(self, tenant_id: UUID, entity_id: UUID) -> dict[str, object]:
        entity = self._entities.get((tenant_id, entity_id))
        if entity is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "relationship_endpoint_not_found",
                    "message": "Складской объект не найден.",
                },
            )
        return entity

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        self._get(tenant_id, reference.entity_id)

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        entity = self._get(tenant_id, reference.entity_id)
        return EntityPreview(
            product_code="warehouse",
            entity_type=self.entity_type,
            entity_id=reference.entity_id,
            display_name=str(entity["name"]),
            route_key="",
            lifecycle_state="archived" if entity["archived"] else "active",
        )

    async def list_typed_relationships(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference, direction: str
    ) -> list[TypedRelationshipRecord]:
        self._get(tenant_id, reference.entity_id)
        return []

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_RELATIONSHIP_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_RELATIONSHIP_MANAGE)


WAREHOUSE_PROVIDER = WarehouseTestProvider("warehouse")
PRODUCT_PROVIDER = WarehouseTestProvider("product")


def register_warehouse_test_product() -> None:
    get_product_manifest("crm")  # Загружает штатные trusted manifests до расширения реестра.
    if get_product_manifest("warehouse") is None:
        register_product(WAREHOUSE_MANIFEST, providers=(WAREHOUSE_PROVIDER, PRODUCT_PROVIDER))
    validate_registry()


def reset_warehouse_test_entities() -> None:
    WAREHOUSE_PROVIDER.clear()
    PRODUCT_PROVIDER.clear()


def unregister_warehouse_test_product() -> None:
    """Удаляет тестовую регистрацию, чтобы она не влияла на остальные тесты."""
    from app.modules.product_registry import registry

    registry._manifests.pop("warehouse", None)
    registry._providers.pop(("warehouse", "warehouse"), None)
    registry._providers.pop(("warehouse", "product"), None)
    reset_warehouse_test_entities()
