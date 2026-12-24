from fastapi.testclient import TestClient


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_treats_valkey_as_optional(client: TestClient, monkeypatch) -> None:
    async def broken_redis():
        raise ConnectionError("valkey is not running")
        yield  # pragma: no cover

    monkeypatch.setattr("codepilot_ai.api.routes.health.get_redis", broken_redis)
    response = client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["database"] == "ok"
    assert body["valkey"] == "optional_unavailable"
