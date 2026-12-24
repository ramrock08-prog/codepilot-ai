from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from codepilot_ai.api.routes import ai as ai_routes
from codepilot_ai.application.ai_workflows import (
    _advance_stage,
    _normalize_test_code,
    unified_diff,
)
from codepilot_ai.application.model_errors import ProviderResult
from codepilot_ai.application.model_gateway import ModelGateway
from codepilot_ai.application.verification import VerificationCheck, VerificationReport
from codepilot_ai.config import Settings

BUGGY = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(a % b, b)\n"
FIXED = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(b, a % b)\n"
TESTS = "def test_gcd():\n    assert solution.gcd(35, 21) == 7\n"

RCA_JSON = json.dumps(
    {
        "root_cause": "The recursive arguments are swapped.",
        "explanation": "gcd must recurse with (b, a % b), not (a % b, b), otherwise recursion does not shrink correctly.",
        "error_category": "logic_error",
        "suspected_line": 4,
        "evidence": ["return gcd(a % b, b)"],
        "recommended_fix": "Swap the arguments in the recursive call.",
        "confidence": "high",
    }
)
PATCH_JSON = json.dumps(
    {
        "root_cause": "Recursive arguments are swapped.",
        "patched_code": FIXED,
        "explanation": "Swap the arguments in the recursive call.",
        "changes": ["line 4: gcd(a % b, b) -> gcd(b, a % b)"],
        "risk": "low",
    }
)
TESTS_JSON = json.dumps(
    {
        "tests": "def test_gcd_basic():\n    assert solution.gcd(35, 21) == 7\n\ndef test_gcd_zero():\n    assert solution.gcd(7, 0) == 7\n",
        "rationale": "Covers a normal case and the base case.",
        "test_summary": ["test_gcd_basic", "test_gcd_zero"],
    }
)
REVIEW_JSON = json.dumps(
    {"risk": "low", "summary": "Minimal one-line fix.", "concerns": []}
)


class ScriptedProvider:
    name = "ollama"

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> ProviderResult:
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("provider called more times than scripted")
        return ProviderResult(text=self.responses.pop(0), input_tokens=50, output_tokens=30)


def _settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        ai_provider="ollama",
        ai_max_repair_attempts=1,
    )


def _create_run(client: TestClient, auth_headers: dict[str, str], project_id: uuid.UUID) -> dict:
    response = client.post(
        "/api/v1/runs",
        headers={**auth_headers, "Idempotency-Key": "ai-flow-key-12345"},
        json={
            "project_id": str(project_id),
            "goal": "Fix gcd so gcd(35, 21) returns 7",
            "source_code": BUGGY,
            "test_code": TESTS,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_ai_workflow_endpoints_persist_artifacts_and_events(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    monkeypatch,
) -> None:
    provider = ScriptedProvider([RCA_JSON, PATCH_JSON, TESTS_JSON, REVIEW_JSON])
    settings = _settings()

    def fake_gateway(session=None):
        return ModelGateway({"ollama": provider}, settings, session=session)

    monkeypatch.setattr(ai_routes, "build_gateway", fake_gateway)
    run = _create_run(client, auth_headers, project_id)
    run_id = run["id"]
    assert run["source_code"] == BUGGY
    assert run["test_code"] == TESTS

    rca = client.post(f"/api/v1/runs/{run_id}/analyze", headers=auth_headers)
    assert rca.status_code == 200, rca.text
    rca_body = rca.json()
    assert rca_body["kind"] == "rca"
    assert rca_body["content"]["root_cause"].startswith("The recursive arguments")
    assert rca_body["content"]["_meta"]["provider"] == "ollama"
    assert rca_body["content"]["_meta"]["input_tokens"] == 50

    patch = client.post(f"/api/v1/runs/{run_id}/propose-patch", headers=auth_headers)
    assert patch.status_code == 200, patch.text
    patch_body = patch.json()
    assert "return gcd(b, a % b)" in patch_body["content"]["patched_code"]
    assert "-    return gcd(a % b, b)\n+    return gcd(b, a % b)" in patch_body["content"]["diff"]

    tests = client.post(f"/api/v1/runs/{run_id}/generate-tests", headers=auth_headers)
    assert tests.status_code == 200, tests.text
    assert "def test_gcd_basic" in tests.json()["content"]["tests"]

    review = client.post(f"/api/v1/runs/{run_id}/review", headers=auth_headers)
    assert review.status_code == 200, review.text
    assert review.json()["content"]["risk"] == "low"

    artifacts = client.get(f"/api/v1/runs/{run_id}/artifacts", headers=auth_headers)
    assert artifacts.status_code == 200
    kinds = [item["kind"] for item in artifacts.json()]
    assert kinds == ["rca", "patch", "tests", "review"]

    events = client.get(f"/api/v1/runs/{run_id}/events", headers=auth_headers)
    assert events.status_code == 200
    event_types = [item["event_type"] for item in events.json()]
    assert "ai.rca" in event_types
    assert "ai.patch" in event_types
    assert "ai.tests" in event_types
    assert "ai.review" in event_types

    calls = client.get("/api/v1/models/calls", headers=auth_headers)
    assert calls.status_code == 200
    assert len(calls.json()) == 4
    assert all(call["outcome"] == "ok" for call in calls.json())


def test_analyze_rejects_fabricated_evidence(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    monkeypatch,
) -> None:
    fabricated = json.dumps(
        {
            "root_cause": "Something is wrong somewhere.",
            "explanation": "No real quote.",
            "error_category": "logic_error",
            "suspected_line": 99,
            "evidence": ["this line does not exist in the code"],
            "recommended_fix": "Rewrite everything.",
            "confidence": "low",
        }
    )
    provider = ScriptedProvider([fabricated, fabricated])
    monkeypatch.setattr(
        ai_routes,
        "build_gateway",
        lambda session=None: ModelGateway({"ollama": provider}, _settings(), session=session),
    )
    run = _create_run(client, auth_headers, project_id)
    response = client.post(f"/api/v1/runs/{run['id']}/analyze", headers=auth_headers)
    assert response.status_code == 503
    assert "evidence" in response.text
    artifacts = client.get(f"/api/v1/runs/{run['id']}/artifacts", headers=auth_headers)
    assert artifacts.json() == []


def test_verify_endpoint_persists_report_and_updates_run(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    monkeypatch,
) -> None:
    provider = ScriptedProvider([PATCH_JSON])
    monkeypatch.setattr(
        ai_routes,
        "build_gateway",
        lambda session=None: ModelGateway({"ollama": provider}, _settings(), session=session),
    )
    run = _create_run(client, auth_headers, project_id)
    run_id = run["id"]
    assert client.post(f"/api/v1/runs/{run_id}/propose-patch", headers=auth_headers).status_code == 200

    def fake_verify_patch(**kwargs):
        assert kwargs["patched_code"] == FIXED
        assert kwargs["test_code"] == TESTS
        return VerificationReport(
            verdict="verified",
            summary="Patch is verified by executed tests.",
            checks=[
                VerificationCheck("L0", "syntax", "passed", "valid"),
                VerificationCheck("L1", "existing tests pass on patch", "passed", "1/1"),
            ],
        )

    monkeypatch.setattr(ai_routes, "verify_patch", fake_verify_patch)
    response = client.post(f"/api/v1/runs/{run_id}/verify", headers=auth_headers, json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] == "verified"
    assert body["kind"] == "verification"
    assert body["checks"][1]["status"] == "passed"

    artifacts = client.get(f"/api/v1/runs/{run_id}/artifacts", headers=auth_headers).json()
    assert any(item["kind"] == "verification" for item in artifacts)
    events = client.get(f"/api/v1/runs/{run_id}/events", headers=auth_headers).json()
    assert any(item["event_type"] == "verification.verified" for item in events)


def test_unified_diff_keeps_changed_lines_on_separate_rows() -> None:
    diff = unified_diff(BUGGY, FIXED)
    assert "-    return gcd(a % b, b)\n+    return gcd(b, a % b)\n" in diff
    assert "-    return gcd(a % b, b)+" not in diff


def test_advance_stage_does_not_downgrade_a_succeeded_verified_run() -> None:
    from types import SimpleNamespace

    run = SimpleNamespace(status="succeeded", current_stage="verification:verified")
    _advance_stage(run, "rca")
    assert run.current_stage == "verification:verified"

    failed_run = SimpleNamespace(status="failed", current_stage="verification:failed")
    _advance_stage(failed_run, "rca")
    assert failed_run.current_stage == "rca"


def test_normalize_generated_tests_fixes_indentation_and_fences() -> None:
    raw = "```python\ndef test_gcd():\nassert solution.gcd(35, 21) == 7\n\ndef test_zero():\nassert solution.gcd(7, 0) == 7\n```"
    fixed = _normalize_test_code(raw)
    assert "    assert solution.gcd(35, 21) == 7" in fixed
    assert "    assert solution.gcd(7, 0) == 7" in fixed
    assert "```" not in fixed


def test_solve_endpoint_retries_after_failed_verification(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    monkeypatch,
) -> None:
    wrong_patch = json.dumps(
        {
            "root_cause": "Recursive arguments are swapped.",
            "patched_code": "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(a, b)\n",
            "explanation": "attempt one",
            "changes": [],
            "risk": "low",
        }
    )
    provider = ScriptedProvider([wrong_patch, PATCH_JSON])
    monkeypatch.setattr(
        ai_routes,
        "build_gateway",
        lambda session=None: ModelGateway({"ollama": provider}, _settings(), session=session),
    )
    run = _create_run(client, auth_headers, project_id)
    run_id = run["id"]

    reports = [
        VerificationReport(
            verdict="failed",
            summary="Patch did not pass the provided tests (L1 failed).",
            checks=[
                VerificationCheck(
                    "L1",
                    "existing tests pass on patch",
                    "failed",
                    "0/1 tests passed on patched code",
                    {"patched": {"test_failures": ["test_gcd: AssertionError"]}},
                )
            ],
        ),
        VerificationReport(
            verdict="verified",
            summary="Patch is verified by executed tests.",
            checks=[VerificationCheck("L1", "existing tests pass on patch", "passed", "1/1")],
        ),
    ]
    calls = {"count": 0}

    def fake_verify_patch(**kwargs):
        report = reports[min(calls["count"], len(reports) - 1)]
        calls["count"] += 1
        return report

    monkeypatch.setattr(ai_routes, "verify_patch", fake_verify_patch)

    response = client.post(f"/api/v1/runs/{run_id}/solve", headers=auth_headers, json={"max_attempts": 2})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["solved"] is True
    assert body["final_verdict"] == "verified"
    assert len(body["attempts"]) == 2
    assert body["attempts"][0]["verification"]["verdict"] == "failed"
    assert body["attempts"][1]["verification"]["verdict"] == "verified"
    # The second repair prompt must include the failed verification feedback.
    assert "previous_failed_verification" in provider.calls[1]["prompt"]


def test_ai_policy_and_status_endpoints(client: TestClient, auth_headers: dict[str, str]) -> None:
    status_response = client.get("/api/v1/models/status", headers=auth_headers)
    assert status_response.status_code == 200, status_response.text
    status = status_response.json()
    assert "ollama" in status["providers"]
    assert "sandbox" in status
    assert status["tenant"]["ai_policy"] == "local_only"

    patched = client.patch(
        "/api/v1/orgs/me/ai-policy",
        headers=auth_headers,
        json={"ai_policy": "external_allowed", "allowed_providers": ["groq"]},
    )
    assert patched.status_code == 200
    fetched = client.get("/api/v1/orgs/me/ai-policy", headers=auth_headers)
    assert fetched.json() == {"ai_policy": "external_allowed", "allowed_providers": ["groq"]}

    invalid = client.patch(
        "/api/v1/orgs/me/ai-policy",
        headers=auth_headers,
        json={"ai_policy": "external_allowed", "allowed_providers": ["mystery"]},
    )
    assert invalid.status_code == 400


def test_patch_run_updates_editor_content_and_body_optional_endpoints(
    client: TestClient,
    auth_headers: dict[str, str],
    project_id: uuid.UUID,
    monkeypatch,
) -> None:
    run = _create_run(client, auth_headers, project_id)
    run_id = run["id"]
    new_code = "def gcd(a, b):\n    while b:\n        a, b = b, a % b\n    return a\n"
    new_tests = "def test_gcd():\n    assert solution.gcd(35, 21) == 7\n"
    updated = client.patch(
        f"/api/v1/runs/{run_id}",
        headers=auth_headers,
        json={"goal": "Issues with gcd", "source_code": new_code, "test_code": new_tests},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["source_code"] == new_code
    assert updated.json()["test_code"] == new_tests
    assert updated.json()["goal"] == "Issues with gcd"

    missing = client.patch(
        f"/api/v1/runs/{uuid.uuid4()}", headers=auth_headers, json={"goal": "x"}
    )
    assert missing.status_code == 404

    monkeypatch.setattr(
        ai_routes,
        "verify_patch",
        lambda **kwargs: VerificationReport(
            verdict="verified",
            summary="verified",
            checks=[VerificationCheck("L0", "syntax", "passed", "ok")],
        ),
    )
    # No JSON body at all (previously returned 422).
    verification = client.post(f"/api/v1/runs/{run_id}/verify", headers=auth_headers)
    assert verification.status_code == 400  # no patch proposal exists yet
    patch = client.post(
        f"/api/v1/runs/{run_id}/verify",
        headers=auth_headers,
        json={"patched_code": FIXED},
    )
    assert patch.status_code == 200
    assert patch.json()["verdict"] == "verified"

    scan = client.post(f"/api/v1/runs/{run_id}/security-scan", headers=auth_headers)
    assert scan.status_code == 200
    assert "findings" in scan.json()["content"]


def test_project_slug_conflict_returns_409(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    payload = {"name": "Test Project", "slug": "test-project-dup"}
    first = client.post("/api/v1/projects", headers=auth_headers, json=payload)
    assert first.status_code == 201
    second = client.post("/api/v1/projects", headers=auth_headers, json=payload)
    assert second.status_code == 409


def test_latest_artifact_keeps_insertion_order_within_same_second() -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from codepilot_ai.application.ai_workflows import add_artifact, get_latest_artifact
    from codepilot_ai.infrastructure.database import Base
    from codepilot_ai.infrastructure.models import Organization, Project, Run

    async def scenario() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                org_id = uuid.uuid4()
                session.add(Organization(id=org_id, name="T", slug="t-order"))
                await session.flush()
                project = Project(id=uuid.uuid4(), org_id=org_id, name="P", slug="p")
                session.add(project)
                await session.flush()
                run = Run(id=uuid.uuid4(), org_id=org_id, project_id=project.id, goal="g")
                session.add(run)
                await session.flush()
                first = await add_artifact(
                    session, org_id=org_id, run_id=run.id, kind="patch", content={"n": 1}
                )
                second = await add_artifact(
                    session, org_id=org_id, run_id=run.id, kind="patch", content={"n": 2}
                )
                latest = await get_latest_artifact(
                    session, org_id=org_id, run_id=run.id, kind="patch"
                )
                assert latest is not None
                assert latest.id == second.id
                assert latest.id != first.id
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_workspace_lists_projects_runs_and_events(
    client: TestClient, auth_headers: dict[str, str], project_id: uuid.UUID
) -> None:
    projects = client.get("/api/v1/projects", headers=auth_headers)
    assert projects.status_code == 200
    assert projects.json()[0]["id"] == str(project_id)

    run = _create_run(client, auth_headers, project_id)
    runs = client.get("/api/v1/runs", headers=auth_headers)
    assert runs.status_code == 200
    assert any(item["id"] == run["id"] for item in runs.json())

    events = client.get(f"/api/v1/runs/{run['id']}/events", headers=auth_headers)
    assert events.status_code == 200
    assert events.json()[0]["event_type"] == "run.queued"
