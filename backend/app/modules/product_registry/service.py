from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import service as audit_service
from app.modules.events.service import publish_event
from app.modules.product_registry.models import (
    TenantProductConfiguration,
    TenantProductEntitlement,
    TenantProductInstallation,
)
from app.modules.product_registry.schemas import OrganizationProductResponse
from app.platform_core.product_registry.contracts import ProductManifest
from app.platform_core.product_registry.registry import (
    get_product_manifest,
    manifest_digest,
    product_installation_order,
)
from app.platform_core.product_registry.schemas import ProductCatalogResponse


def _not_found(product_code: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "product_not_found",
            "message": f"Продукт {product_code!r} не найден в каталоге Crystal.",
        },
    )


def _conflict(code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": code, "message": message, **extra},
    )


def _entitlement_state(entitlement: TenantProductEntitlement | None, now: datetime) -> str:
    if entitlement is None:
        return "not_granted"
    if entitlement.status != "granted":
        return "revoked"
    if entitlement.valid_from is not None and entitlement.valid_from > now:
        return "not_yet_valid"
    if entitlement.valid_until is not None and entitlement.valid_until <= now:
        return "expired"
    return "granted"


async def _require_entitlement(
    session: AsyncSession, tenant_id: UUID, product_code: str
) -> TenantProductEntitlement:
    entitlement = await session.scalar(
        select(TenantProductEntitlement)
        .where(
            TenantProductEntitlement.tenant_id == tenant_id,
            TenantProductEntitlement.product_code == product_code,
        )
        .with_for_update()
    )
    state = _entitlement_state(entitlement, datetime.now(UTC))
    if state != "granted" or entitlement is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "product_entitlement_inactive",
                "message": "У организации нет действующего права на использование этого продукта.",
                "product_code": product_code,
                "entitlement_status": state,
            },
        )
    return entitlement


async def _lock_tenant_installations(
    session: AsyncSession, tenant_id: UUID
) -> dict[str, TenantProductInstallation]:
    rows = await session.scalars(
        select(TenantProductInstallation)
        .where(TenantProductInstallation.tenant_id == tenant_id)
        .order_by(TenantProductInstallation.product_code)
        .with_for_update()
    )
    return {row.product_code: row for row in rows}


async def _dependency_blockers(
    session: AsyncSession,
    tenant_id: UUID,
    manifest: ProductManifest,
    installations: dict[str, TenantProductInstallation] | None = None,
) -> list[str]:
    blockers: list[str] = []
    for dependency in manifest.dependencies:
        if dependency.kind != "product" or not dependency.required:
            continue
        installation = (
            installations.get(dependency.code)
            if installations is not None
            else await session.scalar(
                select(TenantProductInstallation).where(
                    TenantProductInstallation.tenant_id == tenant_id,
                    TenantProductInstallation.product_code == dependency.code,
                )
            )
        )
        if installation is None or installation.status != "active":
            blockers.append(f"Требуется активный продукт-зависимость: {dependency.code}.")
            continue
        dependency_manifest = get_product_manifest(dependency.code)
        if dependency_manifest is None:
            blockers.append(f"Manifest зависимости {dependency.code} отсутствует.")
            continue
        if (
            installation.manifest_version != dependency_manifest.version
            or installation.manifest_digest != manifest_digest(dependency_manifest)
        ):
            blockers.append(f"Manifest зависимости {dependency.code} требует обновления.")
            continue
        if dependency.minimum_version is not None:
            installed_version = tuple(
                int(part) for part in installation.manifest_version.split(".")
            )
            minimum_version = tuple(int(part) for part in dependency.minimum_version.split("."))
            if installed_version < minimum_version:
                blockers.append(
                    f"Версия зависимости {dependency.code} ниже {dependency.minimum_version}."
                )
    return blockers


def _configuration_defaults(manifest: ProductManifest) -> dict[str, Any]:
    return {
        field.key: field.default
        for field in manifest.configuration
        if field.default is not None and not field.sensitive
    }


def _validate_configuration(manifest: ProductManifest, values: dict[str, Any]) -> dict[str, Any]:
    fields = {field.key: field for field in manifest.configuration}
    unknown = set(values) - set(fields)
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "product_configuration_invalid",
                "message": "Переданы неизвестные параметры конфигурации.",
                "fields": sorted(unknown),
            },
        )

    result = _configuration_defaults(manifest)
    for key, value in values.items():
        field = fields[key]
        valid = (
            isinstance(value, str)
            if field.value_type == "string"
            else isinstance(value, bool)
            if field.value_type == "boolean"
            else isinstance(value, int) and not isinstance(value, bool)
            if field.value_type == "integer"
            else isinstance(value, (int, float)) and not isinstance(value, bool)
        )
        if not valid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "product_configuration_invalid",
                    "message": f"Параметр {key!r} имеет неверный тип.",
                },
            )
        if (
            isinstance(value, str)
            and field.max_length is not None
            and len(value) > field.max_length
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "product_configuration_invalid",
                    "message": f"Параметр {key!r} превышает допустимую длину.",
                },
            )
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if field.minimum is not None and value < field.minimum:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={
                        "code": "product_configuration_invalid",
                        "message": f"Параметр {key!r} меньше допустимого значения.",
                    },
                )
            if field.maximum is not None and value > field.maximum:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={
                        "code": "product_configuration_invalid",
                        "message": f"Параметр {key!r} больше допустимого значения.",
                    },
                )
        result[key] = value

    missing = [
        field.key for field in manifest.configuration if field.required and field.key not in result
    ]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "product_configuration_invalid",
                "message": "Не заполнены обязательные параметры конфигурации.",
                "fields": missing,
            },
        )
    return result


async def list_catalog() -> list[ProductCatalogResponse]:
    """Совместимый фасад; глобальный каталог обслуживает Platform Core."""
    from app.platform_core.product_registry.service import list_catalog as core_list_catalog

    return await core_list_catalog()


async def _organization_product_response(
    session: AsyncSession, tenant_id: UUID, manifest: ProductManifest
) -> OrganizationProductResponse:
    now = datetime.now(UTC)
    entitlement = await session.get(TenantProductEntitlement, (tenant_id, manifest.product_code))
    installation = await session.scalar(
        select(TenantProductInstallation).where(
            TenantProductInstallation.tenant_id == tenant_id,
            TenantProductInstallation.product_code == manifest.product_code,
        )
    )
    entitlement_status = _entitlement_state(entitlement, now)
    blockers = await _dependency_blockers(session, tenant_id, manifest)
    manifest_current = installation is None or (
        installation.manifest_version == manifest.version
        and installation.manifest_digest == manifest_digest(manifest)
    )
    if not manifest_current:
        blockers.append("Установленный manifest отличается от версии приложения.")
    entitled = entitlement_status == "granted"
    installation_status = installation.status if installation is not None else None
    can_install = installation is None and entitled and not blockers
    can_activate = (
        installation_status in {"installed", "disabled"}
        and entitled
        and not blockers
        and manifest_current
    )
    return OrganizationProductResponse(
        product_code=manifest.product_code,
        name=manifest.name,
        description=manifest.description,
        version=manifest.version,
        product_type=manifest.product_type,
        entitlement_status=entitlement_status,
        installation_status=installation_status,
        manifest_current=manifest_current,
        can_install=can_install,
        can_activate=can_activate,
        blockers=blockers,
        installed_at=installation.installed_at if installation is not None else None,
        activated_at=installation.activated_at if installation is not None else None,
        suspended_at=installation.suspended_at if installation is not None else None,
        disabled_at=installation.disabled_at if installation is not None else None,
    )


async def list_organization_products(
    session: AsyncSession, tenant_id: UUID
) -> list[OrganizationProductResponse]:
    return [
        await _organization_product_response(session, tenant_id, manifest)
        for manifest in list_product_manifests()
    ]


async def provision_default_products(
    session: AsyncSession, tenant_id: UUID, actor_id: UUID
) -> None:
    """Создаёт стартовые entitlement и активные установки в транзакции регистрации tenant."""
    now = datetime.now(UTC)
    for manifest in product_installation_order():
        if not manifest.default_entitlement:
            continue
        session.add(
            TenantProductEntitlement(
                tenant_id=tenant_id,
                product_code=manifest.product_code,
                status="granted",
                source="platform_bootstrap",
                granted_at=now,
                changed_by=actor_id,
            )
        )
        if not manifest.default_install:
            continue
        installation = TenantProductInstallation(
            tenant_id=tenant_id,
            product_code=manifest.product_code,
            manifest_version=manifest.version,
            manifest_digest=manifest_digest(manifest),
            status="installing",
            installed_at=now,
            created_by=actor_id,
            updated_by=actor_id,
        )
        session.add(installation)
        await session.flush()
        installation.status = "installed"
        session.add(
            TenantProductConfiguration(
                tenant_id=tenant_id,
                product_code=manifest.product_code,
                configuration=_configuration_defaults(manifest),
                updated_by=actor_id,
            )
        )
        if manifest.default_activate:
            installation.status = "active"
            installation.activated_at = now
    await session.flush()


async def install_product(
    session: AsyncSession, tenant_id: UUID, actor_id: UUID, product_code: str
) -> OrganizationProductResponse:
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    await _require_entitlement(session, tenant_id, product_code)
    existing = installations.get(product_code)
    if existing is not None:
        if existing.status in {"installed", "active"}:
            if (
                existing.manifest_version != manifest.version
                or existing.manifest_digest != manifest_digest(manifest)
            ):
                raise _conflict(
                    "product_manifest_outdated",
                    "Установленный manifest требует контролируемого обновления.",
                    product_code=product_code,
                )
            return await _organization_product_response(session, tenant_id, manifest)
        if existing.status == "disabled":
            raise _conflict(
                "product_already_installed",
                "Продукт уже установлен и отключён. Используйте команду активации.",
                product_code=product_code,
            )
        raise _conflict(
            "product_lifecycle_conflict",
            "Текущее состояние продукта не допускает установку.",
            product_code=product_code,
            installation_status=existing.status,
        )
    blockers = await _dependency_blockers(session, tenant_id, manifest, installations)
    if blockers:
        raise _conflict(
            "product_dependencies_inactive",
            "Сначала активируйте обязательные продукты-зависимости.",
            blockers=blockers,
        )

    now = datetime.now(UTC)
    installation = TenantProductInstallation(
        tenant_id=tenant_id,
        product_code=product_code,
        manifest_version=manifest.version,
        manifest_digest=manifest_digest(manifest),
        status="installing",
        installed_at=now,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(installation)
    await session.flush()
    installation.status = "installed"
    session.add(
        TenantProductConfiguration(
            tenant_id=tenant_id,
            product_code=product_code,
            configuration=_configuration_defaults(manifest),
            updated_by=actor_id,
        )
    )
    await audit_service.record(
        session,
        "product.installed",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code, "manifest_version": manifest.version},
    )
    await publish_event(
        session,
        tenant_id=tenant_id,
        event_type="platform.product.installed",
        producer="platform.product_registry",
        payload={"product_code": product_code, "manifest_version": manifest.version},
    )
    await session.flush()
    await session.commit()
    return await _organization_product_response(session, tenant_id, manifest)


async def activate_product(
    session: AsyncSession, tenant_id: UUID, actor_id: UUID, product_code: str
) -> OrganizationProductResponse:
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    await _require_entitlement(session, tenant_id, product_code)
    installation = installations.get(product_code)
    if installation is None:
        raise _conflict(
            "product_not_installed",
            "Сначала установите продукт.",
            product_code=product_code,
        )
    if (
        installation.manifest_version != manifest.version
        or installation.manifest_digest != manifest_digest(manifest)
    ):
        raise _conflict(
            "product_manifest_outdated",
            "Установленный manifest требует контролируемого обновления.",
            product_code=product_code,
        )
    if installation.status == "active":
        return await _organization_product_response(session, tenant_id, manifest)
    if installation.status == "suspended":
        raise _conflict(
            "product_suspended",
            "Продукт приостановлен платформенной политикой; активация организацией запрещена.",
            product_code=product_code,
        )
    if installation.status not in {"installed", "disabled"}:
        raise _conflict(
            "product_lifecycle_conflict",
            "Текущее состояние продукта не допускает активацию.",
            installation_status=installation.status,
        )
    blockers = await _dependency_blockers(session, tenant_id, manifest, installations)
    if blockers:
        raise _conflict(
            "product_dependencies_inactive",
            "Нельзя активировать продукт без активных обязательных зависимостей.",
            blockers=blockers,
        )
    now = datetime.now(UTC)
    installation.status = "active"
    installation.activated_at = now
    installation.disabled_at = None
    installation.updated_by = actor_id
    await audit_service.record(
        session,
        "product.activated",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code, "manifest_version": manifest.version},
    )
    await publish_event(
        session,
        tenant_id=tenant_id,
        event_type="platform.product.activated",
        producer="platform.product_registry",
        payload={"product_code": product_code, "manifest_version": manifest.version},
    )
    await session.flush()
    await session.commit()
    return await _organization_product_response(session, tenant_id, manifest)


async def disable_product(
    session: AsyncSession, tenant_id: UUID, actor_id: UUID, product_code: str
) -> OrganizationProductResponse:
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    installation = installations.get(product_code)
    if installation is None:
        raise _conflict(
            "product_not_installed",
            "Продукт не установлен в этой организации.",
            product_code=product_code,
        )
    if installation.status == "disabled":
        return await _organization_product_response(session, tenant_id, manifest)
    if installation.status not in {"active", "installed", "suspended"}:
        raise _conflict(
            "product_lifecycle_conflict",
            "Текущее состояние продукта не допускает отключение.",
            installation_status=installation.status,
        )

    installed_dependents: list[str] = []
    for candidate in list_product_manifests():
        if not any(
            dependency.kind == "product" and dependency.required and dependency.code == product_code
            for dependency in candidate.dependencies
        ):
            continue
        dependent = installations.get(candidate.product_code)
        if dependent is not None and dependent.status != "disabled":
            installed_dependents.append(candidate.product_code)
    if installed_dependents:
        raise _conflict(
            "product_has_installed_dependents",
            "Сначала отключите установленные продукты, зависящие от этого продукта.",
            dependents=sorted(installed_dependents),
        )

    installation.status = "disabling"
    await session.flush()
    installation.status = "disabled"
    installation.disabled_at = datetime.now(UTC)
    installation.updated_by = actor_id
    await audit_service.record(
        session,
        "product.disabled",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code, "data_retained": True},
    )
    await publish_event(
        session,
        tenant_id=tenant_id,
        event_type="platform.product.disabled",
        producer="platform.product_registry",
        payload={"product_code": product_code, "data_retained": True},
    )
    await session.flush()
    await session.commit()
    return await _organization_product_response(session, tenant_id, manifest)


async def _ensure_product_active_locked(
    session: AsyncSession,
    tenant_id: UUID,
    product_code: str,
    installations: dict[str, TenantProductInstallation],
    visited: set[str],
) -> None:
    if product_code in visited:
        return
    visited.add(product_code)
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installation = installations.get(product_code)
    if installation is None or installation.status != "active":
        raise _conflict(
            "product_not_active",
            "Продукт не установлен или не активирован для этой организации.",
            product_code=product_code,
            installation_status=installation.status if installation is not None else None,
        )
    entitlement = await session.scalar(
        select(TenantProductEntitlement)
        .where(
            TenantProductEntitlement.tenant_id == tenant_id,
            TenantProductEntitlement.product_code == product_code,
        )
        .with_for_update(read=True)
    )
    entitlement_status = _entitlement_state(entitlement, datetime.now(UTC))
    if entitlement_status != "granted":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "product_entitlement_inactive",
                "message": "Право организации на использование продукта недействительно.",
                "product_code": product_code,
                "entitlement_status": entitlement_status,
            },
        )
    if (
        installation.manifest_version != manifest.version
        or installation.manifest_digest != manifest_digest(manifest)
    ):
        raise _conflict(
            "product_manifest_outdated",
            "Установленный контракт продукта требует контролируемого обновления.",
            product_code=product_code,
        )
    for dependency in manifest.dependencies:
        if dependency.kind != "product" or not dependency.required:
            continue
        dependency_installation = installations.get(dependency.code)
        if dependency_installation is None:
            raise _conflict(
                "product_not_active",
                "Не установлена обязательная зависимость продукта.",
                product_code=dependency.code,
            )
        if dependency.minimum_version is not None:
            installed_version = tuple(
                int(part) for part in dependency_installation.manifest_version.split(".")
            )
            minimum_version = tuple(int(part) for part in dependency.minimum_version.split("."))
            if installed_version < minimum_version:
                raise _conflict(
                    "product_dependency_version_incompatible",
                    "Версия установленной зависимости несовместима с manifest продукта.",
                    product_code=dependency.code,
                )
        await _ensure_product_active_locked(
            session, tenant_id, dependency.code, installations, visited
        )


async def ensure_product_active(session: AsyncSession, tenant_id: UUID, product_code: str) -> None:
    rows = await session.scalars(
        select(TenantProductInstallation)
        .where(TenantProductInstallation.tenant_id == tenant_id)
        .order_by(TenantProductInstallation.product_code)
        .with_for_update(read=True)
    )
    installations = {row.product_code: row for row in rows}
    await _ensure_product_active_locked(session, tenant_id, product_code, installations, set())


async def get_product_configuration(
    session: AsyncSession, tenant_id: UUID, product_code: str
) -> dict[str, Any]:
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installation = await session.scalar(
        select(TenantProductInstallation).where(
            TenantProductInstallation.tenant_id == tenant_id,
            TenantProductInstallation.product_code == product_code,
        )
    )
    if installation is None:
        raise _conflict("product_not_installed", "Продукт не установлен.")
    row = await session.get(TenantProductConfiguration, (tenant_id, product_code))
    return dict(row.configuration) if row is not None else _configuration_defaults(manifest)


async def update_product_configuration(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    product_code: str,
    values: dict[str, Any],
) -> dict[str, Any]:
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    installation = installations.get(product_code)
    if installation is None or installation.status not in {"installed", "active"}:
        raise _conflict(
            "product_not_configurable",
            "Конфигурация доступна только для установленного и не отключённого продукта.",
        )
    await _require_entitlement(session, tenant_id, product_code)
    configuration = _validate_configuration(manifest, values)
    row = await session.get(TenantProductConfiguration, (tenant_id, product_code))
    if row is None:
        row = TenantProductConfiguration(
            tenant_id=tenant_id,
            product_code=product_code,
            configuration=configuration,
            updated_by=actor_id,
        )
        session.add(row)
    else:
        row.configuration = configuration
        row.updated_by = actor_id
    await audit_service.record(
        session,
        "product.configuration_updated",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code, "keys": sorted(configuration)},
    )
    await session.flush()
    await session.commit()
    return configuration


def _manifest_depends_on(product_code: str, dependency_code: str, visited: set[str]) -> bool:
    if product_code in visited:
        return False
    visited.add(product_code)
    manifest = get_product_manifest(product_code)
    if manifest is None:
        return False
    for dependency in manifest.dependencies:
        if dependency.kind != "product" or not dependency.required:
            continue
        if dependency.code == dependency_code or _manifest_depends_on(
            dependency.code, dependency_code, visited
        ):
            return True
    return False


async def _suspend_product_tree(
    session: AsyncSession,
    tenant_id: UUID,
    product_code: str,
    actor_id: UUID | None,
    reason: str,
    installations: dict[str, TenantProductInstallation],
) -> list[str]:
    affected = [
        manifest
        for manifest in product_installation_order()
        if manifest.product_code == product_code
        or _manifest_depends_on(manifest.product_code, product_code, set())
    ]
    suspended: list[str] = []
    for manifest in reversed(affected):
        installation = installations.get(manifest.product_code)
        if installation is None or installation.status not in {"active", "installed"}:
            continue
        installation.status = "suspended"
        installation.suspended_at = datetime.now(UTC)
        installation.updated_by = actor_id
        suspended.append(manifest.product_code)
        await audit_service.record(
            session,
            "product.suspended",
            actor_id=actor_id,
            tenant_id=tenant_id,
            details={"product_code": manifest.product_code, "reason": reason},
        )
        await publish_event(
            session,
            tenant_id=tenant_id,
            event_type="platform.product.suspended",
            producer="platform.product_registry",
            payload={"product_code": manifest.product_code, "reason": reason},
        )
    return suspended


async def set_product_entitlement(
    session: AsyncSession,
    tenant_id: UUID,
    product_code: str,
    *,
    granted: bool,
    actor_id: UUID | None = None,
    source: str = "platform",
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
) -> None:
    """Внутренняя операция платформы; tenant API не может выдавать себе entitlement."""
    if get_product_manifest(product_code) is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    entitlement = await session.scalar(
        select(TenantProductEntitlement)
        .where(
            TenantProductEntitlement.tenant_id == tenant_id,
            TenantProductEntitlement.product_code == product_code,
        )
        .with_for_update()
    )
    now = datetime.now(UTC)
    if entitlement is None:
        if not granted:
            raise _conflict(
                "product_entitlement_not_found",
                "Для продукта ещё не выдавалось право использования.",
                product_code=product_code,
            )
        entitlement = TenantProductEntitlement(
            tenant_id=tenant_id,
            product_code=product_code,
            status="granted",
            source=source,
            valid_from=valid_from,
            valid_until=valid_until,
            granted_at=now,
            changed_by=actor_id,
        )
        session.add(entitlement)
    else:
        entitlement.status = "granted" if granted else "revoked"
        if granted:
            entitlement.granted_at = now
        entitlement.source = source
        entitlement.valid_from = valid_from
        entitlement.valid_until = valid_until
        entitlement.revoked_at = None if granted else now
        entitlement.changed_by = actor_id
    if not granted:
        await _suspend_product_tree(
            session,
            tenant_id,
            product_code,
            actor_id,
            "entitlement_revoked",
            installations,
        )
    await audit_service.record(
        session,
        "product.entitlement_granted" if granted else "product.entitlement_revoked",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code, "source": source},
    )
    await publish_event(
        session,
        tenant_id=tenant_id,
        event_type=(
            "platform.product.entitlement_granted"
            if granted
            else "platform.product.entitlement_revoked"
        ),
        producer="platform.product_registry",
        payload={"product_code": product_code, "source": source},
    )
    await session.commit()


async def suspend_product(
    session: AsyncSession,
    tenant_id: UUID,
    product_code: str,
    *,
    actor_id: UUID | None = None,
    reason: str = "platform_policy",
) -> list[str]:
    """Приостанавливает продукт и установленные продукты, зависящие от него."""
    if get_product_manifest(product_code) is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    suspended = await _suspend_product_tree(
        session, tenant_id, product_code, actor_id, reason, installations
    )
    await session.commit()
    return suspended


async def resume_suspended_product(
    session: AsyncSession,
    tenant_id: UUID,
    product_code: str,
    *,
    actor_id: UUID | None = None,
) -> OrganizationProductResponse:
    """Снимает platform suspension, но возвращает продукт только в installed, не active."""
    manifest = get_product_manifest(product_code)
    if manifest is None:
        raise _not_found(product_code)
    installations = await _lock_tenant_installations(session, tenant_id)
    await _require_entitlement(session, tenant_id, product_code)
    installation = installations.get(product_code)
    if installation is None or installation.status != "suspended":
        raise _conflict(
            "product_not_suspended",
            "Продукт не находится в состоянии platform suspension.",
            product_code=product_code,
        )
    blockers = await _dependency_blockers(session, tenant_id, manifest, installations)
    if blockers:
        raise _conflict(
            "product_dependencies_inactive",
            "Нельзя снять приостановку до восстановления обязательных зависимостей.",
            blockers=blockers,
        )
    installation.status = "installed"
    installation.suspended_at = None
    installation.updated_by = actor_id
    await audit_service.record(
        session,
        "product.resumed",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"product_code": product_code},
    )
    await publish_event(
        session,
        tenant_id=tenant_id,
        event_type="platform.product.resumed",
        producer="platform.product_registry",
        payload={"product_code": product_code},
    )
    await session.commit()
    return await _organization_product_response(session, tenant_id, manifest)
