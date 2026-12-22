from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import UUID

from httpx import AsyncClient
from PIL import Image

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.modules.identity_access.models import Membership
from app.modules.identity_access.service import PRESENCE_TIMEOUT, is_online

REGISTER_PAYLOAD = {
    "organization_name": "Тестовая организация",
    "organization_slug": "test-org",
    "email": "owner@example.com",
    "password": "strong-password-123",
    "full_name": "Владелец Организации",
}


async def test_avatar_upload_is_private_and_validated(
    client: AsyncClient, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "avatar_storage_path", str(tmp_path))
    image = BytesIO()
    Image.new("RGB", (640, 480), "#5874b4").save(image, format="PNG")
    photo = image.getvalue()

    assert (await client.put("/api/v1/auth/avatar", content=photo)).status_code == 401
    registered = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/avatar", headers=headers)).status_code == 404
    invalid = await client.put("/api/v1/auth/avatar", content=b"not an image", headers=headers)
    assert invalid.status_code == 422

    uploaded = await client.put("/api/v1/auth/avatar", content=photo, headers=headers)
    assert uploaded.status_code == 200
    assert uploaded.json()["has_avatar"] is True
    response = await client.get("/api/v1/auth/avatar", headers=headers)
    assert response.status_code == 200
    with Image.open(BytesIO(response.content)) as saved:
        assert saved.size == (512, 512)
        assert saved.format == "JPEG"

    other = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "email": "other@example.com", "organization_slug": "other-org"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/avatar", headers=other_headers)).status_code == 404


async def test_profile_edit_requires_auth_and_separates_organization_data(
    client: AsyncClient,
) -> None:
    payload = {
        "first_name": "  Анна  ",
        "last_name": "Иванова",
        "middle_name": "Петровна",
        "job_title": "Директор",
        "department": "Продажи",
        "gender": "Женский",
        "notification_language": "Русский",
    }
    assert (await client.patch("/api/v1/auth/profile", json=payload)).status_code == 401
    registered = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    tenant_a = me["memberships"][0]["tenant_id"]
    other = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "email": "other@example.com", "organization_slug": "other-org"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    tenant_b = (await client.get("/api/v1/auth/me", headers=other_headers)).json()["memberships"][
        0
    ]["tenant_id"]
    assert (
        await client.patch(
            "/api/v1/auth/profile", json=payload, headers={**headers, "X-Tenant-ID": tenant_b}
        )
    ).status_code == 403
    async with get_session_factory()() as session:
        session.add(
            Membership(user_id=UUID(me["id"]), tenant_id=UUID(tenant_b), role_code="member")
        )
        await session.commit()
    edited = await client.patch(
        "/api/v1/auth/profile", json=payload, headers={**headers, "X-Tenant-ID": tenant_a}
    )
    assert edited.status_code == 200
    result = edited.json()
    assert result["full_name"] == "Анна Иванова Петровна"
    assert result["email"] == REGISTER_PAYLOAD["email"]
    memberships = {item["tenant_id"]: item for item in result["memberships"]}
    assert memberships[tenant_a]["job_title"] == "Директор"
    assert memberships[tenant_b]["job_title"] is None
    invalid = await client.patch(
        "/api/v1/auth/profile",
        json={**payload, "first_name": "  "},
        headers={**headers, "X-Tenant-ID": tenant_a},
    )
    assert invalid.status_code == 422
    assert (await client.get("/api/v1/auth/me", headers=headers)).json()[
        "full_name"
    ] == "Анна Иванова Петровна"


def test_presence_expires_after_timeout() -> None:
    now = datetime.now(UTC)
    assert not is_online(None, now)
    assert is_online(now - PRESENCE_TIMEOUT + timedelta(seconds=1), now)
    assert not is_online(now - PRESENCE_TIMEOUT, now)


async def test_presence_requires_authentication_and_records_heartbeat(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/auth/presence")).status_code == 401
    assert (await client.get("/api/v1/auth/presence")).status_code == 401
    registered = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/presence", headers=headers)).json() == {"online": False}
    assert (await client.post("/api/v1/auth/presence", headers=headers)).json() == {"online": True}
    assert (await client.get("/api/v1/auth/presence", headers=headers)).json() == {"online": True}
    other = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "email": "other@example.com", "organization_slug": "other-org"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/presence", headers=other_headers)).json() == {
        "online": False
    }


async def test_register_creates_owner_and_returns_token(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]

    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    )
    assert me.status_code == 200
    data = me.json()
    assert data["email"] == REGISTER_PAYLOAD["email"]
    assert data["full_name"] == REGISTER_PAYLOAD["full_name"]
    assert len(data["memberships"]) == 1
    assert data["memberships"][0]["role_code"] == "owner"
    assert data["memberships"][0]["is_active"] is True


async def test_register_duplicate_email_conflict(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    response = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "organization_slug": "other-org"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"


async def test_register_duplicate_slug_conflict(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    response = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "email": "another@example.com"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "organization_slug_taken"


async def test_register_weak_password_validation(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register", json={**REGISTER_PAYLOAD, "password": "123"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_login_success(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": REGISTER_PAYLOAD["password"]},
    )

    assert response.status_code == 200
    assert response.json()["access_token"]


async def test_login_wrong_password(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_login_unknown_email(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "ghost@example.com", "password": "whatever-123"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_me_requires_token(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


async def test_me_invalid_token(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-valid-token"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"
