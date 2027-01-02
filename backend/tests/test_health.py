from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_liveness_endpoint() -> None:
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_requires_database_configuration(monkeypatch) -> None:
    from app.api.v1.endpoints import health
    from app.core.config import Settings

    monkeypatch.delenv("CRYSTAL_DATABASE_URL", raising=False)
    monkeypatch.setattr(health, "get_settings", lambda: Settings(_env_file=None, database_url=None))

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_not_configured"


def test_openapi_document_is_available() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "CRYSTAL PLATFORM"
