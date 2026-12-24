# CodePilot AI API Documentation

- **Status:** Core contract implemented through Phase 14 (dev bearer auth); AI/verification endpoints added in v0.2.0 (see section 12 added below and `README.md`)
- **Base path:** `/api/v1`
- **Related:** [ADR-002](adr/0002-postgres-source-of-truth-and-outbox.md), [ADR-005](adr/0005-evidence-and-verification-model.md), [Database Design](DATABASE_DESIGN.md)

> **Implementation note:** The authentication, approval, snapshot, and SSE
> sections below describe the target contract. The currently implemented API
> uses a static bearer key (`CODEPILOT_API_KEY`) plus tenant headers and exposes
> the routes listed in section 12.

This document defines the HTTP contract between the dashboard/CLI and the control plane. It is intentionally small: only what the first vertical slice needs, with explicit extension points.

## 1. Conventions

| Topic | Rule |
|---|---|
| Format | JSON (`application/json; charset=utf-8`) except diffs, logs and SSE |
| Field names | `snake_case` |
| IDs | UUID strings |
| Timestamps | ISO 8601 UTC with `Z` suffix, e.g. `2026-12-18T14:03:11Z` |
| Unknown request fields | Rejected with `422` (strict schemas) |
| Null handling | `null` means explicitly absent; optional fields may be omitted |
| Resource addressing | Tenant-scoped collections live under `/orgs/{org_id}/...`; individual resources use globally unique IDs under `/api/v1/{resource}/{id}` |
| API versioning | Major version in the path (`/api/v1`). Additive changes are allowed within v1; breaking changes create `/api/v2` with a deprecation window |
| Request correlation | Clients may send `X-Request-Id`; the server echoes it and includes it in error bodies and logs |

## 2. Authentication and authorisation

### 2.1 Browser sessions

- `POST /auth/login` verifies email/password (Argon2id) and sets an `HttpOnly`, `Secure`, `SameSite=Lax` session cookie scoped to the site.
- The session is rotated on login and privilege change. `POST /auth/logout` revokes it.
- State-changing requests (`POST`, `PATCH`, `PUT`, `DELETE`) require a CSRF token in `X-CSRF-Token`, obtained from `GET /auth/me` (or the login response). The token is bound to the session.
- Idle and absolute session timeouts are configured server-side.

### 2.2 API tokens

- `Authorization: Bearer cp_<prefix>_<secret>` for CLI and automation.
- Tokens belong to a user and an organisation, are stored hashed, are shown once at creation, have scopes and an optional expiry, and can be revoked.
- Effective permission is the **intersection** of the user's role in the organisation and the token scopes.

### 2.3 Roles and scopes

| Role | Summary |
|---|---|
| `owner` | Full control: organisation settings (including AI policy), members, tokens, deletion |
| `admin` | Manage projects, repositories and members; approve high-risk patches; view audit log |
| `member` | Create snapshots and runs; approve normal-risk patches; read everything in the organisation |
| `viewer` | Read-only |

Token scopes: `read`, `projects:write`, `runs:write`, `approvals:write`, `audit:read`. A token can never exceed the user's role.

Cross-tenant resources return **404**, not 403, to avoid confirming existence. Unauthenticated requests return `401`.

### 2.4 Patch approval policy

- Every patch has a risk level (`low`, `medium`, `high`, `critical`) with recorded reasons.
- **Automatic escalation:** any change to a protected path (CI workflows, dependency manifests or lockfiles, security configuration, deployment/infrastructure files) or any test deletion or skip raises the risk to at least `high`.
- **Default `standard` policy:**
  - `low`/`medium`: `member` or above may approve; the run creator may self-approve.
  - `high`/`critical`: `admin` or `owner` is required. If the organisation has another owner/admin, the user who created the run may **not** approve it (separation of duties). If the creator is the only owner/admin (common in single-user self-hosting), self-approval is allowed and recorded with `self_approved: true` in the approval and the audit event.
- **Optional `strict` project policy:** `high`/`critical` always requires a second, distinct `owner`/`admin`, even in a single-user deployment (so it blocks until another reviewer exists).
- Tokens additionally need the `approvals:write` scope; `viewer` can never approve.
- Decisions are final and append-only. A different outcome requires a new patch or run. The server records the policy and risk level that were evaluated at decision time.

### 2.5 Snapshot source policy

`POST /orgs/{org_id}/repositories/{repository_id}/snapshots` accepts exactly one source. Every source produces an immutable snapshot pinned to content:

| Source | Request body | Rules |
|---|---|---|
| Git | `{"source_type":"git_url","commit_sha":"<sha>"}` (repository already stores the URL) | HTTPS only; host on the server allowlist; credentials only via a server-side integration reference, never in a URL or request body; fetcher disables hooks; branches/tags are resolved and pinned to a commit SHA |
| Local path | `{"source_type":"local_path","path":"<path>"}` | Self-hosted single-tenant mode only, and only under the server-configured `ingest.allowed_local_roots`; the server resolves symlinks and copies the tree; disabled by default in multi-tenant SaaS |
| Archive | `{"source_type":"archive","artifact_id":"<id>"}` | Uploaded through the pre-signed artifact flow (later phase); size and file-count limits; zip-bomb, symlink and path-traversal protection; extracted only by the trusted fetcher |

Client-supplied paths are never executed. Disallowed sources or paths return `403` or `422` with a specific error code.

## 3. Errors

Errors use RFC 9457 Problem Details with `Content-Type: application/problem+json`. The `type` values below are provisional URNs.

```json
{
  "type": "urn:codepilot:problem:run_not_cancellable",
  "title": "Run cannot be cancelled",
  "status": 409,
  "detail": "Run is already in a terminal state.",
  "instance": "/api/v1/runs/0192c6a1-7f3e-7b4a-9d0e-5f1a2b3c4d5e",
  "code": "run_not_cancellable",
  "request_id": "req_01J9Z4K7V3",
  "errors": []
}
```

| Status | Meaning |
|---|---|
| `400` | Malformed request or unsupported parameter combination |
| `401` | Missing or invalid authentication |
| `403` | Authenticated but role or scope is insufficient |
| `404` | Resource does not exist or is not in the caller's organisation |
| `409` | State conflict (run not cancellable, patch already decided, idempotency key reused with a different body) |
| `412` | Precondition failed (`If-Match` version mismatch) |
| `413` | Payload or archive too large |
| `422` | Schema validation failed; `errors` lists field-level issues |
| `429` | Rate limit or concurrency quota exceeded; `Retry-After` is set |
| `500` | Unexpected server error; details are logged, not returned |
| `503` | Dependency unavailable (database, queue, model provider, sandbox) |

Validation error example for `422`:

```json
{
  "type": "urn:codepilot:problem:validation_failed",
  "title": "Request validation failed",
  "status": 422,
  "code": "validation_failed",
  "request_id": "req_01J9Z4K7V3",
  "errors": [
    {"field": "snapshot_id", "code": "not_found", "message": "Snapshot does not exist in this organisation."}
  ]
}
```

## 4. Pagination, filtering, idempotency and concurrency

- **Pagination:** cursor-based. `?limit=20&cursor=<opaque>`; `limit` defaults to 20, maximum 100. Responses are `{"items": [...], "next_cursor": "..."}`; `next_cursor` is `null` on the last page. Ordering is newest first unless stated otherwise.
- **Filtering:** documented per collection (for example `status`, `kind`, `severity`). Unknown filters are rejected with `400`.
- **Idempotency:** `Idempotency-Key` header is **required** on `POST /orgs/{org_id}/runs`, snapshot creation and approval decisions. Keys are 8-128 visible ASCII characters. A replay with the same body returns the original status and body plus `Idempotent-Replayed: true`. The same key with a different body returns `409 idempotency_key_conflict`. Keys are retained for at least 24 hours.
- **Optimistic concurrency:** mutable resources expose an integer `version`. Approval decisions may send `If-Match: "<run.version>"` (the version the reviewer saw); a mismatch returns `412 stale_resource`. Double decisions are rejected with `409 patch_already_decided`.

## 5. Rate limits and quotas

| Surface | Provisional limit |
|---|---|
| Login | 5 attempts per minute per IP + account lockout backoff |
| Registration | 3 per hour per IP |
| Authenticated reads | 600 requests per minute per user |
| Run creation | 30 per minute per organisation, plus active-run concurrency quota |
| Artifact downloads | 60 per minute per user |

Rate-limited responses are `429` with `Retry-After`. Limit headers (`RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`) are planned. Values will be tuned in Phase 14 load testing.

## 6. Live updates (SSE)

`GET /runs/{run_id}/events` returns paginated JSON history by default and upgrades to Server-Sent Events when `Accept: text/event-stream` is sent.

- The SSE `id:` field equals the run event `seq`; the SSE `event:` field equals the event `type`.
- **Final v1 event types:** `run.updated`, `stage.started`, `stage.finished`, `finding.created`, `root_cause.updated`, `patch.proposed`, `verification.updated`, `run.awaiting_approval`, `run.completed`, `run.failed`, `run.cancelled`.
- Every event's `data:` is a JSON envelope: `{"run_id": "<uuid>", "seq": 42, "type": "stage.finished", "stage": "verify", "created_at": "2026-12-18T14:03:11Z", "data": {}}`. `stage` is present on stage events; `data` is optional and event-specific.
- `after_seq` (or the standard `Last-Event-ID` header) resumes strictly after a given sequence number.
- Without `after_seq` the stream starts from the first event and then follows live events.
- Heartbeat comments are sent periodically. The stream closes shortly after a terminal run event.
- SSE is a convenience layer; the same facts are available through JSON history and resource endpoints.

```text
id: 42
event: stage.finished
data: {"run_id":"0192c6a1-...","seq":42,"type":"stage.finished","stage":"verify","created_at":"2026-12-18T14:03:11Z","data":{}}
```

## 7. Endpoint summary

### 7.1 Authentication and account

| Method | Path | Purpose | Access |
|---|---|---|---|
| `POST` | `/auth/register` | Create account (when self-registration is enabled) | Public |
| `POST` | `/auth/login` | Start session, set cookie, return CSRF token | Public |
| `POST` | `/auth/logout` | Revoke session | Authenticated |
| `GET` | `/auth/me` | Current user, memberships, CSRF token | Authenticated |
| `GET` | `/auth/tokens` | List the user's API tokens (metadata only) | Authenticated |
| `POST` | `/auth/tokens` | Create an API token (secret returned once) | Authenticated |
| `DELETE` | `/auth/tokens/{token_id}` | Revoke a token | Token owner |

### 7.2 Organisations and members

| Method | Path | Purpose | Min role |
|---|---|---|---|
| `GET` | `/orgs` | List organisations the caller belongs to | Any member |
| `GET` | `/orgs/{org_id}` | Organisation details and policy | `viewer` |
| `PATCH` | `/orgs/{org_id}` | Update name/settings/AI policy | `owner` |
| `GET` | `/orgs/{org_id}/members` | List members | `viewer` |
| `POST` | `/orgs/{org_id}/members` | Add or invite a member | `admin` |
| `PATCH` | `/orgs/{org_id}/members/{user_id}` | Change role | `admin` (owner changes require `owner`) |
| `DELETE` | `/orgs/{org_id}/members/{user_id}` | Remove member | `admin` |

### 7.3 Projects, repositories and snapshots

| Method | Path | Purpose | Min role |
|---|---|---|---|
| `GET` | `/orgs/{org_id}/projects` | List projects | `viewer` |
| `POST` | `/orgs/{org_id}/projects` | Create project | `admin` |
| `GET` | `/projects/{project_id}` | Project detail | `viewer` |
| `PATCH` | `/projects/{project_id}` | Update settings, protected paths, budgets | `admin` |
| `DELETE` | `/projects/{project_id}` | Soft delete project | `admin` |
| `GET` | `/orgs/{org_id}/projects/{project_id}/repositories` | List repositories | `viewer` |
| `POST` | `/orgs/{org_id}/projects/{project_id}/repositories` | Register repository source | `admin` |
| `GET` | `/repositories/{repository_id}` | Repository detail | `viewer` |
| `POST` | `/orgs/{org_id}/repositories/{repository_id}/snapshots` | Ingest and pin a snapshot (async) | `member` |
| `GET` | `/snapshots/{snapshot_id}` | Snapshot status and metadata | `viewer` |
| `GET` | `/snapshots/{snapshot_id}/files` | Paginated file listing with filters | `viewer` |
| `GET` | `/snapshots/{snapshot_id}/symbols` | Symbol search (query, kind, path) | `viewer` |

### 7.4 Runs

| Method | Path | Purpose | Min role |
|---|---|---|---|
| `POST` | `/orgs/{org_id}/runs` | Create a run (requires `Idempotency-Key`) | `member` |
| `GET` | `/orgs/{org_id}/runs` | List runs (filter by project, snapshot, status, kind) | `viewer` |
| `GET` | `/runs/{run_id}` | Run detail, current stage and counters | `viewer` |
| `POST` | `/runs/{run_id}/cancel` | Request cooperative cancellation | `member` |
| `GET` | `/runs/{run_id}/events` | Event history (JSON) or live stream (SSE) | `viewer` |
| `GET` | `/runs/{run_id}/report` | Machine-readable report | `viewer` |
| `GET` | `/runs/{run_id}/findings` | Findings for the run | `viewer` |
| `GET` | `/runs/{run_id}/patches` | Patch proposals for the run | `viewer` |

### 7.5 Findings, root causes and patches

| Method | Path | Purpose | Min role |
|---|---|---|---|
| `GET` | `/findings/{finding_id}` | Finding with evidence summary | `viewer` |
| `GET` | `/findings/{finding_id}/evidence` | Evidence records for the finding | `viewer` |
| `GET` | `/findings/{finding_id}/root-cause` | Root cause for the finding | `viewer` |
| `GET` | `/root-causes/{root_cause_id}` | Root cause with causal chain | `viewer` |
| `GET` | `/patches/{patch_id}` | Patch proposal metadata and explanation | `viewer` |
| `GET` | `/patches/{patch_id}/diff` | Unified diff (`text/x-diff`) | `viewer` |
| `POST` | `/patches/{patch_id}/approvals` | Approve, reject or request changes (requires `Idempotency-Key`; `approvals:write` scope for tokens) | `member` (high-risk: `admin`) |

### 7.6 Verification, benchmarks and artifacts

| Method | Path | Purpose | Min role |
|---|---|---|---|
| `GET` | `/patches/{patch_id}/verifications` | Verification history | `viewer` |
| `GET` | `/verifications/{verification_id}` | Verdict, checks and evidence references | `viewer` |
| `GET` | `/patches/{patch_id}/benchmarks` | Benchmark results for the patch | `viewer` |
| `GET` | `/benchmarks/{benchmark_id}` | Benchmark detail, statistics and raw sample link | `viewer` |
| `GET` | `/artifacts/{artifact_id}` | Artifact metadata | `viewer` |
| `GET` | `/artifacts/{artifact_id}/download` | Short-lived signed URL or stream after authorisation | `viewer` |

### 7.7 Audit and health

| Method | Path | Purpose | Access |
|---|---|---|---|
| `GET` | `/orgs/{org_id}/audit-events` | Audit log (filter by actor, action, resource, time) | `admin` |
| `GET` | `/healthz` | Liveness (outside `/api/v1`) | Public, internal network |
| `GET` | `/readyz` | Database/queue readiness (outside `/api/v1`) | Public, internal network |
| `GET` | `/metrics` | Prometheus metrics (outside `/api/v1`) | Internal only |

## 8. Examples

### 8.1 Create a run

```http
POST /api/v1/orgs/0192c6a1-1111-7b4a-9d0e-5f1a2b3c4d5e/runs
Authorization: Bearer cp_...
Idempotency-Key: 8f2c1d9e-4b7a-4c2e-9f10-2d6b8a1c3e5f
Content-Type: application/json

{
  "snapshot_id": "0192c6a1-2222-7b4a-9d0e-5f1a2b3c4d5e",
  "kind": "full",
  "config": {
    "verify": {"run_full_suite": true, "generate_tests": true},
    "optimize": false,
    "budgets": {"max_model_cost_usd": 0.50, "max_wall_seconds": 1800}
  }
}
```

`202 Accepted`:

```json
{
  "id": "0192c6a1-3333-7b4a-9d0e-5f1a2b3c4d5e",
  "org_id": "0192c6a1-1111-7b4a-9d0e-5f1a2b3c4d5e",
  "project_id": "0192c6a1-4444-7b4a-9d0e-5f1a2b3c4d5e",
  "snapshot_id": "0192c6a1-2222-7b4a-9d0e-5f1a2b3c4d5e",
  "kind": "full",
  "status": "queued",
  "current_stage": "ingest",
  "version": 1,
  "created_at": "2026-12-18T14:00:00Z",
  "links": {
    "self": "/api/v1/runs/0192c6a1-3333-7b4a-9d0e-5f1a2b3c4d5e",
    "events": "/api/v1/runs/0192c6a1-3333-7b4a-9d0e-5f1a2b3c4d5e/events",
    "report": "/api/v1/runs/0192c6a1-3333-7b4a-9d0e-5f1a2b3c4d5e/report"
  }
}
```

Run `status` and `current_stage` values are defined in ADR-002. The API never reports a stage as complete before its database transaction has committed.

### 8.2 Verification with an honest partial verdict

```json
{
  "id": "0192c6a1-5555-7b4a-9d0e-5f1a2b3c4d5e",
  "org_id": "0192c6a1-1111-7b4a-9d0e-5f1a2b3c4d5e",
  "run_id": "0192c6a1-3333-7b4a-9d0e-5f1a2b3c4d5e",
  "patch_id": "0192c6a1-6666-7b4a-9d0e-5f1a2b3c4d5e",
  "attempt": 1,
  "verdict": "partial",
  "verdict_reason": "no_existing_regression_suite",
  "environment": {
    "runtime_tier": "tier0",
    "image_digest": "sha256:...",
    "python_version": "3.12.8"
  },
  "checks": [
    {"level": "L0", "name": "ruff + syntax", "status": "passed", "evidence_id": "0192c6a1-7777-..."},
    {"level": "L1", "name": "tests/test_repro.py::test_issue_42", "status": "passed", "evidence_id": "0192c6a1-8888-...", "details": {"origin": "generated", "failed_on_base": true}},
    {"level": "L2", "name": "existing test suite", "status": "not_applicable", "details": {"reason": "no_existing_tests"}},
    {"level": "L4", "name": "security re-scan and policy review", "status": "passed", "evidence_id": "0192c6a1-9999-..."}
  ],
  "started_at": "2026-12-18T14:04:00Z",
  "finished_at": "2026-12-18T14:05:12Z"
}
```

### 8.3 Approval decision

```http
POST /api/v1/patches/0192c6a1-6666-7b4a-9d0e-5f1a2b3c4d5e/approvals
Authorization: Bearer cp_...
Idempotency-Key: 1c0f4e8a-2b6d-4f9c-8a7e-3d5b9c2f1a6e
If-Match: "7"
Content-Type: application/json

{"decision": "approved", "comment": "Regression suite not available; accepting with manual follow-up."}
```

`201 Created` returns the approval record and the updated run (moving out of `awaiting_approval`). Rejection ends the run without export. Requesting changes keeps the run open for another repair attempt within its bounded repair budget.

## 9. Out of scope for this draft

Planned for later phases, not part of the first vertical slice:

- Git provider OAuth, branch creation and pull-request export (always after human approval).
- Org invitations by email, SSO/SAML/SCIM, SCIM provisioning.
- Webhooks and event subscriptions.
- Global search across runs, findings and patches.
- Billing, usage metering and plans.
- Pre-signed direct artifact upload and repository archive upload.
- Streaming logs from the sandbox (initially fetched as artifacts after a step finishes).
- Bulk actions and saved filters.

## 10. Open questions

- Whether high-risk approval needs a dedicated reviewer role beyond `admin`/`owner`; the `strict` policy covers the common separation-of-duties case.
- Whether raw sandbox log lines should be streamed live or fetched as artifacts after a step (artifacts first).
- Whether to expose a search endpoint backed by PostgreSQL full-text search.
- Rate-limit values and quota tiers after load testing (the limits in section 5 are configurable defaults).
- Exact upload flow for repository archives and artifact size limits (later phase).
---

## 12. Implemented v0.2.0 AI, verification and workspace endpoints

All endpoints below live under `/api/v1` and require the dev bearer token
(`Authorization: Bearer <CODEPILOT_API_KEY>`).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/projects` | List projects (auto-provisions the tenant's default project) |
| POST | `/projects` | Create a project |
| GET | `/runs` | List runs for the tenant |
| GET | `/runs/{run_id}/events` | Ordered run events |
| GET | `/runs/{run_id}/artifacts` | Append-only artifacts (execution, rca, patch, tests, review, verification, security) |
| POST | `/runs/{run_id}/sandbox-execute` | Execute code/tests in the sandbox and persist evidence |
| POST | `/runs/{run_id}/patch-execute` | Apply a patch or patched code and re-execute |
| POST | `/runs/{run_id}/analyze` | Structured, evidence-checked root-cause analysis |
| POST | `/runs/{run_id}/propose-patch` | Structured patch proposal with unified diff |
| POST | `/runs/{run_id}/generate-tests` | Structured regression tests |
| POST | `/runs/{run_id}/review` | Structured patch review |
| POST | `/runs/{run_id}/verify` | L0-L4 verification report and verdict |
| POST | `/runs/{run_id}/solve` | Bounded propose -> verify -> feedback repair loop |
| POST | `/runs/{run_id}/security-scan` | Ruff + Bandit findings (SARIF-normalised internally) |
| GET | `/models/status` | Provider reachability, profile models, tenant policy and sandbox tier |
| GET/PATCH | `/orgs/me/ai-policy` | Tenant AI policy and external provider allowlist |
| GET | `/models/calls` | Recent model call telemetry (tokens, latency, cost estimate, outcome) |

Errors continue to use FastAPI's `{"detail": ...}` JSON shape. External provider
calls are blocked with `403` when tenant policy is `local_only`; exhausted budgets
return `429`; provider failures return `503`.
