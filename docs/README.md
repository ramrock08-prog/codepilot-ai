# CodePilot AI Documentation

> **Status:** Phases 0-14 are implemented at MVP/demo level. Per-phase status
> and honest limitations are tracked in
> [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Document map

| Document | Purpose | Status |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System context, components, data flow and guiding principles | Implemented through Phases 0-14 at MVP/demo level |
| [adr/](adr/README.md) | Architecture Decision Records and their rationale | Active - ADR-001 to ADR-005 accepted |
| [THREAT_MODEL.md](THREAT_MODEL.md) | Threat model, trust boundaries and security controls | Draft v1 |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Entity model, relationships, indexes and migration policy | Draft v1 |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | API contract, errors, idempotency, pagination and implemented v0.2.0 endpoints | Contract + implemented endpoint list |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | Phase-by-phase status, evidence and honest limitations | Current |
| [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) | QuixBugs benchmark methodology and measured results | Measured (10/40 tasks) |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Local, Docker Compose and Render deployment | Current |
| [LOAD_TEST_RESULTS.md](LOAD_TEST_RESULTS.md) | Light read/health load smoke-test results | Measured |
| [PRD.md](PRD.md) | Product requirements | Draft v0 |
| [COMPETITIVE_ANALYSIS.md](COMPETITIVE_ANALYSIS.md) | Competitive research | Dated snapshot |
| [SPIKES.md](SPIKES.md) | Validation spike setup, measurements and limitations | Complete |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Chronological record of work, decisions and open questions | Active |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | Development workflow and review standards | Current |
| SECURITY.md | Security policy, disclosure process and controls | Planned |
| TESTING.md | Test strategy, fixtures and quality gates | Planned |
| PERFORMANCE.md | Benchmark methodology and measured results | Covered partly by [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) and [LOAD_TEST_RESULTS.md](LOAD_TEST_RESULTS.md) |
| INTERVIEW_PREPARATION.md | Concepts, trade-offs and interview question bank | Planned |

## Documentation rules

1. **Decisions get an ADR.** If a choice is expensive to reverse, record the context, alternatives and consequences.
2. **ADRs are append-only.** To change a decision, write a new ADR that supersedes the old one. Do not rewrite history.
3. **Claims require evidence.** Performance, correctness and security statements must reference a benchmark, test or threat-model entry.
4. **No secrets.** Never commit API keys, tokens, passwords or private repository content.
5. **Docs move with code.** A change that alters behaviour updates the relevant document in the same pull request.
6. **Write for a future maintainer.** Explain *why*, not only *what*.

## Current status

- **Phases 0-14:** implemented at MVP/demo level (see [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)).
- **Architecture and design:** ADR-001 to ADR-005 accepted; threat model, database design and API contract written.
- **Measured results:** QuixBugs repair benchmark and a light read/health load smoke test are recorded in [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) and [LOAD_TEST_RESULTS.md](LOAD_TEST_RESULTS.md).
- **Deployment:** Render blueprint (`render.yaml`) and multi-stage `Dockerfile` are present; see [DEPLOYMENT.md](DEPLOYMENT.md).
- **Known gaps:** Tier 1 gVisor is configuration-only, Tier 2 microVM isolation is not implemented, full auth/RBAC and Git PR export are not implemented, and generated tests support stdlib `test_*` functions only. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md#honest-limitations).

## Reading docs on Windows PowerShell 5.1

All documentation is UTF-8 (LF). Windows PowerShell 5.1's `Get-Content` may decode non-ASCII characters incorrectly; use:

```powershell
Get-Content -Encoding UTF8 docs\ARCHITECTURE.md
```

or open the repository in VS Code or PowerShell 7.
