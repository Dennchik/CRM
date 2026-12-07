from httpx import AsyncClient

from tests.test_auth import REGISTER_PAYLOAD


async def test_login_rate_limited(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)

    for _ in range(10):
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"},
        )
        assert response.status_code == 401

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"},
    )

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


async def test_register_rate_limited(client: AsyncClient) -> None:
    for index in range(5):
        response = await client.post(
            "/api/v1/auth/register",
            json={
                **REGISTER_PAYLOAD,
                "organization_slug": f"org-{index}",
                "email": f"user{index}@example.com",
            },
        )
        assert response.status_code == 201

    response = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "organization_slug": "org-5", "email": "user5@example.com"},
    )

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
