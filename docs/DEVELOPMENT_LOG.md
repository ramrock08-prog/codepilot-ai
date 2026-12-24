# Development Log

Chronological record of engineering work, decisions and open questions. This is not a replacement for ADRs; it captures the day-to-day context around them.

## 2026-12-18 - Phase 0/1 setup

### Environment

- Windows development machine, 16 GB RAM, 12 logical CPUs, NVIDIA RTX 2050 with 4 GB VRAM.
- WSL2 2.5.10 with Ubuntu 24.04.3 LTS.
- Ubuntu virtual disk moved from `C:` to `F:\WSL\Ubuntu\ext4.vhdx`; home files and Miniconda preserved. Backup at `F:\WSL\ubuntu-backup-before-move.tar` (4.13 GB) retained temporarily.
- Docker Engine 29.10.2 and Docker Compose v5.8.1 installed inside Ubuntu; `hello-world` verified as the normal user.
- Docker data lives in `/var/lib/docker` inside the WSL virtual disk on `F:`.
- `.wslconfig` limits WSL to 8 GB RAM, 8 CPUs and 2 GB swap. It remains on `C:` because WSL requires it in the Windows user profile; it contains no project data.
- Sparse VHD is disabled by WSL due to a reported corruption risk; not forced. Disk usage will be monitored.
- Project path chosen by the owner: `F:\codepilot-ai`. (`F:\PROJECTS` was renamed to `F:\hardware_PROJECTS`; it was not modified.)

### Completed

- Initialized the repository with documentation only.
- Added `README.md`, `.gitignore`, `.editorconfig` and `.gitattributes`.
- Added `docs/ARCHITECTURE.md` (draft), documentation index, ADR index and ADR template.
- Wrote and accepted `ADR-001: Modular monolith with isolated execution`.

### Decisions

- Python-only v1; other languages arrive through analyzer adapters.
- Modular monolith with separate API, worker and sandbox-runner processes.
- PostgreSQL is the source of truth; the queue only delivers work (to be formalised in ADR-002).
- Sandbox runner has no database or model credentials (to be detailed in ADR-003).
- Local-first AI with model-provider abstraction; external APIs are optional and policy-controlled.

### Open questions

- Exact sandbox runtime for local development versus public multi-tenant deployment.
- Dependency installation strategy for projects with native build steps.
- Data-retention policy for snapshots, logs and prompts.
- Minimum API contract for the dashboard and future CLI.
- Which retrieval signals improve localisation, measured rather than assumed.

### Phase 1 design completion (same day)

Added to close the documentation gaps identified in the Task 1 review:

- `ADR-002`: PostgreSQL as source of truth, run state machine, leases, idempotency and transactional outbox (Proposed).
- `ADR-003`: sandbox isolation tiers (Tier 0 hardened Docker locally, Tier 1 gVisor for multi-tenant, Tier 2 microVM) and runner contract (Proposed).
- `ADR-004`: Model Gateway, capability registry, task routing, tenant AI policy, structured outputs, budgets and caching (Proposed).
- `ADR-005`: evidence, findings, root-cause confidence and deterministic verification verdict rules (Proposed).
- `THREAT_MODEL.md`: assets, actors, trust boundaries, 17-threat register, prompt-injection and supply-chain controls, phase security gates, residual risks.
- `DATABASE_DESIGN.md`: conventions, Mermaid ERD, table definitions, indexes, invariants, retention and migration policy.
- `API_DOCUMENTATION.md`: draft v1 contract with auth, RFC 9457 errors, pagination, idempotency, SSE and examples.
- Updated `ARCHITECTURE.md`, documentation index and ADR index.

ADR-002 through ADR-005 were initially marked **Proposed** pending owner review; they were accepted after caveat closure later the same day (see below).

### Caveat closure and validation spikes (same day)

The owner asked for the Phase 1 design caveats to be closed before moving on.

Design updates:

- **ADR-002:** dispatcher concurrency and duplicate-publish semantics; deterministic sandbox `job_id` reserved in `run_steps.external_ref` before submission; retry retrieves the existing job/result.
- **ADR-003:** runner-local job registry and `job_id` idempotency; no silent downgrade to plain Docker for multi-tenant; Tier 1 (gVisor) explicitly untested on WSL2 and gated in Phase 12.
- **ADR-004:** schema-constrained decoding preferred; Phase 1 spike evidence added.
- **ADR-005:** PostgreSQL enforcement section: deferred constraint trigger `verifications_verdict_guard`, append-only checks, raw-SQL tests, verification immutability.
- **DATABASE_DESIGN:** approval-policy columns, precise verification invariants, proposed retention defaults.
- **API_DOCUMENTATION:** patch approval policy, snapshot source policy, final SSE event envelope and event names.
- **ARCHITECTURE:** implementation status table; open questions reduced to empirical/implementation items.
- ADR-002 to ADR-005 marked **Accepted** after owner go-ahead.

Phase 1 validation spikes (throwaway code in git-ignored `tmp/phase1-spikes/`; full results in `docs/SPIKES.md`):

1. **Tree-sitter 0.27.0 + tree-sitter-python 0.25.0:** parsed 4 sample Python files in 4.28 ms total; `broken.py` produced a partial tree with a missing `)` error node instead of crashing. Syntax-only; semantic resolution still needs `ast`/Pyright/Jedi, parent linking and deterministic source ordering.
2. **Ruff 0.17.8 -> SARIF 2.1.0:** 6 results for the fixture. URIs are absolute `file:///F:/...` paths and `invalid-syntax` was emitted twice for one file. Normaliser must strip roots, decode URIs, reject out-of-snapshot paths, handle exit codes 0/1/2 and fingerprint duplicates.
3. **Ollama 0.40.22 + llama3.2:latest:** 3/3 schema-valid structured outputs for one small RCA schema; cold 12.1 s, warm ~1.4 s; 204 prompt tokens, 49 output tokens. This validates the plumbing only - not code reasoning quality or general schema reliability. No default model selected.

Open items after caveat closure: retrieval-signal evaluation, Tier 1 validation on a dedicated host, local model selection, Git provider/PR export design. Listed in `ARCHITECTURE.md` section 9.

### Next

- **Outstanding Phase 0 backlog:** dated competitive analysis and PRD in `docs/`, benchmark dataset v0 (30-50 Python bug tasks with fail-to-pass and pass-to-pass tests), metrics baseline plan. Required before Phases 5-8 evaluation claims.
- **Phase 2:** development environment and repository setup - `uv` with Python 3.12 kept on F:, Docker Compose for PostgreSQL and Valkey, pre-commit, CI, configuration conventions.
- **Phase 3:** core backend - FastAPI, auth/tenancy, core schema + Alembic, run state machine, outbox/worker.
## 2026-12-18 - Phase 2 Task 2: dev environment and repo setup

### What changed

- Added docker-compose.yml for local PostgreSQL 17 (alpine) + Valkey 7.2 (alpine) on WSL2 Docker; healthchecks verified (both healthy, pg_isready accepting connections, alkey-cli ping PONG).
- Added .pre-commit-config.yaml (ruff + ruff-format + local pytest hook).
- Added .github/workflows/ci.yml (uv + Python 3.12 + ruff + pytest on push/PR).
- Added CONTRIBUTING.md with F:-drive/uv setup, layout conventions, and safety notes.
- Installed pre-commit in the project venv.

### Notes

- Docker compose uses local-dev credentials (codepilot/changeme) and no RDB persistence for Valkey; acceptable for dev only, not for shared/production environments.
- Postgres observed a clean automatic recovery after restart during verification; no data loss.

### Next

- Phase 3 Task 1: FastAPI skeleton + config, auth/tenancy scaffolding, run state machine, outbox/worker skeleton, first DB migration.

## 2026-12-18 - Phase 3 Task 2: DB-backed runs, outbox worker and Alembic

### What changed

- Added SQLAlchemy models for organizations, projects, uns, un_events, outbox_messages, idempotency_keys.
- Added Alembic setup and generated/applied initial migration (551660309993_initial_schema) against local PostgreSQL.
- Added async application service codepilot_ai/application/runs.py: atomic run creation/transition with event rows, outbox rows, optimistic concurrency (expected_version) and tenant scoping.
- Replaced in-memory run API with DB-backed endpoints using AsyncSession.
- Added outbox worker skeleton (workers/outbox.py) with drain_once and integration test.
- Added iosqlite test dependency; API tests now run against an isolated SQLite DB with dependency overrides.

### Verification

- pytest -q: 16 passed, 1 skipped (Postgres integration test skipped by default).
- With local WSL Docker/Postgres running and CODEPILOT_RUN_DB_TESTS=1, the outbox integration test passes.
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.

### Notes

- Postgres in WSL Compose restarts whenever the WSL session ends; keep a WSL session alive (e.g. wsl -d Ubuntu -- sleep 60) when running DB integration tests from Windows.
- GitHub Actions workflow file (.github/workflows/ci.yml) is present locally but cannot be pushed with the current OAuth token (no workflow scope). Code commits are still pushed.

### Next

- Phase 3 Task 3: Valkey Streams publisher for outbox, readiness check (DB/Valkey), idempotency middleware, and API-level org/project bootstrap endpoints.

## 2026-12-18 - Phase 3 Task 3: outbox publisher, readiness and idempotency

### What changed

- Added infrastructure/queue.py with Valkey/Redis client and Streams publisher (XADD to codepilot:outbox:<topic>).
- Added workers/main.py entry point that drains the outbox and publishes to Valkey Streams.
- /readyz now checks PostgreSQL (SELECT 1) and Valkey (PING) and returns 503 when either is unavailable.
- Added pplication/idempotency.py: validates Idempotency-Key (8-128 visible ASCII), hashes body+org, replays stored responses with Idempotent-Replayed: true, and rejects key reuse with different body (409).
- Run creation is now idempotent and available at both /api/v1/runs and /api/v1/orgs/{org_id}/runs.
- Added org/project bootstrap endpoints: GET /api/v1/orgs/me and POST /api/v1/orgs/{org_id}/projects.
- Added edis to runtime deps and iosqlite to dev deps.

### Verification

- pytest -q: 17 passed, 1 skipped (Postgres-only test).
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.

### Next

- Phase 4: ingestion/indexing - local source snapshot ingest, Tree-sitter symbol extraction, repo map and context retrieval.

## 2026-12-18 - Phase 4 Task 1: snapshot ingest (first slice)

### What changed

- Added codepilot_ai/domain/snapshot.py: deterministic source snapshot bundle builder (path/size/hash/line count/language/binary detection, skip list, size/file-count limits, clear errors).
- Added codepilot_ai/application/ingest.py: persist snapshot and files from a SnapshotBundle; list snapshot files with tenant scoping.
- Extended models with epositories, snapshots, iles; generated Alembic migration 2036db852895_add_repositories_snapshots_files.
- Added tests: snapshot builder behaviour (paths, hashes, line counts, skip list, determinism) and ingest persistence via in-memory SQLite.
- Fixed line-count semantics (files ending with newline are not double counted).

### Verification

- pytest -q: 22 passed, 1 skipped (Postgres-only test).
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.

### Next

- Phase 4 Task 2: Tree-sitter symbol extraction for Python, repo map, and context retrieval queries.

## 2026-12-18 - Phase 4 Task 2: Tree-sitter Python symbol extraction (first slice)

### What changed

- Added codepilot_ai/domain/python_symbols.py using 	ree-sitter/	ree-sitter-python: extracts class and function definitions, builds qualified names (e.g. A.m), and records source positions.
- Added runtime dependencies 	ree-sitter>=0.25 and 	ree-sitter-python>=0.25 to pyproject.toml.
- Added tests for symbol extraction (classes, methods, top-level functions, positions).

### Verification

- pytest -q: 23 passed, 1 skipped (Postgres-only test).
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.

### Next

- Phase 4 Task 3: repo map and context retrieval queries over snapshot files and symbols.
- Storage of file contents (needed to extract symbols from DB snapshots) and a service that converts symbols to findings/context.

## 2026-12-18 - Phase 4 Task 3: repo map and symbol search (first slice)

### What changed

- Added codepilot_ai/domain/repo_map.py with uild_repo_map (group files by top-level directory) and search_symbols (exact symbol-name match).
- Added tests for repo map grouping and symbol search.

### Verification

- pytest -q: 25 passed, 1 skipped (Postgres-only test).
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.

### Next

- Phase 4 Task 4: persist symbols from snapshots and query via API/DB.

## 2026-12-18 - CI workflow fixed

- .github/workflows/ci.yml now installs project dependencies via uv pip install --system -e ".[dev]".
- Added PostgreSQL 17 and Valkey 7.2 service containers to the job.
- Added a lembic upgrade head step.
- Set CODEPILOT_RUN_DB_TESTS=1 so the PostgreSQL integration test runs.
- File was committed locally; push is still blocked by the missing workflow scope on the GitHub OAuth token.

## 2026-12-18 - Phase 4 Task 4: persist Python symbols from snapshots

### What changed

- Added iles.content (text content for non-binary files) to the File model and migration.
- Added symbols table (name, qualified_name, kind, source position) with unique constraint on (file_id, qualified_name).
- create_snapshot now stores file content and, for Python files, extracts Tree-sitter symbols and persists them.
- Added list_symbols(session, org_id=..., snapshot_id=...) to query persisted symbols.
- Added/updated tests: snapshot ingest now asserts that Python files yield persisted symbols.

### Migration

- New revision ea7e005f69f0 (dd file content and symbols), applied to local Postgres.

### Verification

- pytest -q: 25 passed, 1 skipped (Postgres-only test).
- uff check codepilot_ai alembic --select=E,F,I --ignore=E501: clean.
- Alembic migration applied successfully against local Postgres.

### Next

- Phase 5: static analysis adapters and SARIF normalisation.

## 2026-12-25 - Phases 7-14: AI repair, verification, benchmark, security, dashboard, deployment

### What changed

- **Bug fixes from Phase 6:** removed duplicate `findings` index declarations that crashed every DB test, and imported the missing `RunEvent` in `application/runs.py`. Moved a broken half-finished attempt (false "All Phases Complete" README, commented-out routers, stray demo files) to `tmp/abandoned-attempt/`.
- **Phase 7 (AI repair + Model Gateway):** added `ModelGateway` with task profiles, Pydantic structured outputs, bounded validation repair, provider fallback, circuit breaker, token/call/time budgets, tenant-scoped cache, secret redaction and `model_calls` telemetry; Ollama and OpenAI-compatible (Groq/Gemini) adapters; `analyze`, `propose-patch`, `generate-tests`, `review`, `solve` endpoints and append-only `run_artifacts` / `run_events`. RCA evidence uses deterministic candidate IDs resolved back to real context lines.
- **Phase 8 (verification):** rewrote the container runner to pipe scripts over stdin with hardened flags (`--read-only`, `--network none`, `--cap-drop ALL`, `no-new-privileges`, pids/memory/cpu limits, non-root), added a stdlib test runner inside the sandbox, and `application/verification.py` (L0 syntax, L1 provided tests, L2 regression, L3 generated tests, L4 Ruff/Bandit re-scan) with verdicts `verified/partial/unverified/failed`.
- **Phase 9 (benchmark):** QuixBugs harness and CLI. Measured llama3.2:latest 3/10 solved, 90% schema valid; Gemini gemini-3.5-flash-lite 7/10 solved, 100% schema valid, ~3.4 s average. Groq key expired. See `docs/BENCHMARK_RESULTS.md`.
- **Phase 10 (security):** fixed Bandit adapter to consume Bandit JSON and emit SARIF 2.1.0 (installed Bandit lacks SARIF output), fixed Ruff executable resolution, added `security-scan` endpoint and L4 comparison.
- **Phase 11 (dashboard):** React 19 + Vite dashboard in `frontend/`; FastAPI serves `frontend/dist` when built.
- **Phase 12 (sandbox):** Tier 0 hardened Docker verified locally; `codepilot_sandbox_runtime=runsc` enables Tier 1 gVisor with fail-closed behaviour (not validated on WSL2); remote PaizaIO backend added for public demo hosts without Docker (labelled `backend="paizaio"`). Piston public API was evaluated and rejected (now whitelist-only, HTTP 401).
- **Phase 13 (ops):** JSON logs + `X-Request-Id` middleware, `/metrics`, multi-stage `Dockerfile`, app service in `docker-compose.yml`, `render.yaml`, CI backend + frontend jobs, `.env.example`.
- **Phase 14 (readiness):** `scripts/load_test.py`; clean local read smoke test 90 requests, concurrency 10, 0 errors, 56.5 req/s. Fixed Alembic `now()` defaults to `sa.func.now()` so SQLite quickstart migrations work; ensured tenancy bootstrap tolerates concurrent first requests.
- **Providers:** Gemini `gemini-3.5-flash-lite` added as optional external provider via the same OpenAI-compatible adapter (supports `json_schema` structured outputs with strict validation). Public blueprint uses Gemini + Wandbox; local default remains Ollama `llama3.2:latest` + Docker.

### Verification

- `pytest -q`: 68 passed, 2 skipped (Postgres integration gated by `CODEPILOT_RUN_DB_TESTS=1`; Docker sandbox integration gated by `CODEPILOT_RUN_SANDBOX_TESTS=1`).
- `ruff check .`: clean (project config with E/F/I/UP/B rules).
- Alembic `upgrade head` verified on fresh SQLite and on local PostgreSQL 17 in WSL Docker (revision `c7a1e9d2f4b0`).
- Real Ollama + Docker end-to-end on the gcd sample: RCA 200 with resolved evidence in 4.8 s; patch proposal and verification executed; local 3B patch quality remains the limiting factor.
- Wandbox backend smoke-tested for code execution and test runner parsing.

### Known limitations

- Tier 1 gVisor not validated here; Tier 2 microVM not implemented.
- Full session/RBAC auth and Git PR export remain future work.
- Local llama3.2 repair accuracy is modest; Gemini is the measured best provider but is external.
- Groq was not benchmarked because the available key was expired.

## 2026-12-25 - Public Render deployment

- Created Render Postgres `codepilot-db` (free, Oregon, Postgres 17) and Docker web service `codepilot-ai` at https://codepilot-ai-y0ts.onrender.com from the public GitHub repo.
- First public check showed Wandbox returning HTTP 403 from Render's network (Cloudflare block) -> execution returned `sandbox_unavailable`. Added `sandbox_runner/paizaio.py` (PaizaIO guest runner API, backend label `paizaio`) and switched the public service env to `CODEPILOT_SANDBOX_BACKEND=paizaio`; verified locally and on the public URL.
- Public instance runs Gemini `gemini-3.5-flash-lite` (external_allowed, allowlist gemini) and demo API key `dev-api-key`; code execution and prompts go to third-party PaizaIO/Gemini for the demo.

## 2026-12-25 - Edge-case audit and hardening pass

- Artifact, event, run and model-call timestamps now use a Python-side microsecond UTC default in addition to the DB server default. This fixes latest-artifact/event ordering ambiguity within one transaction (PostgreSQL `now()` is transaction-constant; SQLite CURRENT_TIMESTAMP has one-second resolution).
- `PATCH /api/v1/runs/{id}` updates `goal`, `source_code` and `test_code`; the dashboard now syncs edited source/tests before AI actions so Analyze/Propose/Generate/Review/Auto-fix use the current editor content and Auto-fix works with newly typed tests.
- `POST /runs/{id}/sandbox-execute`, `/verify`, `/security-scan` and `/patch-execute` now accept an omitted JSON body instead of returning 422.
- `/readyz` treats Valkey as optional (`optional_unavailable`) and only returns 503 when the database check fails.
- Gemini/OpenAI-compatible provider retries with `json_object` if a server rejects `json_schema`; shared circuit breaker persists across requests in the process.
- RCA evidence IDs are accepted case-insensitively; generated tests reject `import pytest` so the stdlib sandbox runner never gets an unrunnable file.
- Duplicate project slug races return 409 in both project endpoints.
- Added regression tests (66 passed, 2 skipped; sandbox integration 5/5).

## 2026-12-25 - Dashboard polish and diff/stage fixes

- Unified diffs now always terminate each line with a newline, fixing "-" and "+" change lines being concatenated when source lacked a trailing newline. The dashboard also normalises old malformed diff artifacts at render time and counts +1/-1 correctly.
- Stage is human-readable in the run header (e.g. "Patch verified"), the internal version number is removed, Run ID is shortened with the full ID on hover, and a verified stage is preserved when Analyze/Propose/Run are clicked again on a succeeded run.
- Removed internal-style details from the UI: prompt version chip, raw event names (`run.queued`, `verdict.failed`), artifact UUIDs and internal payload keys. The activity timeline now shows human-readable step names and concise summaries (raw payload remains in the hover title).
- Model telemetry now uses readable task/provider labels ("Root cause", "Patch repair", "Gemini"), shows "Cached" rows without zero tokens/0 ms, and lists the latest 8 calls with a count note.
- Sidebar provider/policy label capitalised ("Gemini · External allowed"); sandbox backend shown as "PaizaIO"/"Docker"; Code-under-test helper and toolbar hint shortened; "Latest artifact..." replaced with "Latest result for each step"; backticks removed from editor hints.
- Backend regression tests added for diff newlines and stage preservation (68 passed, 2 skipped).
