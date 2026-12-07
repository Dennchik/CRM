from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.modules.audit.models import AuditLog
from tests.test_auth import REGISTER_PAYLOAD


async def _audit_rows() -> list[AuditLog]:
    async with get_session_factory()() as session:
        result = await session.scalars(select(AuditLog).order_by(AuditLog.created_at))
        return list(result)


async def test_register_writes_audit(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    rows = await _audit_rows()
    assert [row.action for row in rows] == ["organization.registered"]
    assert rows[0].tenant_id is not None
    assert rows[0].actor_id is not None
    assert rows[0].details == {"slug": REGISTER_PAYLOAD["organization_slug"]}


async def test_login_success_and_failure_audit(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    await client.post(
        "/api/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": REGISTER_PAYLOAD["password"]},
    )
    await client.post(
        "/api/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"},
    )

    rows = await _audit_rows()
    assert [row.action for row in rows] == [
        "organization.registered",
        "auth.login_success",
        "auth.login_failure",
    ]
    assert rows[1].actor_id is not None
    assert rows[2].details == {"reason": "wrong_password"}
