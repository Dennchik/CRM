from uuid import UUID, uuid4

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.modules.companies.models import Company
from app.modules.product_registry.models import (
    TenantProductEntitlement,
    TenantProductInstallation,
)
from tests.test_auth import REGISTER_PAYLOAD


async def _owner(client: AsyncClient) -> tuple[dict[str, str], UUID]:
    suffix = uuid4().hex[:10]
    response = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "email": f"product-registry-{suffix}@example.com",
            "organization_slug": f"product-registry-{suffix}",
        },
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    tenant_id = UUID(me.json()["memberships"][0]["tenant_id"])
    return {
        "Authorization": f"Bearer {token}",
        "X-Tenant-ID": str(tenant_id),
    }, tenant_id


async def test_catalog_and_new_organization_product_bootstrap(client: AsyncClient) -> None:
    headers, tenant_id = await _owner(client)

    catalog = await client.get("/api/v1/catalog/products", headers=headers)
    assert catalog.status_code == 200
    catalog_by_code = {item["product_code"]: item for item in catalog.json()}
    assert set(catalog_by_code) == {"crm", "tasks", "warehouse"}
    assert catalog_by_code["crm"]["version"] == "1.0.0"
    assert catalog_by_code["tasks"]["dependencies"][-1]["code"] == "crm"
    assert catalog_by_code["warehouse"]["version"] == "1.1.0"
    assert all(
        dependency["code"] != "crm" for dependency in catalog_by_code["warehouse"]["dependencies"]
    )
    assert catalog_by_code["warehouse"]["available"] is True
    assert len(catalog_by_code["crm"]["modules"]) >= 1

    installed = await client.get("/api/v1/organizations/current/products", headers=headers)
    assert installed.status_code == 200
    by_code = {item["product_code"]: item for item in installed.json()}
    assert set(by_code) == {"crm", "tasks", "warehouse"}
    assert all(by_code[code]["entitlement_status"] == "granted" for code in ("crm", "tasks"))
    assert all(by_code[code]["installation_status"] == "active" for code in ("crm", "tasks"))
    assert all(item["manifest_current"] for item in by_code.values())
    assert by_code["warehouse"]["entitlement_status"] == "not_granted"
    assert by_code["warehouse"]["installation_status"] is None
    assert by_code["warehouse"]["can_install"] is False

    async with get_session_factory()() as session:
        entitlements = list(
            await session.scalars(
                select(TenantProductEntitlement).where(
                    TenantProductEntitlement.tenant_id == tenant_id
                )
            )
        )
        installations = list(
            await session.scalars(
                select(TenantProductInstallation).where(
                    TenantProductInstallation.tenant_id == tenant_id
                )
            )
        )
    assert {row.product_code for row in entitlements} == {"crm", "tasks"}
    assert {row.product_code for row in installations} == {"crm", "tasks"}
    assert all(row.status == "active" for row in installations)


async def test_product_disable_blocks_api_and_preserves_data(client: AsyncClient) -> None:
    headers, tenant_id = await _owner(client)
    company = await client.post(
        "/api/v1/companies",
        json={"name": "Компания сохраняется при отключении CRM"},
        headers=headers,
    )
    assert company.status_code == 201
    company_id = UUID(company.json()["id"])

    blocked = await client.post(
        "/api/v1/organizations/current/products/crm/disable", headers=headers
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "product_has_installed_dependents"

    disabled_tasks = await client.post(
        "/api/v1/organizations/current/products/tasks/disable", headers=headers
    )
    assert disabled_tasks.status_code == 200
    assert disabled_tasks.json()["installation_status"] == "disabled"
    assert disabled_tasks.json()["disabled_at"] is not None

    tasks_response = await client.get("/api/v1/tasks", headers=headers)
    assert tasks_response.status_code == 409
    assert tasks_response.json()["error"]["code"] == "product_not_active"

    companies_response = await client.get("/api/v1/companies", headers=headers)
    assert companies_response.status_code == 200

    activated = await client.post(
        "/api/v1/organizations/current/products/tasks/activate", headers=headers
    )
    assert activated.status_code == 200
    assert activated.json()["installation_status"] == "active"

    await client.post("/api/v1/organizations/current/products/tasks/disable", headers=headers)
    disabled_crm = await client.post(
        "/api/v1/organizations/current/products/crm/disable", headers=headers
    )
    assert disabled_crm.status_code == 200
    assert disabled_crm.json()["installation_status"] == "disabled"

    companies_response = await client.get("/api/v1/companies", headers=headers)
    assert companies_response.status_code == 409

    async with get_session_factory()() as session:
        preserved = await session.scalar(
            select(Company).where(
                Company.tenant_id == tenant_id,
                Company.id == company_id,
            )
        )
    assert preserved is not None
    assert preserved.name == "Компания сохраняется при отключении CRM"


async def test_product_configuration_rejects_undeclared_fields(client: AsyncClient) -> None:
    headers, _ = await _owner(client)
    response = await client.put(
        "/api/v1/organizations/current/products/crm/configuration",
        json={"configuration": {"unregistered.setting": True}},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "product_configuration_invalid"


async def test_revoked_entitlement_blocks_active_product(client: AsyncClient) -> None:
    headers, tenant_id = await _owner(client)
    async with get_session_factory()() as session:
        entitlement = await session.get(TenantProductEntitlement, (tenant_id, "crm"))
        assert entitlement is not None
        entitlement.status = "revoked"
        entitlement.revoked_at = entitlement.updated_at
        await session.commit()

    response = await client.get("/api/v1/companies", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "product_entitlement_inactive"

    listing = await client.get("/api/v1/organizations/current/products", headers=headers)
    crm = next(item for item in listing.json() if item["product_code"] == "crm")
    assert crm["entitlement_status"] == "revoked"
    assert crm["installation_status"] == "active"


async def test_member_cannot_manage_product_installations(client: AsyncClient) -> None:
    headers, tenant_id = await _owner(client)
    from tests.test_deals import _member_token

    member_token = await _member_token(
        str(tenant_id), f"product-member-{uuid4().hex[:8]}@example.com", "member"
    )
    member_headers = {
        "Authorization": f"Bearer {member_token}",
        "X-Tenant-ID": str(tenant_id),
    }
    response = await client.post(
        "/api/v1/organizations/current/products/tasks/disable",
        headers=member_headers,
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_revoking_dependency_entitlement_suspends_dependents(client: AsyncClient) -> None:
    from app.modules.product_registry.service import (
        activate_product,
        resume_suspended_product,
        set_product_entitlement,
    )

    headers, tenant_id = await _owner(client)
    async with get_session_factory()() as session:
        await set_product_entitlement(
            session, tenant_id, "crm", granted=False, source="platform_test"
        )
    async with get_session_factory()() as session:
        installations = list(
            await session.scalars(
                select(TenantProductInstallation).where(
                    TenantProductInstallation.tenant_id == tenant_id
                )
            )
        )
    assert {row.product_code: row.status for row in installations} == {
        "crm": "suspended",
        "tasks": "suspended",
    }

    blocked = await client.get("/api/v1/tasks", headers=headers)
    assert blocked.status_code == 409

    async with get_session_factory()() as session:
        await set_product_entitlement(
            session, tenant_id, "crm", granted=True, source="platform_test"
        )
    async with get_session_factory()() as session:
        await resume_suspended_product(session, tenant_id, "crm")
    async with get_session_factory()() as session:
        await activate_product(session, tenant_id, headers_user_id(headers), "crm")
    async with get_session_factory()() as session:
        await resume_suspended_product(session, tenant_id, "tasks")
    async with get_session_factory()() as session:
        await activate_product(session, tenant_id, headers_user_id(headers), "tasks")

    restored = await client.get("/api/v1/tasks", headers=headers)
    assert restored.status_code == 200


def headers_user_id(headers: dict[str, str]) -> UUID:
    from app.core.security import decode_access_token

    return decode_access_token(headers["Authorization"].removeprefix("Bearer "))
