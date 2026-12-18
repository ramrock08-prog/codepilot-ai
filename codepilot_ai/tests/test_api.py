import uuid

from fastapi.testclient import TestClient

IDEMPOTENCY_KEY = "test-key-1234567890"


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_project_bootstrap(
    client: TestClient, auth_headers: dict[str, str], tenant_id: uuid.UUID
) -> None:
    me = client.get("/api/v1/orgs/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["id"] == str(tenant_id)

    created = client.post(
        f"/api/v1/orgs/{tenant_id}/projects",
        headers=auth_headers,
        json={"name": "New Project", "slug": "new-project"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["slug"] == "new-project"


def test_create_and_get_run(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    tenant_id: uuid.UUID,
) -> None:
    headers = {**auth_headers, "Idempotency-Key": IDEMPOTENCY_KEY}
    created = client.post(
        f"/api/v1/orgs/{tenant_id}/runs",
        headers=headers,
        json={"project_id": str(project_id), "goal": "fix the bug"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "queued"
    assert body["version"] == 1

    replay = client.post(
        f"/api/v1/orgs/{tenant_id}/runs",
        headers=headers,
        json={"project_id": str(project_id), "goal": "fix the bug"},
    )
    assert replay.status_code == 201
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert replay.json()["id"] == body["id"]

    conflict = client.post(
        f"/api/v1/orgs/{tenant_id}/runs",
        headers=headers,
        json={"project_id": str(project_id), "goal": "different goal"},
    )
    assert conflict.status_code == 409

    fetched = client.get(f"/api/v1/runs/{body['id']}", headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["goal"] == "fix the bug"


def test_run_transition_and_conflict(
    client: TestClient, auth_headers: dict[str, str], project_id: uuid.UUID
) -> None:
    created = client.post(
        "/api/v1/runs",
        headers={**auth_headers, "Idempotency-Key": "transition-key-1234"},
        json={"project_id": str(project_id), "goal": "fix another bug"},
    )
    run_id = created.json()["id"]

    started = client.post(
        f"/api/v1/runs/{run_id}/transition",
        headers=auth_headers,
        json={"to_status": "running", "expected_version": 1},
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    assert started.json()["version"] == 2

    conflict = client.post(
        f"/api/v1/runs/{run_id}/transition",
        headers=auth_headers,
        json={"to_status": "queued"},
    )
    assert conflict.status_code == 409

    version_conflict = client.post(
        f"/api/v1/runs/{run_id}/transition",
        headers=auth_headers,
        json={"to_status": "succeeded", "expected_version": 1},
    )
    assert version_conflict.status_code == 409


def test_requires_auth(client: TestClient) -> None:
    response = client.get(f"/api/v1/runs/{uuid.uuid4()}")
    assert response.status_code == 401
