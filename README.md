# CodePilot AI

**Verification-first AI debugging, repair and optimisation for real repositories.**

> **Status: Phase 1 complete - architecture, design and validation spikes.** No product code yet. This repository currently contains documentation only. Phase 2 (development environment) is next.

## What CodePilot AI will do

CodePilot AI investigates defects in a software repository, explains root causes with evidence, proposes minimal patches, and proves correctness through isolated builds, tests, security scans and benchmarks. A fix is never labelled "verified" because a model said so; it is verified because the evidence says so.

Planned v1 scope:

- Python repositories (pytest, pip/uv/pyproject)
- Repository-wide indexing and context retrieval
- Deterministic analysis (Ruff, Pyright/mypy, Bandit, Semgrep, pip-audit)
- Evidence-backed root-cause analysis
- Minimal patch proposals with human approval
- Sandboxed verification and regression checks
- Measured optimisation and security remediation

## Architecture at a glance

```text
React dashboard
      |
      v
FastAPI control plane  --->  PostgreSQL (source of truth)
      |                      Valkey (queue/cache)
      |                      Object storage (artifacts)
      v
Analysis workers  --->  Model Gateway (Ollama / optional APIs)
      |
      v
Sandbox runner (ephemeral, no network, no secrets)
```

The control plane and workers are one codebase running as separate processes. The sandbox runner is a separate security boundary and never receives database credentials or model API keys.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [ADR-001](docs/adr/0001-modular-monolith-with-isolated-execution.md).

## Repository layout

```text
codepilot-ai/
  docs/                 Architecture, ADRs, design notes
  docs/adr/             Architecture Decision Records
  README.md             This file
  .gitignore            Ignored build, cache and secret files
  .editorconfig         Consistent editor settings
  .gitattributes        Line-ending policy
```

Application code will be added in later phases. Planned layout (not yet created):

```text
apps/                   API and web frontend
services/               Worker and sandbox runner entry points
packages/               Shared domain, application and infrastructure modules
evals/                  Benchmark tasks and evaluation harness
deploy/                 Docker Compose and deployment assets
```

## Local prerequisites

- Windows with WSL2 (Ubuntu 24.04)
- Docker Engine inside WSL2 (Docker Desktop is not required)
- Python 3.12 via `uv` (from Phase 2)
- Node.js 24+ (from Phase 11)

Docker commands can be run from PowerShell:

```powershell
wsl -d Ubuntu -- docker --version
wsl -d Ubuntu -- docker compose version
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Threat Model](docs/THREAT_MODEL.md)
- [Database Design](docs/DATABASE_DESIGN.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Phase 1 Validation Spikes](docs/SPIKES.md)
- [Architecture Decision Records](docs/adr/README.md)
- [Development log](docs/DEVELOPMENT_LOG.md)
- [Documentation index](docs/README.md)

> On Windows PowerShell 5.1, use `Get-Content -Encoding UTF8 <file>` when reading docs. All files are UTF-8 with LF line endings.

## Status and honesty

- No benchmark results yet.
- No correctness or performance claims will be published without measured evidence.
- ADR-001 to ADR-005 are accepted.
- The threat model, database design and API contract are **drafts** that will evolve with implementation.
- Phase 1 validation spikes are complete; results and limitations are in [docs/SPIKES.md](docs/SPIKES.md). Spike code was throwaway and is not committed.
- Nothing in this repository is production-ready.

## License

TBD. The open-source/commercial split will be decided before any public release.