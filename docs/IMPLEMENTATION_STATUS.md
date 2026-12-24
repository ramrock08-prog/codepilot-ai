# CodePilot AI Implementation Status

- **Updated:** 2026-12-25
- **Version:** 0.2.0
- **Scope:** Phases 0-14 of the roadmap in [ARCHITECTURE.md](ARCHITECTURE.md) section 11.

This page is intentionally blunt about what is implemented, what is measured, and
what remains a documented limitation. No claim below is based on model confidence;
every verification and benchmark number comes from executed code.

## Phase summary

| Phase | Area | Status | Evidence / notes |
|---|---|---|---|
| 0 | Research, PRD, competitive analysis, benchmark v0 | Complete | `docs/PRD.md`, `docs/COMPETITIVE_ANALYSIS.md`, `benchmark/v0/quixbugs` (QuixBugs, 40 Python programs) |
| 1 | Architecture, ADRs, threat model, ERD, API contract, spikes | Complete | `docs/ARCHITECTURE.md`, `docs/adr/`, `docs/SPIKES.md` |
| 2 | Dev environment, Docker Compose, CI | Complete | `docker-compose.yml` (Postgres, Valkey, app), `.github/workflows/ci.yml` |
| 3 | Core backend, auth/tenancy, run state machine, idempotency, outbox | Complete | `codepilot_ai/api/`, `application/`, `infrastructure/`; tests |
| 4 | Ingestion, snapshots, symbols, repo map | Complete | `application/ingest.py`, `domain/python_symbols.py`, `domain/repo_map.py` |
| 5 | Static analysis adapters (Ruff, Bandit) + SARIF normalisation | Complete (fixed) | `integrations/ruff.py`, `integrations/bandit.py`, `application/static_analysis.py`; Bandit JSON normalised to SARIF 2.1.0 |
| 6 | Root-cause workflow, sandbox runner, symptom extraction, verdicts, patch execution | Complete (hardened) | `sandbox_runner/execution.py`, `domain/symptom_extraction.py`, `domain/verdicts.py`, `domain/patch_execution.py` |
| 7 | AI repair workflow and Model Gateway | Complete | `application/model_gateway.py`, `infrastructure/providers/`, `application/ai_workflows.py`, `POST /api/v1/runs/{id}/analyze`, `/propose-patch`, `/generate-tests`, `/review`, `/solve` |
| 8 | Test generation and verification engine | Complete | `application/verification.py`, `POST /api/v1/runs/{id}/verify`, `POST /api/v1/runs/{id}/generate-tests` |
| 9 | Optimisation and benchmarking | Complete (limited scope) | QuixBugs repair harness `codepilot_ai/evaluation/benchmark.py`, `scripts/run_benchmark.py`, results in `docs/BENCHMARK_RESULTS.md`; optimisation is measured via latency, no automated performance-rewrite workflow yet |
| 10 | Security analysis features | Complete (MVP) | `POST /api/v1/runs/{id}/security-scan` returns normalised Ruff + Bandit findings; L4 re-scan in verification |
| 11 | Dashboard | Complete | `frontend/` React 19 + Vite dashboard, served by FastAPI from `frontend/dist` |
| 12 | Tier 1 gVisor / Tier 2 microVM hardening | **Partial** | Tier 0 hardened Docker implemented and integration-tested locally; Tier 1 is configuration-only (`CODEPILOT_SANDBOX_RUNTIME=runsc`, fails closed if unavailable) and was **not** validated on this WSL2 host; Tier 2 (Firecracker) not implemented |
| 13 | Observability, CI/CD, deployment | Complete (config) | JSON request logs, `/metrics`, `Dockerfile` multi-stage, `docker-compose.yml`, `render.yaml`, CI backend + frontend jobs; public Render deployment configured via `render.yaml` (see `docs/DEPLOYMENT.md`) |
| 14 | Performance and production readiness | Complete (smoke level) | `scripts/load_test.py`, results in `docs/LOAD_TEST_RESULTS.md`; production checklist and limitations in README |

## Honest limitations

- **No autonomous PR creation or merge.** Approval/export is not wired to a Git provider yet.
- **Tier 2 microVM isolation is not implemented.** The public Render demo uses the remote
  sandbox execution backend and labels every result `backend="paizaio"`; local use
  defaults to hardened Docker.
- **Local model quality is modest.** `llama3.2:latest` (3B, general purpose) solved
  3/10 QuixBugs repair tasks in the measured run. `qwen2.5-coder:3b` was pulled and
  smoke-tested but is not the default: in the smoke test it returned prose instead of
  schema-valid JSON and was slower on this 4 GB VRAM machine.
- **Groq key was expired** during implementation (`invalid_api_key` / HTTP 401/403), so
  Groq quality could not be measured. The adapter is implemented and policy-gated.
- **Gemini** (OpenAI-compatible endpoint) is supported as an optional external provider
  for deployments without Ollama; it requires `external_allowed` tenant policy.
- **Full authentication/roles from API docs section 2** are still represented by the
  dev static bearer token + tenant header; OIDC/session auth is future work.
- **Verification L3** uses generated stdlib tests; pytest fixtures/classes are not
  supported inside the sandbox test runner.
