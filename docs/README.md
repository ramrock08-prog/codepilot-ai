# CodePilot AI Documentation

> **Phase 1 - architecture and design.** Documents marked *planned* do not exist yet.

## Document map

| Document | Purpose | Status |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System context, components, data flow and guiding principles | Approved (Phase 1) |
| [adr/](adr/README.md) | Architecture Decision Records and their rationale | Active - ADR-001 to ADR-005 accepted |
| [THREAT_MODEL.md](THREAT_MODEL.md) | Threat model, trust boundaries and security controls | Draft v1 (Phase 1) |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Entity model, relationships, indexes and migration policy | Draft (Phase 1) |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | API contracts, errors, pagination, SSE and examples | Draft v1 contract (Phase 1) |
| [SPIKES.md](SPIKES.md) | Phase 1 validation spike setup, measurements and limitations | Complete (Phase 1) |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Chronological record of work, decisions and open questions | Active |
| SECURITY.md | Security policy, disclosure process and controls | Planned |
| TESTING.md | Test strategy, fixtures and quality gates | Planned (Phase 3) |
| PERFORMANCE.md | Benchmark methodology and measured results | Planned (Phase 9) |
| INTERVIEW_PREPARATION.md | Concepts, trade-offs and interview question bank | Planned |
| CONTRIBUTING.md | Development workflow and review standards | Planned (Phase 2) |

## Documentation rules

1. **Decisions get an ADR.** If a choice is expensive to reverse, record the context, alternatives and consequences.
2. **ADRs are append-only.** To change a decision, write a new ADR that supersedes the old one. Do not rewrite history.
3. **Claims require evidence.** Performance, correctness and security statements must reference a benchmark, test or threat-model entry.
4. **No secrets.** Never commit API keys, tokens, passwords or private repository content.
5. **Docs move with code.** A change that alters behaviour updates the relevant document in the same pull request.
6. **Write for a future maintainer.** Explain *why*, not only *what*.

## Current phase

**Phase 1 complete (2026-12-18): architecture, design and validation spikes.**

- Architecture approved; ADR-001 to ADR-005 accepted.
- Threat model v1, database design and draft API contract written.
- Validation spikes completed; results and limitations are recorded in [SPIKES.md](SPIKES.md).

**Outstanding Phase 0 research backlog** (tracked, not blocking Phase 2 setup): write the dated competitive analysis and PRD into `docs/`, and build benchmark dataset v0 (30-50 Python bug tasks with fail-to-pass and pass-to-pass tests). The benchmark is required before the evaluation claims in Phases 5-8 and before Phase 1's "benchmark harness" can measure anything real.

**Next - Phase 2: development environment and repository setup.** Python 3.12 with `uv`, Docker Compose for PostgreSQL and Valkey, pre-commit and CI. No product code yet.

## Reading docs on Windows PowerShell 5.1

All documentation is UTF-8 (LF). Windows PowerShell 5.1's `Get-Content` may decode non-ASCII characters incorrectly; use:

```powershell
Get-Content -Encoding UTF8 docs\ARCHITECTURE.md
```

or open the repository in VS Code or PowerShell 7.