# CodePilot AI

[![CI](https://github.com/ramrock08-prog/codepilot-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/ramrock08-prog/codepilot-ai/actions/workflows/ci.yml)
[![License: TBD](https://img.shields.io/badge/license-TBD-lightgrey.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/frontend-React%2019-61dafb.svg)](https://react.dev/)

**Verification-first AI debugging, repair, and optimisation for Python code.**

- Repository: <https://github.com/ramrock08-prog/codepilot-ai>
- Live demo: <https://codepilot-ai-y0ts.onrender.com> (demo API key `dev-api-key`)
- Documentation: [`docs/README.md`](docs/README.md)

## Overview

CodePilot AI investigates a Python defect, explains the root cause with evidence,
proposes a minimal patch, generates regression tests, and proves the fix by
executing code in an isolated sandbox. A patch is labelled **Verified** only when
executed checks say so — never because a model is confident.

CodePilot AI treats verification as the product. It keeps deterministic tools —
the Python compiler, Ruff, Bandit, and the test runner — as the source of truth.
AI is used to explain, propose, and iterate, while every artifact and verdict is
stored with evidence in an auditable run timeline.

- **Status:** MVP / demo. Phases 0–14 are implemented at MVP/demo level; honest
  limitations are tracked in
  [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md).
- **Backend:** FastAPI + SQLAlchemy (async) + PostgreSQL/SQLite + Alembic.
- **Frontend:** React 19 + Vite dashboard served by FastAPI from `frontend/dist`.
- **AI:** Model Gateway with local Ollama (default) and policy-gated Gemini/Groq.
- **Sandbox:** hardened Docker (Tier 0) locally, gVisor (Tier 1) configuration,
  and remote PaizaIO/Wandbox backends for deployments without a Docker daemon.

## Problem statement

Debugging and repair workflows are fragmented across search, stack traces,
manual reproduction, patch editing, regression tests, and code review. LLM-only
agents can speed up each step, but they can also hallucinate root causes, invent
test results, or claim a fix works without executing anything.

CodePilot AI addresses this by:

- running code and tests in an isolated sandbox with recorded evidence;
- validating root-cause claims against real source and error context;
- producing minimal unified diffs that are syntax-checked before storage;
- generating regression tests and running them during verification;
- assigning `verified`, `partial`, `unverified`, or `failed` verdicts from
  executed checks;
- keeping every artifact, event, and model call on a tenant-scoped audit trail;
- refusing external model providers unless the tenant explicitly allows them.

## Key features

### Verification-first repair workflow

| Step | What happens | Endpoint |
| --- | --- | --- |
| Run code | Execute Python + stdlib tests in an isolated sandbox and store stdout/stderr, test counts, symptoms, and a verdict | `POST /api/v1/runs/{run_id}/sandbox-execute` |
| Root-cause analysis | Structured RCA with evidence IDs validated against real source/error context | `POST /api/v1/runs/{run_id}/analyze` |
| Patch proposal | Minimal unified diff, syntax-validated before storage | `POST /api/v1/runs/{run_id}/propose-patch` |
| Test generation | Regression tests validated for syntax and `test_*` functions | `POST /api/v1/runs/{run_id}/generate-tests` |
| Review | Risk rating, concerns, and summary for a proposed patch | `POST /api/v1/runs/{run_id}/review` |
| Verification | Evidence-based verdict across L0–L4 checks | `POST /api/v1/runs/{run_id}/verify` |
| Bounded auto-repair | Propose → verify → feed failures back → retry | `POST /api/v1/runs/{run_id}/solve` |
| Security scan | Normalised Ruff + Bandit findings and high-severity count | `POST /api/v1/runs/{run_id}/security-scan` |
| Audit trail | Append-only artifacts, run events, and model-call telemetry | `GET /api/v1/runs/{run_id}/artifacts`, `/events`, `/api/v1/models/calls` |

The `solve` endpoint accepts `max_attempts` from 1 to 3 (default `2`); the
dashboard's **Auto-fix & verify** action requests 2 attempts.

### Verification levels (ADR-005)

| Level | Check | Rule |
| --- | --- | --- |
| L0 | Syntax / compile | Patched code must parse as valid Python |
| L1 | Provided tests on patched code | All provided tests must pass |
| L2 | Regression vs original | Failures must not increase compared with the baseline run |
| L3 | Generated edge-case tests | Generated tests must pass when supplied |
| L4 | Security re-scan | No new high-severity Ruff/Bandit findings vs original |

`verified` requires L0 + L1 + L2 passing and L3/L4 not failing. If tests fail the
verdict is `failed`; if only some executed checks pass it is `partial`; with no
executed test evidence or an unavailable sandbox it is `unverified`.

### Model Gateway (ADR-004)

- Single `ModelGateway` port with task profiles (`rca`, `repair`, `test_gen`,
  `review`), Pydantic structured outputs, bounded validation-repair retries,
  provider fallback, per-provider circuit breaker, token/call/wall-time budgets,
  tenant-scoped response cache, secret redaction, and `model_calls` telemetry.
- **Tenant AI policy:** `local_only` (default) blocks external providers;
  `external_allowed` requires an explicit provider allowlist.
- **Default provider:** Ollama `llama3.2:latest` (local, free). Optional Gemini
  (`gemini-3.5-flash-lite`, OpenAI-compatible endpoint) and Groq
  (`llama-3.3-70b-versatile`).
- Secrets and credentials are redacted from prompts before providers see them.

### Sandbox execution

- **Tier 0 (default local):** hardened Docker container with `--read-only`,
  `--network=none`, `--cap-drop ALL`, `no-new-privileges`, non-root user, PID,
  memory, CPU, and output limits.
- **Tier 1:** the same container with `--runtime runsc` when
  `CODEPILOT_SANDBOX_RUNTIME=runsc`. Fails closed with `sandbox_unavailable` if
  the runtime is missing.
- **Remote backends:** PaizaIO and Wandbox for public deployments without a
  Docker daemon; every result reports the backend that actually ran.
- The runner also statically blocks imports such as `os`, `subprocess`, and
  `socket` as defense in depth; isolation is enforced by the container.

### Dashboard

- React 19 + Vite single-page dashboard with a dark developer-tool theme.
- Project selector, run list, goal/source/test editors prefilled with a demo
  `gcd` bug, and a run workspace with editable source and tests.
- **Auto-fix & verify** primary action calls `/solve` and displays the latest
  patch and L0–L4 verification result.
- Individual actions for Run code, Analyze with AI, Propose patch, Generate
  tests, Review patch, Verify patch, and Security scan.
- Result panels for execution, root cause, patch diff, generated tests, review,
  verification, security findings, activity timeline, and model telemetry.
- Settings drawer for API key, tenant AI policy (`local_only` /
  `external_allowed`), allowed providers, and live model/sandbox status.
- Mobile off-canvas sidebar and responsive layout.

### Operations and observability

- JSON request logs with `X-Request-Id` correlation.
- Prometheus text metrics at `/metrics`.
- `/healthz` liveness and `/readyz` readiness (database required; Valkey
  reported as optional and not required for API reads/writes/AI workflows).
- Append-only run artifacts and run events; transactional outbox and optional
  Valkey-backed worker for background delivery.
- Multi-stage Docker image (Node 22 frontend build → Python 3.12 runtime).
- GitHub Actions CI with backend lint/tests against PostgreSQL + Valkey and
  frontend lint/build.

## Screenshots and live demo

No screenshots are committed to the repository. Use the live demo to inspect
the dashboard:

**Live demo:** <https://codepilot-ai-y0ts.onrender.com>  
**Demo API key:** `dev-api-key`

The free Render web instance sleeps after inactivity, so the first load may take
~30–60 seconds. The public demo is configured in `render.yaml` with the remote
PaizaIO sandbox and Gemini as the external provider. Do not run private or
sensitive code on the public demo.

## System architecture

```mermaid
flowchart LR
    UI["React 19 dashboard"] -->|"REST /api/v1 + Bearer key"| API["FastAPI control plane"]
    API --> DB[("PostgreSQL / SQLite")]
    API --> GW["Model Gateway"]
    GW --> OLLAMA["Ollama (default, local)"]
    GW -.->|"policy-gated"| EXT["Gemini / Groq"]
    API --> SBX["Sandbox runner"]
    SBX --> DOCKER["Hardened Docker (Tier 0)"]
    SBX -.->|"public demo"| REMOTE["PaizaIO / Wandbox (remote)"]
    API --> SA["Ruff + Bandit static analysis"]
    DB --> OUTBOX["Outbox worker"]
    OUTBOX --> VALKEY["Valkey (optional queue/cache)"]
```

**Run flow:**

1. A run is created under a tenant/project with a goal, optional source code,
   and optional test code. `POST /api/v1/runs` requires an `Idempotency-Key`.
2. `sandbox-execute` runs the code and tests in the selected sandbox backend and
   persists execution evidence, events, and a run verdict.
3. AI actions (`analyze`, `propose-patch`, `generate-tests`, `review`, `verify`,
   `solve`, `security-scan`) run through the Model Gateway or deterministic
   tools and append artifacts to the run.
4. Verification executes L0–L4 checks and updates the run status only from
   executed evidence.
5. The dashboard reloads the run, artifacts, events, and model telemetry after
   each action.

Key modules:

```text
codepilot_ai/
  api/                 FastAPI app, auth/tenant dependency, routes (runs, workspace, ai, admin, health)
  application/         model_gateway, ai_workflows, verification, runs, static_analysis, ingest, tenancy, idempotency
  domain/              state machine, symptom extraction, verdicts, patch execution, symbols, repo map, snapshot
  infrastructure/      SQLAlchemy models, database, queue, provider adapters (Ollama, Gemini/OpenAI-compatible, Groq)
  integrations/        Ruff and Bandit adapters -> SARIF 2.1.0 normalisation
  sandbox_runner/      hardened Docker runner, test harness, PaizaIO and Wandbox clients
  evaluation/          QuixBugs benchmark harness
  workers/             outbox worker and worker entry point
  config.py            Pydantic settings (CODEPILOT_ prefix)
  observability.py     JSON logs and Prometheus text metrics
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and the
[ADRs](docs/adr/README.md) for design decisions and trust boundaries.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic Settings, SQLAlchemy 2 (async), Alembic |
| Storage | PostgreSQL 17 (default; `asyncpg` + `psycopg` for migrations), SQLite via `aiosqlite` for local/dev and tests |
| Queue/cache | Valkey 7.2 (Redis-compatible), optional for API serving; used by the outbox worker |
| AI | Ollama `llama3.2:latest` (default, local), Gemini and Groq via OpenAI-compatible endpoints (policy-gated) |
| Static analysis | Ruff, Bandit, SARIF 2.1.0 normalisation |
| Sandbox | Hardened Docker (Tier 0), gVisor `runsc` configuration (Tier 1), PaizaIO / Wandbox remote backends |
| Frontend | React 19.2, Vite 8, JavaScript, CSS, ESLint 10 |
| Testing and tooling | pytest, pytest-timeout, Ruff, pre-commit, httpx, tree-sitter |
| Deployment and CI | Docker multi-stage build, Docker Compose, Render blueprint, GitHub Actions |

## Repository structure

```text
codepilot-ai/
├── codepilot_ai/
│   ├── api/
│   │   ├── main.py            FastAPI app, middleware, metrics, SPA serving
│   │   ├── deps.py            Bearer API-key auth and tenant resolution
│   │   └── routes/            admin, ai, health, runs, workspace
│   ├── application/           model gateway, AI workflows, verification, runs, static analysis, ingest, tenancy, idempotency
│   ├── domain/                state machine, verdicts, symptom extraction, patch execution, symbols, repo map, snapshot
│   ├── infrastructure/        SQLAlchemy models, database, queue, provider adapters
│   ├── integrations/          Ruff and Bandit adapters + SARIF normalisation
│   ├── sandbox_runner/        Docker runner, PaizaIO client, Wandbox client
│   ├── evaluation/            QuixBugs benchmark harness
│   ├── workers/               outbox worker
│   ├── config.py              Environment settings
│   └── observability.py       JSON logging and Prometheus metrics
├── frontend/
│   ├── src/
│   │   ├── App.jsx            Dashboard state, data loading, action handlers
│   │   ├── api.js             API client, API-key storage, error handling
│   │   ├── utils.js           Formatters, demo code, payload builders
│   │   ├── styles.css         Dark theme and responsive rules
│   │   └── components/        Sidebar, NewRunView, RunWorkspace, SettingsDrawer, panels, CodeEditor
│   ├── package.json
│   ├── vite.config.js         React plugin + /api dev proxy
│   └── README.md              Frontend notes
├── alembic/
│   ├── env.py
│   └── versions/              Five migration revisions
├── benchmark/v0/quixbugs/     QuixBugs benchmark data (Python subset)
├── results/                   Saved benchmark JSON runs
├── scripts/
│   ├── run_benchmark.py       Benchmark CLI
│   └── load_test.py           Light read/health load smoke test
├── docs/
│   ├── ARCHITECTURE.md        System context, components, principles, phases
│   ├── API_DOCUMENTATION.md   API contract + implemented v0.2.0 endpoints
│   ├── BENCHMARK_RESULTS.md   Measured QuixBugs repair results
│   ├── DATABASE_DESIGN.md     Entity model and migration policy
│   ├── DEPLOYMENT.md          Local, Docker, and Render deployment
│   ├── IMPLEMENTATION_STATUS.md Per-phase status and honest limitations
│   ├── LOAD_TEST_RESULTS.md   Load smoke-test results
│   ├── PRD.md                 Product requirements
│   ├── COMPETITIVE_ANALYSIS.md Competitive research
│   ├── THREAT_MODEL.md        Threat model and trust boundaries
│   ├── SPIKES.md              Validation spikes
│   ├── DEVELOPMENT_LOG.md     Chronological development log
│   ├── adr/                   ADR-001 to ADR-005
│   └── README.md              Documentation map
├── .github/workflows/ci.yml   CI: migrations, Ruff, pytest, frontend lint/build
├── Dockerfile                 Multi-stage frontend + backend image
├── docker-compose.yml         PostgreSQL + Valkey + app
├── render.yaml                Render web service + PostgreSQL blueprint
├── pyproject.toml             Dependencies, Ruff, pytest configuration
├── .env.example               Environment variable template
├── CONTRIBUTING.md
└── README.md
```

Runtime/generated paths such as `.venv/`, `tmp/`, `.env`, `frontend/node_modules/`,
`frontend/dist/`, `artifacts/`, and `*.log` are ignored by Git.

## Prerequisites

- **Python 3.12** and **uv** (CI and Docker use Python 3.12).
- **Node.js 22 and npm** (CI and Docker use Node 22).
- **Docker Engine** for local sandbox execution (Tier 0) and the full local
  infrastructure stack. On Windows, Docker inside WSL2 is supported; the sandbox
  runner automatically uses `wsl -d Ubuntu -- docker` when `docker` is not on
  the Windows PATH.
- **Ollama** with `llama3.2:latest` for the default local AI provider. External
  providers are optional and blocked by default by tenant policy.
- **PostgreSQL 17 and Valkey 7.2** via Docker Compose for the default local
  stack, or SQLite for a lightweight local/demo run (requires the dev extra,
  which includes `aiosqlite`).
- No `GEMINI_API_KEY` or `GROQ_API_KEY` is required for local use.

## Installation

```bash
git clone https://github.com/ramrock08-prog/codepilot-ai.git
cd codepilot-ai

uv venv --python 3.12
```

Activate the virtual environment:

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Linux/macOS:**

```bash
source .venv/bin/activate
```

Install the backend with development dependencies:

```bash
uv pip install -e ".[dev]"
```

Install the frontend:

```bash
cd frontend
npm ci
cd ..
```

`npm ci` uses the committed `package-lock.json` (as CI does); `npm install` also
works for local development.

## Environment configuration

Copy `.env.example` to `.env` and adjust values for your environment. Never
commit `.env` or real credentials.

All backend settings use the `CODEPILOT_` prefix; see
[`.env.example`](.env.example) for the complete list. Important settings:

| Variable | Default | Purpose |
|---|---|---|
| `CODEPILOT_DATABASE_URL` / `CODEPILOT_DATABASE_URL_SYNC` | local PostgreSQL `codepilot:changeme@localhost:5432/codepilot` | Async runtime URL and sync migration URL |
| `DATABASE_URL` | empty | Standard `postgres://` URL; converted automatically to asyncpg/psycopg URLs when the `CODEPILOT_*` URLs are not set |
| `CODEPILOT_VALKEY_URL` | `redis://localhost:6379/0` | Optional queue/cache URL; `/readyz` reports `optional_unavailable` when unreachable |
| `CODEPILOT_API_KEY` | `dev-api-key` | Static bearer key for `/api/v1`; change for any real deployment |
| `CODEPILOT_DEFAULT_TENANT_SLUG` | `local` | Default tenant when `X-Tenant-Slug` / `X-Tenant-Id` are not sent |
| `CODEPILOT_AI_PROVIDER` | `ollama` | `ollama`, `groq`, or `gemini` |
| `CODEPILOT_AI_FALLBACK_PROVIDER` | empty | Optional fallback provider |
| `CODEPILOT_OLLAMA_URL` / `CODEPILOT_OLLAMA_MODEL` | `http://127.0.0.1:11434` / `llama3.2:latest` | Local model configuration |
| `CODEPILOT_GEMINI_API_KEY` / `CODEPILOT_GEMINI_MODEL` | empty / `gemini-3.5-flash-lite` | Optional external provider |
| `CODEPILOT_GROQ_API_KEY` / `CODEPILOT_GROQ_MODEL` | empty / `llama-3.3-70b-versatile` | Optional external provider |
| `CODEPILOT_DEFAULT_AI_POLICY` | `local_only` | Initial policy for new tenants |
| `CODEPILOT_DEFAULT_ALLOWED_PROVIDERS` | empty | Initial external allowlist (comma-separated) |
| `CODEPILOT_AI_TIMEOUT_SECONDS` | `120` | Per-call timeout |
| `CODEPILOT_AI_MAX_REPAIR_ATTEMPTS` | `2` | Bounded validation-repair retries |
| `CODEPILOT_AI_MAX_CALLS_PER_REQUEST` | `8` | Per-request model call budget |
| `CODEPILOT_AI_MAX_TOKENS_PER_REQUEST` | `60000` | Per-request token budget |
| `CODEPILOT_SANDBOX_BACKEND` | `docker` | `docker`, `paizaio`, or `wandbox` |
| `CODEPILOT_SANDBOX_RUNTIME` | empty | Set `runsc` for Tier 1 gVisor; fails closed if unavailable |
| `CODEPILOT_SANDBOX_IMAGE` | `python:3.12-slim` | Sandbox container image |
| `CODEPILOT_SANDBOX_MEMORY` / `CODEPILOT_SANDBOX_CPUS` / `CODEPILOT_SANDBOX_PIDS_LIMIT` | `256m` / `0.5` / `64` | Sandbox resource limits |
| `CODEPILOT_PAIZA_URL` / `CODEPILOT_PAIZA_LANGUAGE` | `https://api.paiza.io` / `python3` | Remote demo sandbox |
| `CODEPILOT_WANDBOX_URL` / `CODEPILOT_WANDBOX_COMPILER` | `https://wandbox.org` / `cpython-3.12.16` | Alternative remote sandbox |
| `CODEPILOT_LOG_LEVEL` | `INFO` | Structured log level |

External providers are blocked unless the tenant policy is switched to
`external_allowed` with an allowlist (for example via the dashboard Settings
drawer or `PATCH /api/v1/orgs/me/ai-policy`).

## Running locally

### Option A: SQLite quick start (lightweight, verified)

From the repository root, with the virtual environment active:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
New-Item -ItemType Directory -Force tmp | Out-Null
$env:CODEPILOT_DATABASE_URL = "sqlite+aiosqlite:///./tmp/dev.db"
$env:CODEPILOT_DATABASE_URL_SYNC = "sqlite:///./tmp/dev.db"
python -m alembic upgrade head
python -m uvicorn codepilot_ai.api.main:app --port 8000
```

**Linux/macOS:**

```bash
cp .env.example .env
mkdir -p tmp
export CODEPILOT_DATABASE_URL="sqlite+aiosqlite:///./tmp/dev.db"
export CODEPILOT_DATABASE_URL_SYNC="sqlite:///./tmp/dev.db"
python -m alembic upgrade head
python -m uvicorn codepilot_ai.api.main:app --port 8000
```

Then open:

- Dashboard: <http://127.0.0.1:8000> (build the frontend first with
  `cd frontend && npm run build`; FastAPI serves `frontend/dist` automatically
  when it exists)
- Interactive Swagger docs: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/healthz> and
  <http://127.0.0.1:8000/readyz>
- Default API key: `dev-api-key`

For live AI actions, start Ollama and pull the default model:

```bash
ollama pull llama3.2:latest
ollama serve
```

With the default `CODEPILOT_AI_PROVIDER=ollama` and `local_only` tenant policy,
AI requests stay on the local machine. Sandbox execution still needs Docker
(or set `CODEPILOT_SANDBOX_BACKEND=paizaio` to use the remote demo backend).

### Option B: Frontend dev server

Start the backend first, then:

```bash
cd frontend
npm run dev
```

Open <http://localhost:5173>. Vite proxies `/api` to `http://127.0.0.1:8000`.
The production build is written to `frontend/dist/`.

### Option C: Docker Compose stack

`docker-compose.yml` defines PostgreSQL 17, Valkey 7.2, and the app container.
The app container uses the PaizaIO sandbox because containers have no Docker
daemon, and points Ollama at `host.docker.internal:11434`.

```bash
# Start infrastructure only, then run the API on the host
docker compose up -d postgres valkey

# Or build and run the full stack
docker compose up --build
```

Default compose credentials (`codepilot` / `changeme`) and the default
`dev-api-key` are for local development only; change them before exposing the
service.

> **Verification note:** the Docker image build was verified locally with WSL2
> Docker. The runtime image installs runtime dependencies only (`aiosqlite` is a
> dev dependency), so the container is intended for PostgreSQL, not SQLite. The
> full Compose stack was not started end-to-end during the documentation
> revision.

## Usage examples

Health and workspace checks:

```bash
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/readyz
curl -H "Authorization: Bearer dev-api-key" \
  http://127.0.0.1:8000/api/v1/projects
```

Create a run (requires an `Idempotency-Key` of 8–128 visible ASCII characters
and a real project id from `GET /api/v1/projects`):

```bash
curl -X POST http://127.0.0.1:8000/api/v1/runs \
  -H "Authorization: Bearer dev-api-key" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-run-0001" \
  -d '{
    "project_id": "<project-id>",
    "goal": "Fix add() so it returns the sum",
    "source_code": "def add(a, b):\n    return a - b\n",
    "test_code": "from solution import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
  }'
```

Execute and verify in the dashboard (recommended):

1. Create a run from **New run** (the editors are prefilled with the demo `gcd`
   bug) and click **Create run & execute**.
2. Click **Auto-fix & verify** to call `/solve` with up to 2 attempts.
3. Inspect the patch diff, L0–L4 verification checks, run events, and model
   telemetry panels.

Or call the API directly:

```bash
# Execute stored source and tests in the sandbox
curl -X POST http://127.0.0.1:8000/api/v1/runs/<run-id>/sandbox-execute \
  -H "Authorization: Bearer dev-api-key" \
  -H "Content-Type: application/json" -d '{}'

# Run bounded propose -> verify -> retry
curl -X POST http://127.0.0.1:8000/api/v1/runs/<run-id>/solve \
  -H "Authorization: Bearer dev-api-key" \
  -H "Content-Type: application/json" -d '{"max_attempts": 2}'
```

Run the benchmark harness (spends model calls; Ollama example):

```bash
python scripts/run_benchmark.py --provider ollama --model llama3.2:latest --limit 10
```

## API overview

Base path for application endpoints: `/api/v1`. Interactive Swagger docs are at
`/docs` (and `/redoc`); the OpenAPI schema is at `/openapi.json`.

**Authentication:** every `/api/v1` endpoint requires
`Authorization: Bearer <CODEPILOT_API_KEY>` (default `dev-api-key`). Tenant
context comes from `X-Tenant-Slug` (default `local`) or `X-Tenant-Id` (UUID).
`/healthz`, `/readyz`, `/metrics`, and the docs endpoints are public.

| Area | Endpoints | Purpose |
|---|---|---|
| Health and metrics | `GET /healthz`, `GET /readyz`, `GET /metrics` | Liveness, readiness (database required; Valkey optional), Prometheus text metrics |
| Workspace | `GET /api/v1/projects`, `POST /api/v1/projects`, `GET /api/v1/runs`, `GET /api/v1/runs/{run_id}/events`, `GET /api/v1/runs/{run_id}/artifacts` | Projects, recent runs, append-only events and artifacts |
| Runs | `POST /api/v1/runs`, `POST /api/v1/orgs/{org_id}/runs`, `GET /api/v1/runs/{run_id}`, `PATCH /api/v1/runs/{run_id}`, `POST /api/v1/runs/{run_id}/transition`, `POST /api/v1/runs/{run_id}/sandbox-execute`, `POST /api/v1/runs/{run_id}/patch-execute` | Create/update runs, state transitions, sandbox execution, patch execution |
| AI workflows | `POST /api/v1/runs/{run_id}/analyze`, `/propose-patch`, `/generate-tests`, `/review`, `/verify`, `/solve`, `/security-scan` | Root cause, patch proposal, test generation, review, verification, bounded auto-repair, security scan |
| AI policy and telemetry | `GET /api/v1/models/status`, `GET /api/v1/orgs/me/ai-policy`, `PATCH /api/v1/orgs/me/ai-policy`, `GET /api/v1/models/calls` | Provider status, tenant policy/allowlist, model-call telemetry |
| Tenancy | `GET /api/v1/orgs/me`, `POST /api/v1/orgs/{org_id}/projects` | Current organisation and project creation |

See [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md) for the API
contract, errors, idempotency rules, and the implemented v0.2.0 endpoint list.
The full target contract in that document includes planned authentication,
approval, snapshot, and SSE features that are not all implemented yet; the
endpoint table above reflects the routes currently exposed by `codepilot_ai/api`.

## Database and data model

PostgreSQL is the default durable store. The async runtime uses `asyncpg`; the
sync Alembic migration path uses `psycopg`. SQLite (`aiosqlite`) is supported
for local demos and tests when both database URLs point at a SQLite file.

Schema management uses Alembic (`alembic upgrade head`); the repository contains
five migration revisions. Core tables in `codepilot_ai/infrastructure/models.py`:

| Table | Purpose |
|---|---|
| `organizations` | Tenant records and AI policy/allowlist |
| `projects` | Tenant-scoped projects |
| `repositories`, `snapshots`, `files` | Repository snapshots and indexed file content |
| `runs` | Goal, source/test code, status, version, stage |
| `run_events` | Ordered append-only event log |
| `run_artifacts` | Execution, RCA, patch, tests, review, verification, and security artifacts |
| `outbox_messages` | Transactional outbox for background delivery |
| `idempotency_keys` | Request replay protection for run creation |
| `symbols`, `findings` | Extracted Python symbols and normalised static-analysis findings |
| `model_calls`, `model_cache` | Model telemetry and tenant-scoped response cache |

Run lifecycle statuses: `queued`, `running`, `awaiting_approval`, `succeeded`,
`failed`, `cancelled`. Only the domain state machine decides valid transitions.

See [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) for the full entity
model and invariants.

## Security

Implemented controls:

- **Tenant AI policy:** `local_only` is the default and blocks external
  providers; `external_allowed` requires an explicit provider allowlist.
- **Secret redaction:** credentials are redacted from prompts before providers
  see them.
- **Structured model output:** Pydantic schemas, bounded validation-repair
  retries, call/token/wall-time budgets, provider fallback, and per-provider
  circuit breakers.
- **Evidence validation:** root-cause claims are checked against real source and
  error context; verification verdicts come from executed checks.
- **Sandbox isolation:** read-only container filesystem, no network, all
  capabilities dropped, `no-new-privileges`, non-root user, PID/memory/CPU/output
  limits, and static import blocking as defense in depth.
- **gVisor fail-closed:** `CODEPILOT_SANDBOX_RUNTIME=runsc` requests Tier 1 and
  returns `sandbox_unavailable` if the runtime is missing rather than silently
  downgrading.
- **Auditability:** append-only artifacts and events, tenant-scoped queries, and
  model-call telemetry.
- **Idempotency:** run creation requires an `Idempotency-Key`; replays with the
  same body return the original response.

Current security limitations:

- Authentication is a **static dev bearer key** (`CODEPILOT_API_KEY`, default
  `dev-api-key`) plus a tenant header; full user/session auth, OIDC, RBAC, and
  scoped API tokens are not implemented yet.
- CORS currently allows all origins (`allow_origins=["*"]`).
- The public Render demo sends code snippets and prompts to Gemini and PaizaIO;
  do not use it for private code.
- Tier 1 gVisor is configuration-only and has not been validated on WSL2; Tier 2
  microVM isolation is not implemented.
- There is no HTTP rate limiting or quota layer beyond model-gateway budgets.
- No Git PR export or approval workflow is wired to a Git provider yet.

See [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) for the threat model.

## Testing

Run the default backend suite:

```bash
python -m pytest -q
```

Verified in the current repository state (Python 3.12.13):

| Check | Result |
| --- | --- |
| `python -m pytest -q` | **68 passed, 2 skipped** |
| `CODEPILOT_RUN_SANDBOX_TESTS=1 python -m pytest codepilot_ai/tests/test_sandbox.py -q` | **5 passed** (real Docker sandbox via WSL2 Docker) |
| `python -m ruff check .` | All checks passed |
| Frontend `npm run lint` | Passed |
| Frontend `npm run build` | Passed |
| SQLite quick start (`alembic upgrade head` + Uvicorn) | Passed; `/healthz`, `/readyz`, dashboard HTML, projects, and model status verified |
| Docker image build (WSL2 Docker) | Passed |

The two default skips are:

- `codepilot_ai/tests/test_outbox.py` — PostgreSQL outbox integration test,
  skipped unless `CODEPILOT_RUN_DB_TESTS=1`.
- `codepilot_ai/tests/test_sandbox.py::test_docker_sandbox_executes_code_and_tests`
  — Docker sandbox integration test, skipped unless
  `CODEPILOT_RUN_SANDBOX_TESTS=1`.

CI (`.github/workflows/ci.yml`) runs two jobs:

1. **lint-test:** installs with `uv`, runs `alembic upgrade head`, Ruff, and
   pytest with `CODEPILOT_RUN_DB_TESTS=1` against PostgreSQL 17 and Valkey 7.2
   services.
2. **frontend:** `npm ci`, `npm run lint`, and `npm run build` on Node 22.

The PostgreSQL outbox integration test is enabled in CI; it was not run
independently in the local verification above. The Docker image build was
verified, but the full Compose stack was not started end-to-end.

### Benchmark

The QuixBugs repair benchmark is documented in
[`docs/BENCHMARK_RESULTS.md`](docs/BENCHMARK_RESULTS.md). Recorded results for
10 of the 40 QuixBugs Python tasks:

| Provider / model | Schema valid | Solved | Avg latency |
| --- | --- | --- | --- |
| Gemini `gemini-3.5-flash-lite` (external) | 10/10 | 7/10 | 3,428.5 ms |
| Ollama `llama3.2:latest` (local default) | 9/10 | 3/10 | 45,253.4 ms |
| Groq `llama-3.3-70b-versatile` | not measured | — | API key expired during implementation |

These are recorded benchmark results from the repository, not a fresh benchmark
run during the documentation revision. The benchmark executes generated
programs in an isolated Python subprocess rather than the hardened Docker
sandbox; see the benchmark document for methodology and limitations.

## Deployment

### Render (live demo)

`render.yaml` defines a free Docker web service plus a free PostgreSQL database:

- health check `/healthz`;
- `CODEPILOT_SANDBOX_BACKEND=paizaio` (Render containers have no Docker daemon);
- `CODEPILOT_AI_PROVIDER=gemini` with
  `CODEPILOT_DEFAULT_AI_POLICY=external_allowed` and allowlist `gemini`;
- `CODEPILOT_GEMINI_API_KEY` supplied as a Render secret (`sync: false`);
- `CODEPILOT_API_KEY=dev-api-key` for the demo (rotate before a real deployment).

Full deployment steps and trade-offs are in
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

### Docker

The multi-stage `Dockerfile` builds the React frontend with Node 22 and runs the
API on Python 3.12. The runtime stage runs `alembic upgrade head` before
starting Uvicorn and serves the app on `${PORT:-8000}`.

```bash
docker build -t codepilot-ai .
```

The image build was verified locally via WSL2 Docker. The runtime image installs
runtime dependencies only; `aiosqlite` is a development dependency, so use
PostgreSQL for Docker/Compose deployments. See
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for Compose and Render details.

### Observability

- JSON request logs include `request_id`, `method`, `path`, `status_code`, and
  `duration_ms`; clients may supply `X-Request-Id`.
- Prometheus text metrics: `GET /metrics`.
- Liveness: `GET /healthz`; readiness: `GET /readyz` (returns `503` only when
  the database check fails; Valkey is reported as `optional_unavailable` when
  absent).

## Known limitations

- **Tier 1 gVisor** is configuration-only and was not validated on the WSL2
  development host; **Tier 2** (Firecracker microVM) is not implemented.
- **Public Render demo** uses the remote PaizaIO sandbox and Gemini; do not run
  private code there.
- **Local model quality is modest.** In the recorded QuixBugs run,
  `llama3.2:latest` solved 3/10 tasks with 9/10 schema validity and ~45 s average
  latency. `qwen2.5-coder:3b` was smoke-tested but not promoted after returning
  prose instead of schema-valid JSON and running slower on the benchmark laptop.
- **Groq was not measured** because the available key was expired; its adapter
  and policy gate are tested, not live quality.
- **Authentication is dev-only:** static bearer key + tenant header; no full
  user/session auth, RBAC, OIDC, or scoped API tokens yet.
- **No autonomous PR creation or merge.** Approval/export is not wired to a Git
  provider.
- **Generated tests are stdlib `test_*` functions**; pytest fixtures and classes
  are not supported by the sandbox test runner.
- **Benchmark scope is narrow:** 10 of 40 QuixBugs tasks were measured in the
  recorded run; QuixBugs contains single-line defects and does not measure
  multi-file repository repairs.
- **Repository ingestion/snapshot modules exist with tests, but no public
  snapshot/repository API routes are exposed yet.** Current routes cover
  projects, runs, artifacts, events, AI workflows, and tenancy.
- **Docker Compose full stack** was not started end-to-end during verification;
  only the image build and SQLite quick start were verified.
- **No screenshots** are committed to the repository.
- **Licensing is TBD**; no `LICENSE` file is currently included.

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System context, components, data flow, principles, implementation phases |
| [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md) | API contract, errors, idempotency, and implemented v0.2.0 endpoints |
| [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) | Phase-by-phase status and honest limitations |
| [`docs/BENCHMARK_RESULTS.md`](docs/BENCHMARK_RESULTS.md) | QuixBugs benchmark methodology and measured results |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Local, Docker Compose, and Render deployment |
| [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) | Entity model, relationships, indexes, migration policy |
| [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) | Assets, actors, trust boundaries, threat register |
| [`docs/adr/README.md`](docs/adr/README.md) | Architecture Decision Records ADR-001 to ADR-005 |
| [`docs/PRD.md`](docs/PRD.md) | Product requirements |
| [`docs/COMPETITIVE_ANALYSIS.md`](docs/COMPETITIVE_ANALYSIS.md) | Competitive research |
| [`docs/SPIKES.md`](docs/SPIKES.md) | Validation spikes and measurements |
| [`docs/LOAD_TEST_RESULTS.md`](docs/LOAD_TEST_RESULTS.md) | Light read/health load smoke-test results |
| [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md) | Chronological development log |
| [`docs/README.md`](docs/README.md) | Documentation map and rules |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Development workflow, testing, and contribution rules |

## Contributing

Contributions are welcome. Before opening a pull request:

1. Read [`CONTRIBUTING.md`](CONTRIBUTING.md).
2. Run backend tests (`python -m pytest -q`), Ruff, and frontend lint/build.
3. Add tests for new behavior and update the relevant docs.
4. Never commit `.env`, API keys, tokens, private repository content, or
   generated artifacts.

## License

Licensing is currently **TBD**; no `LICENSE` file is included in this repository.
Do not redistribute without permission until a license is added.
