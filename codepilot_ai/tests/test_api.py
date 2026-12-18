import uuid

from fastapi.testclient import TestClient

from codepilot_ai.api.main import create_app
from codepilot_ai.config import settings

client = TestClient(create_app())
headers = {"Authorization": f"Bearer {settings.api_key}"}


def test_healthz() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz() -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_create_and_get_run() -> None:
    project_id = uuid.uuid4()
    created = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"project_id": str(project_id), "goal": "fix the bug"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "queued"
    assert body["version"] == 1

    fetched = client.get(f"/api/v1/runs/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["goal"] == "fix the bug"


def test_run_transition_conflict() -> None:
    created = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"project_id": str(uuid.uuid4()), "goal": "fix another bug"},
    )
    run_id = created.json()["id"]
    conflict = client.post(
        f"/api/v1/runs/{run_id}/transition",
        headers=headers,
        json={"to_status": "succeeded"},
    )
    assert conflict.status_code == 409


def test_requires_auth() -> None:
    response = client.get(f"/api/v1/runs/{uuid.uuid4()}")
    assert response.status_code == 401
