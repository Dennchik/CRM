from datetime import UTC, datetime, timedelta

import jwt
from httpx import AsyncClient

from app.core.config import get_settings
from tests.test_auth import REGISTER_PAYLOAD

AJAX = {"X-Requested-With": "XMLHttpRequest"}
REFRESH_COOKIE = "crystal_refresh"


async def _register(client: AsyncClient) -> str:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    assert response.status_code == 201
    return response.json()["access_token"]


def _cookie(client: AsyncClient) -> str:
    value = client.cookies.get(REFRESH_COOKIE)
    assert value
    return value


def _set_cookie(client: AsyncClient, value: str) -> None:
    client.cookies.set(REFRESH_COOKIE, value, path="/api/v1/auth")


async def test_register_sets_httponly_refresh_cookie(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    set_cookie = response.headers["set-cookie"]
    assert REFRESH_COOKIE in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie


async def test_refresh_rotates_and_reuse_revokes_family(client: AsyncClient) -> None:
    await _register(client)
    old_token = _cookie(client)

    rotated = await client.post("/api/v1/auth/refresh", headers=AJAX)
    assert rotated.status_code == 200
    new_token = _cookie(client)
    assert new_token != old_token

    _set_cookie(client, old_token)
    reuse = await client.post("/api/v1/auth/refresh", headers=AJAX)
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "invalid_refresh"

    _set_cookie(client, new_token)
    after_reuse = await client.post("/api/v1/auth/refresh", headers=AJAX)
    assert after_reuse.status_code == 401


async def test_logout_revokes_session_and_clears_cookie(client: AsyncClient) -> None:
    await _register(client)

    logout = await client.post("/api/v1/auth/logout", headers=AJAX)
    assert logout.status_code == 204
    assert "Max-Age=0" in logout.headers["set-cookie"]

    refresh = await client.post("/api/v1/auth/refresh", headers=AJAX)
    assert refresh.status_code == 401


async def test_expired_access_restored_by_refresh(client: AsyncClient) -> None:
    access = await _register(client)
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    user_id = me.json()["id"]

    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": user_id,
            "type": "access",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        },
        get_settings().secret_key,
        algorithm="HS256",
    )
    denied = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "invalid_token"

    refreshed = await client.post("/api/v1/auth/refresh", headers=AJAX)
    assert refreshed.status_code == 200
    restored = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"},
    )
    assert restored.status_code == 200


async def test_refresh_without_cookie_denied(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/refresh", headers=AJAX)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_refresh"


async def test_cookie_endpoints_require_ajax_header(client: AsyncClient) -> None:
    await _register(client)

    refresh = await client.post("/api/v1/auth/refresh")
    logout = await client.post("/api/v1/auth/logout")

    assert refresh.status_code == 403
    assert refresh.json()["error"]["code"] == "csrf_protection"
    assert logout.status_code == 403
    assert logout.json()["error"]["code"] == "csrf_protection"


async def test_logout_without_cookie_succeeds(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/logout", headers=AJAX)

    assert response.status_code == 204


async def test_session_hint_cookie_set_and_cleared(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    hints = [
        cookie
        for cookie in response.headers.get_list("set-cookie")
        if cookie.startswith("crystal_session_hint=")
    ]
    assert hints
    assert "HttpOnly" not in hints[0]
    assert "Path=/" in hints[0]
    assert client.cookies.get("crystal_session_hint") == "1"

    logout = await client.post("/api/v1/auth/logout", headers=AJAX)
    cleared = [
        cookie
        for cookie in logout.headers.get_list("set-cookie")
        if cookie.startswith("crystal_session_hint=")
    ]
    assert cleared
    assert "Max-Age=0" in cleared[0]
