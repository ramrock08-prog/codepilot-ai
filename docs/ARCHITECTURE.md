# CodePilot AI Architecture

> **Status: implemented through Phases 0-14 at MVP/demo level (2026-12-25).** This document summarises the agreed direction. Detailed decisions live in [ADRs](adr/README.md). Per-phase implementation status and honest limitations are tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md); implementation phases are listed in section 11.

## 1. Mission

CodePilot AI investigates software defects, explains root causes with evidence, proposes minimal patches, and verifies correctness, security and performance by executing code in isolation. The product's unit of value is a **verified engineering change with evidence**, not a chat response.

## 2. Goals and non-goals

### Goals

- Repository-level understanding of Python projects.
- Evidence-backed defect detection and root-cause analysis.
- Minimal, human-approved patches.
- Execution-verified correctness and regression safety.
- Measured optimisation and security remediation.
- Model-independent AI usage with local-first operation.
- Auditability suitable for enterprise adoption.

### Non-goals for v1

- Supporting every programming language.
- Autonomous merging or pushing to protected branches.
- Replacing CI systems or human code review.
- Training foundation models.
- Running untrusted code on the control-plane host.
- Kubernetes or microservices before measured need.

## 3. Principles

1. **Deterministic-first.** Compilers, linters, tests, profilers and scanners decide facts. AI explains, prioritises and proposes.
2. **Evidence over assertion.** Every finding, cause and verdict cites machine-checkable evidence.
3. **Untrusted by default.** Repository content, dependencies and model output are hostile inputs.
4. **Database is the source of truth.** Queues deliver work; they do not own workflow state.
5. **Modular monolith, isolated processes.** One codebase, explicit module boundaries, separate runtime processes, and a hard sandbox boundary.
6. **Honest labels.** A patch is `Verified`, `Partial`, `Unverified` or `Failed` based on executed checks, never on model confidence.

## 4. System context

```text
Developer
   |
   | HTTPS (REST + SSE)
   v
React dashboard  --->  FastAPI control plane
                              |
              +---------------+----------------+
              |               |                |
        PostgreSQL         Valkey          Object storage
      (source of truth)  (queue/cache)     (snapshots, logs, diffs)
              |
              v
       Analysis workers  --->  Model Gateway  --->  Ollama / optional APIs
              |
              | narrow execution API
              v
       Sandbox runner (ephemeral container or microVM)
       no network by default, no secrets, CPU/memory/time limits
```

## 5. Runtime components

| Component | Responsibility | Trust boundary |
|---|---|---|
| Web dashboard | Findings, evidence, diffs, verification, benchmarks, approvals | Untrusted client; authenticated API only |
| API / control plane | Auth, tenancy, validation, run state machine, policy, audit, reports | Trusted application code |
| Analysis workers | Ingestion, indexing, analysis, AI workflows, verification coordination | Trusted application code; no user code execution |
| Model Gateway | Provider abstraction, routing, structured outputs, budgets, telemetry | Holds model credentials; never exposed to sandbox |
| Sandbox runner | Executes builds, tests, scanners and benchmarks | **Untrusted:** no database or API credentials |
| PostgreSQL | Durable state, findings, evidence, approvals, audit events | Trusted data store |
| Valkey | Task delivery, cache, locks | Trusted infrastructure |
| Object storage | Immutable snapshots and run artifacts | Trusted storage, tenant-scoped paths |
| Observability | Traces, metrics, structured logs, alerts | No secrets or private code in logs |

## 6. Primary data flow

1. **Snapshot:** pin a repository at a commit SHA; store read-only; scan and redact secrets.
2. **Index:** parse with Tree-sitter and Python `ast`; build symbols, imports, call graph and repo map incrementally.
3. **Analyse:** run deterministic tools; normalise findings (SARIF where supported).
4. **Triage:** deduplicate, rank and map findings to suspect code.
5. **Investigate:** generate hypotheses, test them with tools, reproduce in the sandbox, produce an evidence-backed root cause.
6. **Repair:** propose minimal unified diffs in an isolated worktree.
7. **Verify:** execute build, targeted tests, regression tests, generated tests and security re-scans in the sandbox.
8. **Review:** apply policy checks and AI review; run benchmarks when optimisation is claimed.
9. **Report:** persist artifacts and show an auditable report.
10. **Approve:** a human approves before any branch or pull request is created.

Failure at verification returns evidence to repair for a **bounded** number of attempts, then stops and reports honestly.

## 7. Verification levels

| Level | Check | Purpose |
|---|---|---|
| L0 | Syntax, compile, lint, type-check | The patch is structurally valid |
| L1 | Targeted failing test now passes | The reported defect is addressed |
| L2 | Full existing suite still passes | No regression |
| L3 | Generated edge-case tests | Broader confidence |
| L4 | Security re-scan and policy review | No new vulnerability or forbidden change |
| L5 | Benchmark before/after (optional) | Measured performance claim |

## 8. Key decisions and design documents

| Decision | Record | Status |
|---|---|---|
| Modular monolith with isolated execution | [ADR-001](adr/0001-modular-monolith-with-isolated-execution.md) | Accepted |
| Postgres as source of truth and transactional outbox | [ADR-002](adr/0002-postgres-source-of-truth-and-outbox.md) | Accepted |
| Sandbox isolation tiers and execution boundary | [ADR-003](adr/0003-sandbox-isolation-tiers.md) | Accepted |
| Model Gateway and provider abstraction | [ADR-004](adr/0004-model-gateway-and-provider-abstraction.md) | Accepted |
| Evidence, findings and verification result model | [ADR-005](adr/0005-evidence-and-verification-model.md) | Accepted |

Supporting Phase 1 documents:

- [Threat Model](THREAT_MODEL.md) - assets, actors, trust boundaries, threat register and security gates.
- [Database Design](DATABASE_DESIGN.md) - entity model, ERD, indexes, invariants and migration policy.
- [API Documentation](API_DOCUMENTATION.md) - draft HTTP contract, errors, pagination, idempotency and SSE.

## 9. Open questions

Resolved in Phase 1:

- Sandbox runtime by deployment stage -> ADR-003 (Tier 0 Docker locally, Tier 1 gVisor for multi-tenant, Tier 2 microVM for hardened production).
- How to represent confidence honestly -> ADR-005 (evidence-based ordinal levels; model self-confidence is not displayed as calibrated).
- Dependency installation with native build steps -> ADR-003 (trusted fetcher + offline wheelhouse + builds inside the sandbox).
- Sandbox job idempotency across worker crashes -> ADR-002 + ADR-003 (deterministic `job_id` reserved before submit; runner-local job registry).
- Database enforcement of verdict rules -> ADR-005 section 8 (deferred constraint trigger plus append-only checks).
- Approval policy, snapshot-source rules, SSE event contract and retention defaults -> API Documentation sections 2.4-2.5 and 6; Database Design section 7.

Open until measured or implemented (not assumed):

- **Retrieval signals:** baseline is call-graph neighbourhood + failing test/traceback + git blame + lexical search. Embeddings are added only if benchmark top-1/top-3 localisation improves enough to justify the cost. Metrics: localisation accuracy, context tokens, latency.
- **Tier 1 validation:** gVisor must be installed and tested on a dedicated Linux runner host in Phase 12; WSL2 is not assumed to support it. No multi-tenant execution before that gate.
- **Local model selection:** candidate 3B-7B code models are compared on the benchmark for task success, schema validity and latency on the 4 GB GPU.
- **Git provider / pull-request export design:** required before any code leaves the platform; always after human approval (Phase 7+).
- **Dedicated reviewer role:** the `strict` approval policy covers separation of duties for now; revisit if enterprise tenants ask for more granular review rules.
- **Search technology:** PostgreSQL full-text search first; `pgvector` only if retrieval evaluations justify it.

## 11. Implementation phases

Phases 0-14 are implemented at MVP/demo level as of 2026-12-25. Per-phase status, evidence and limitations are tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). Tier 1 gVisor remains configuration-only and Tier 2 microVM isolation is not implemented.

| Area | Design source | Implementation phase |
|---|---|---|
| Repository skeleton, ADRs, threat model, ERD, API contract | This repository | Complete (Phase 1) |
| Validation spikes (Tree-sitter, Ruff SARIF, Ollama schema) | [Spikes](SPIKES.md) | Complete (Phase 1, throwaway code) |
| Dev environment, uv, Docker Compose (PostgreSQL, Valkey), CI | Architecture | Phase 2 |
| Core backend, auth, tenancy, run state machine, outbox | ADR-001, ADR-002, API, DB design | Phase 3 |
| Ingestion, indexing, repo map, context | Architecture | Phase 4 |
| Static analysis adapters and SARIF normalisation | Architecture, ADR-005 | Phase 5 |
| Root-cause workflow and Tier 0 sandbox runner | ADR-003, ADR-005 | Phase 6 |
| AI repair workflow and Model Gateway | ADR-004 | Phase 7 |
| Test generation and verification engine | ADR-005 | Phase 8 |
| Optimisation and benchmarking | ADR-005 | Phase 9 |
| Product security analysis features | Threat model, ADR-003 | Phase 10 |
| Dashboard | API Documentation | Phase 11 |
| Tier 1 (gVisor) / Tier 2 (microVM) hardening | ADR-003, Threat Model | Phase 12 |
| Observability, CI/CD, deployment | Architecture | Phase 13 |
| Performance and production readiness | All | Phase 14 |

## 10. Environment constraints

Development was validated on Windows with WSL2 Ubuntu 24.04 and Docker Engine inside WSL2. The benchmark machine had a 4 GB VRAM GPU, so local models must be small and quantised; external providers are optional and policy-controlled.