from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_core_db_session,
    get_core_verified_tenant_context,
)
from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
)
from app.api.v1.deps import (
    require_core_permission as require_permission,
)
from app.core.tenant import TenantContext
from app.modules.product_registry import service as product_registry_service
from app.modules.product_registry.schemas import (
    OrganizationProductResponse,
    ParticipantProductResponse,
    ProductAccessResponse,
    ProductConfigurationUpdate,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_PRODUCT_MANAGE,
    PERMISSION_PRODUCT_VIEW,
)
from app.platform_core.product_registry import service as platform_product_catalog_service
from app.platform_core.product_registry.schemas import ProductCatalogResponse

router = APIRouter(tags=["Product Registry"])


@router.get(
    "/organizations/current/product-access",
    response_model=list[ParticipantProductResponse],
    summary="Продукты, меню и полномочия текущего участника",
)
async def list_participant_products(
    context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[ParticipantProductResponse]:
    return await product_registry_service.list_participant_products(session, context)


@router.get(
    "/organizations/current/products/{product_code}/access",
    response_model=ProductAccessResponse,
    summary="Доступ текущего участника к продукту",
)
async def get_product_access(
    product_code: str,
    context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductAccessResponse:
    return await product_registry_service.get_product_access(session, context, product_code)


@router.get(
    "/catalog/products",
    response_model=list[ProductCatalogResponse],
    summary="Каталог доверенных продуктов Crystal",
)
async def list_product_catalog(
    _context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_VIEW))],
) -> list[ProductCatalogResponse]:
    return await platform_product_catalog_service.list_catalog()


@router.get(
    "/organizations/current/products",
    response_model=list[OrganizationProductResponse],
    summary="Доступность продуктов текущей организации",
)
async def list_organization_products(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[OrganizationProductResponse]:
    return await product_registry_service.list_organization_products(session, context.tenant_id)


@router.post(
    "/organizations/current/products/{product_code}/install",
    response_model=OrganizationProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Установка продукта для организации",
)
async def install_product(
    product_code: str,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    core_session: Annotated[AsyncSession, Depends(get_core_db_session)],
) -> OrganizationProductResponse:
    return await product_registry_service.install_product(
        session, core_session, context.tenant_id, context.user_id, product_code
    )


@router.post(
    "/organizations/current/products/{product_code}/upgrade",
    response_model=OrganizationProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Обновление схемы установленного продукта",
)
async def upgrade_product(
    product_code: str,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    core_session: Annotated[AsyncSession, Depends(get_core_db_session)],
) -> OrganizationProductResponse:
    return await product_registry_service.upgrade_product(
        session, core_session, context.tenant_id, context.user_id, product_code
    )


@router.post(
    "/organizations/current/products/{product_code}/activate",
    response_model=OrganizationProductResponse,
    summary="Активация установленного продукта",
)
async def activate_product(
    product_code: str,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrganizationProductResponse:
    return await product_registry_service.activate_product(
        session, context.tenant_id, context.user_id, product_code
    )


@router.post(
    "/organizations/current/products/{product_code}/disable",
    response_model=OrganizationProductResponse,
    summary="Безопасное отключение продукта без удаления данных",
)
async def disable_product(
    product_code: str,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrganizationProductResponse:
    return await product_registry_service.disable_product(
        session, context.tenant_id, context.user_id, product_code
    )


@router.get(
    "/organizations/current/products/{product_code}/configuration",
    response_model=dict[str, Any],
    summary="Конфигурация продукта организации",
)
async def get_product_configuration(
    product_code: str,
    _context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await product_registry_service.get_product_configuration(
        session, _context.tenant_id, product_code
    )


@router.put(
    "/organizations/current/products/{product_code}/configuration",
    response_model=dict[str, Any],
    summary="Изменение конфигурации продукта организации",
)
async def update_product_configuration(
    product_code: str,
    data: ProductConfigurationUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_PRODUCT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await product_registry_service.update_product_configuration(
        session, context.tenant_id, context.user_id, product_code, data.configuration
    )
