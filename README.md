# CodePilot AI

**Verification-first AI debugging, repair and optimisation for Python code.**

CodePilot AI investigates a Python defect, explains the root cause with
evidence, proposes a minimal patch, generates regression tests, and proves the
fix by executing code in an isolated sandbox. A patch is only labelled
**Verified** when executed checks say so — never because a model is confident.

- **Live demo:** <https://codepilot-ai-y0ts.onrender.com> (demo API key `dev-api-key`;
  free instance sleeps when idle, first load may take ~30–60 s; uses Gemini + PaizaIO
  for the public demo, so only run demo/non-private code there).
- **Status:** v0.2.0 — Phases 0–14 implemented at MVP / demo level, with
  limitations stated openly in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).
- **Frontend:** React 19 + Vite dashboard (`frontend/`), served by FastAPI.
- **Backend:** FastAPI + SQLAlchemy (async) + PostgreSQL/SQLite.
- **AI:** Model Gateway with local Ollama (default) and policy-gated external
  providers (Gemini / Groq).
- **Sandbox:** hardened Docker (Tier 0) locally; remote PaizaIO for public demo
  deployments without a Docker daemon; gVisor Tier 1 configuration supported.

## What it does

| Step | What happens | Where |
| --- | --- | --- |
| Run code | Executes Python + stdlib tests in an isolated sandbox and stores stdout/stderr, test counts and a verdict | `POST /api/v1/runs/{id}/sandbox-execute` |
| Root-cause analysis | Structured RCA with evidence IDs validated against real source/error context | `POST /api/v1/runs/{id}/analyze` |
| Patch proposal | Minimal unified diff, syntax-validated before it is stored | `POST /api/v1/runs/{id}/propose-patch` |
| Test generation | Regression tests validated for syntax and `test_*` functions | `POST /api/v1/runs/{id}/generate-tests` |
| Review | Risk rating, concerns and summary for a proposed patch | `POST /api/v1/runs/{id}/review` |
| Verification | Evidence-based verdict (`verified` / `partial` / `unverified` / `failed`) across L0–L4 checks | `POST /api/v1/runs/{id}/verify` |
| Bounded auto-repair | Propose → verify → feed failures back → retry (max 3 attempts) | `POST /api/v1/runs/{id}/solve` |
| Security scan | Normalised Ruff + Bandit findings and high-severity count | `POST /api/v1/runs/{id}/security-scan` |
| Audit trail | Append-only artifacts, run events, model-call telemetry | `GET /runs/{id}/artifacts`, `/events`, `/models/calls` |

### Verification levels (ADR-005)

| Level | Check | Rule |
| --- | --- | --- |
| L0 | Syntax / compile | Patched code must parse as valid Python |
| L1 | Provided tests on patched code | All provided tests must pass |
| L2 | Regression vs original | Failures must not increase compared with the baseline run |
| L3 | Generated edge-case tests | Generated tests must pass when supplied |
| L4 | Security re-scan | No new high-severity Ruff/Bandit findings vs original |

`verified` requires L0 + L1 + L2 passing and L3/L4 not failing. If tests fail it
is `failed`; if only some executed checks pass it is `partial`; with no executed
test evidence or an unavailable sandbox it is `unverified`.

### Model Gateway (ADR-004)

- Single `ModelGateway` port: task profiles (`rca`, `repair`, `test_gen`,
  `review`), Pydantic structured outputs, bounded validation-repair retries,
  provider fallback, per-provider circuit breaker, token/call/wall-time budgets,
  tenant-scoped response cache, secret redaction, and `model_calls` telemetry.
- **Tenant AI policy:** `local_only` (default) blocks external providers;
  `external_allowed` requires an explicit provider allowlist.
- **Default provider:** Ollama `llama3.2:latest` (local, free). Optional:
  Gemini (`gemini-3.5-flash-lite`, OpenAI-compatible endpoint) and Groq
  (`llama-3.3-70b-versatile`).
- Secrets and credentials are redacted from prompts before providers see them.

See [docs/BENCHMARK_RESULTS.md](docs/BENCHMARK_RESULTS.md) for measured
QuixBugs repair results (schema validity, task success, latency).

## Architecture

```text
React dashboard (frontend/)
        |  REST /api/v1 (Bearer dev key)
        v
FastAPI control plane (codepilot_ai/api)
        |
        +--> PostgreSQL / SQLite (source of truth, artifacts, events, telemetry)
        +--> Model Gateway --> Ollama (local) | Gemini / Groq (policy-gated)
        +--> Sandbox runner --> hardened Docker container (Tier 0) or PaizaIO (public demo)
        +--> Static analysis --> Ruff + Bandit (SARIF 2.1.0 normalisation)
```

Key modules:

```text
codepilot_ai/
  api/                 FastAPI routes (runs, workspace, ai, admin, health)
  application/         model_gateway, ai_workflows, verification, runs, static_analysis, ingest...
  domain/              state machine, symptom extraction, verdicts, patch execution, symbols, repo map
  infrastructure/      ORM models, database, queue, provider adapters
  integrations/        Ruff and Bandit adapters -> SARIF
  sandbox_runner/      hardened Docker runner, test harness script, PaizaIO / Wandbox clients
  evaluation/          QuixBugs benchmark harness
frontend/              React 19 + Vite dashboard
benchmark/v0/quixbugs/ QuixBugs benchmark data (Python)
results/               Saved benchmark JSON runs
scripts/               run_benchmark.py, load_test.py
```

## Quick start (local, Windows + WSL2 Docker)

Prerequisites: Python 3.12 (`uv`), Node 22, Ollama with `llama3.2:latest`,
Docker Engine inside WSL2 Ubuntu.

```powershell
cd F:\codepilot-ai
# 1. Backend deps (the existing .venv is uv-managed; recreate if needed)
#    uv venv .venv; uv pip install -e ".[dev]"

# 2. Infrastructure
wsl -d Ubuntu -- docker compose -f /mnt/f/codepilot-ai/docker-compose.yml up -d postgres valkey

# 3. Build dashboard (optional for dev; FastAPI serves frontend/dist when present)
cd frontend; & F:\Tools\nodejs\npm.cmd install; & F:\Tools\nodejs\npm.cmd run build; cd ..

# 4. Run API (serves http://127.0.0.1:8000 and the dashboard)
.\.venv\Scripts\python.exe -m uvicorn codepilot_ai.api.main:app --port 8000
```

Default dev API key: `dev-api-key`. Interactive API docs: <http://127.0.0.1:8000/docs>.
The dashboard has a settings drawer for API key and tenant AI policy. A run's
**Auto-fix & verify** button calls `/solve` (propose → test in sandbox → verify →
retry with failure evidence, up to 2 attempts) and shows the latest patch and
L0–L4 verification result. Configure a stronger provider by copying `.env.example`
to `.env` and setting `CODEPILOT_AI_PROVIDER=gemini` plus `CODEPILOT_GEMINI_API_KEY`
(and `external_allowed` + allowlist for the tenant).

### Running without PostgreSQL

The test suite and a quick local demo can run on SQLite:

```powershell
$env:CODEPILOT_DATABASE_URL = "sqlite+aiosqlite:///F:/codepilot-ai/tmp/dev.db"
$env:CODEPILOT_DATABASE_URL_SYNC = "sqlite:///F:/codepilot-ai/tmp/dev.db"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn codepilot_ai.api.main:app --port 8000
```

## Tests and quality gates

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
$env:CODEPILOT_RUN_SANDBOX_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest codepilot_ai/tests/test_sandbox.py -q   # real Docker sandbox tests
cd frontend; & F:\Tools\nodejs\npm.cmd run lint; & F:\Tools\nodejs\npm.cmd run build
```

- Backend: **62 tests pass**, 2 skipped by default (PostgreSQL outbox integration
  when `CODEPILOT_RUN_DB_TESTS!=1`, Docker sandbox integration when
  `CODEPILOT_RUN_SANDBOX_TESTS!=1`). CI enables the PostgreSQL flag against its
  Postgres service; Docker sandbox integration tests run locally with
  `CODEPILOT_RUN_SANDBOX_TESTS=1` (verified: 5/5 sandbox tests pass).
- CI (`.github/workflows/ci.yml`) runs backend migrations + Ruff + pytest with
  PostgreSQL/Valkey services, plus frontend lint and build.

## Configuration

All backend settings use the `CODEPILOT_` prefix; see [.env.example](.env.example)
for the full list. Important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` or `CODEPILOT_DATABASE_URL` / `..._SYNC` | local Postgres | Standard `postgres://` URLs are converted automatically |
| `CODEPILOT_API_KEY` | `dev-api-key` | Dev bearer token |
| `CODEPILOT_AI_PROVIDER` | `ollama` | `ollama` \| `groq` \| `gemini` |
| `CODEPILOT_AI_FALLBACK_PROVIDER` | *(empty)* | Optional fallback provider |
| `CODEPILOT_OLLAMA_MODEL` | `llama3.2:latest` | Local model |
| `CODEPILOT_GEMINI_API_KEY` / `_MODEL` | *(empty)* / `gemini-3.5-flash-lite` | Optional external provider |
| `CODEPILOT_GROQ_API_KEY` / `_MODEL` | *(empty)* / `llama-3.3-70b-versatile` | Optional external provider |
| `CODEPILOT_SANDBOX_BACKEND` | `docker` | `docker` \| `paizaio` \| `wandbox` |
| `CODEPILOT_SANDBOX_RUNTIME` | *(empty)* | `runsc` enables Tier 1 gVisor request (fails closed if missing) |
| `CODEPILOT_DEFAULT_AI_POLICY` | `local_only` | Initial policy for new tenants |
| `CODEPILOT_DEFAULT_ALLOWED_PROVIDERS` | *(empty)* | Initial allowlist (comma separated) |

## Deployment

- **Local all-in-one container:** `docker compose up --build` (adds the `app`
  service, uses the PaizaIO runner because the container has no Docker daemon).
- **Public demo:** [render.yaml](render.yaml) + [Dockerfile](Dockerfile) deploy
  the app and a PostgreSQL database on Render; set `CODEPILOT_GEMINI_API_KEY`
  in the dashboard. Full instructions and tradeoffs: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- Observability: JSON request logs with `X-Request-Id`, Prometheus text metrics
  at `/metrics`, `/healthz` and `/readyz`.

## Known limitations (honest)

- Tier 1 gVisor is configuration-only; not validated on this WSL2 machine. Tier 2
  (Firecracker) is not implemented.
- Public Render deployment uses the remote PaizaIO sandbox and an external model
  provider; do not run private code there.
- Local `llama3.2` repair quality is modest (see benchmark results); `qwen2.5-coder:3b`
  was not promoted after smoke testing showed schema-formatting failures and higher
  latency on this GPU.
- The Groq key available during implementation was expired, so only its adapter
  and policy gate are tested, not live quality.
- Full user/session auth, RBAC, Git PR export and approval workflow from the full
  API contract are not implemented yet; the API uses a static dev bearer key.
- Generated tests are stdlib `test_*` functions; pytest fixtures/classes are not
  supported by the sandbox test runner.

## Documentation

- [Implementation status](docs/IMPLEMENTATION_STATUS.md)
- [Benchmark results](docs/BENCHMARK_RESULTS.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Architecture](docs/ARCHITECTURE.md) · [ADRs](docs/adr/README.md) · [Threat model](docs/THREAT_MODEL.md)
- [API documentation](docs/API_DOCUMENTATION.md) · [Database design](docs/DATABASE_DESIGN.md)
- [Development log](docs/DEVELOPMENT_LOG.md) · [Validation spikes](docs/SPIKES.md)
- [Load test results](docs/LOAD_TEST_RESULTS.md)

## License

TBD (unchanged from earlier plan: open-source/commercial split to be decided).
