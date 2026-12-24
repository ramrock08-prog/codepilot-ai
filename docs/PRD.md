# CodePilot AI Product Requirements Document (PRD)

- **Status:** Draft v0 (Phase 0) - approved scope pending owner review
- **Date:** 2026-12-18
- **Owner:** Ram Charan
- **Related:** [Competitive Analysis](COMPETITIVE_ANALYSIS.md), [Architecture](ARCHITECTURE.md), [Threat Model](THREAT_MODEL.md), [API Documentation](API_DOCUMENTATION.md), [Benchmark v0](../benchmark/v0/quixbugs/README.md)

## 1. Summary

CodePilot AI is a verification-first debugging, repair and optimisation platform for software repositories. It investigates a defect, explains the root cause with evidence, proposes a minimal patch, and labels the patch only after executing builds, tests, security checks and (when claimed) benchmarks in an isolated sandbox. A human approves every change before it leaves the platform.

The first release targets Python repositories using pytest and standard packaging metadata. It is model-independent and local-first: it runs with open-weight models on the operator's machine and never sends code to an external model provider unless the tenant explicitly allows it.

## 2. Problem and evidence

Developers spend significant time reproducing, localising, understanding and proving fixes. AI coding agents have made patch generation fast, but a plausible patch is not a verified fix. Teams need to know:

- Was the failure actually reproduced?
- Does the patch address the cause rather than the symptom?
- Do previously passing tests still pass?
- Did the patch introduce a security or policy violation?
- If the patch claims a speed-up, is there measurement evidence?
- Can the conclusion be audited after the fact?

**Evidence status:** these are working hypotheses from product analysis, not yet validated with user interviews or a controlled study. Phase 0 research (competitive analysis and this PRD) and the benchmark will test the assumptions. Do not present them as market facts.

## 3. Target users and personas

| Persona | Situation | Primary need | v1 priority |
|---|---|---|---|
| Student / indie developer | Learns by building; lacks senior review | Clear explanations, reproducible tests, honest guidance | Primary (single-user self-hosted) |
| Small product team (2-20 developers) | No dedicated QA/security; review is a bottleneck | Fast first-pass debugging and verified patch candidates | Primary |
| Open-source maintainer | Unpaid triage and reproduction load | Reproductions and candidate fixes with tests | Secondary |
| Enterprise platform team | Regulated code, audit requirements, private models | Self-hosted deployment, policy controls, audit trail, SSO | Later (design-ready from day one) |

## 4. Goals and non-goals

### Goals (v1)

- Understand Python repositories beyond a single file: symbols, imports, tests, call relationships and configuration.
- Detect defects using deterministic tools first and AI where reasoning helps.
- Produce evidence-backed root-cause explanations with honest confidence.
- Propose minimal, reviewable patches and verify them by execution.
- Measure optimisation claims with a reproducible benchmark.
- Integrate security analysis with verified remediation.
- Keep AI optional, local-first, budgeted and auditable.
- Provide a usable dashboard and versioned API.

### Non-goals (v1)

- Languages other than Python (interfaces are designed for adapters).
- Automatic merges or pushes without human approval.
- Multi-repository analysis or organisation-wide refactors.
- Model training or fine-tuning.
- A full replacement for CI, code review or project management.
- Multi-tenant public SaaS launch (design supports it; public execution requires Tier 1 sandbox validation).
- Billing, SSO/SCIM and enterprise administration UI.

## 5. Product principles

1. **Evidence over assertion.** Every finding, cause and verdict cites machine-checkable evidence.
2. **Deterministic-first.** Compilers, analysers, tests, profilers and scanners decide facts; AI explains and proposes.
3. **Verification before the label.** No model may set a verdict. "Verified" is computed from executed checks.
4. **Honest partial results.** A repository without an existing test suite caps at `partial`; failure and unverified outcomes are shown plainly.
5. **Human approval.** Nothing leaves the platform automatically.
6. **Local-first privacy.** External model providers are opt-in per tenant.
7. **Boring, scalable foundations.** PostgreSQL, outbox, idempotent workers and a hard sandbox boundary.

## 6. Core user journeys

### J1 - Understand a repository and see findings
1. User creates a project and registers a repository source.
2. User creates a snapshot (pinned commit/content).
3. A run indexes the repository and executes static analysis.
4. Dashboard shows findings ranked by severity, each linked to evidence and code location.

### J2 - Fix a known failing test
1. User creates a `repair` or `full` run with a failing test and optional issue description.
2. The system reproduces the failure in the sandbox, investigates hypotheses and produces a root cause with evidence.
3. It proposes a minimal patch and optionally alternative patches.
4. Verification runs L0-L4; the run pauses in `awaiting_approval`.
5. Reviewer inspects evidence, diff and verification matrix, then approves or rejects.
6. On approval, the platform exports the patch/branch (PR export is a later-phase feature; no auto-merge).

### J3 - Repository has no tests
1. The system can generate a reproduction test that fails on the base snapshot.
2. With the patch, L0, L1 (generated), and L4 pass, but L2 is `not_applicable`.
3. Verdict is `partial` with reason `no_existing_regression_suite`; the dashboard explains the limitation.

### J4 - Optimisation request
1. User requests optimisation for a hot path or function.
2. System profiles/benchmarks the baseline, proposes a change, and re-runs correctness verification.
3. Benchmark reports median, spread, sample count and confidence interval; a speed-up is claimed only if statistically significant, above the pre-registered threshold, and correctness-verified.

### J5 - Security finding
1. Security scanners (Bandit, Semgrep, pip-audit) produce findings.
2. AI triage explains the risk with code evidence.
3. A remediation patch is proposed and verified through the same pipeline, including a security re-scan.

## 7. Functional requirements

Priorities: **M** = must for v1, **S** = should, **C** = could, **W** = will not (v1).

| ID | Requirement | Priority | Notes |
|---|---|---|---|
| FR-01 | Email/password auth with Argon2id, session cookie + CSRF, hashed API tokens, org membership and roles (owner/admin/member/viewer) | M | OIDC/SSO later |
| FR-02 | Projects, repositories and immutable snapshots from allowed sources (local path in self-hosted single-tenant mode, HTTPS git, archive later) | M | Local path disabled by default in multi-tenant |
| FR-03 | Secret scanning/redaction before content is stored in prompts or external logs | M | Canary-secret tests |
| FR-04 | Incremental Python indexing: files, Tree-sitter syntax, symbols, imports, call-edge hints, repo map | M | Content-hash incremental; semantic layer with `ast`/Pyright |
| FR-05 | Static analysis adapters (Ruff first; Pyright/mypy, Bandit, Semgrep, pip-audit next) with SARIF normalisation | M | Exit codes 0/1/2 handled; paths normalised |
| FR-06 | Findings: category, severity + basis, detector, location, fingerprint dedupe, status | M | AI may adjust severity only with recorded rationale |
| FR-07 | Evidence records: immutable, content-hashed, location-validated, linked to artifacts | M | AI citations validated against evidence IDs |
| FR-08 | Root-cause analysis: hypotheses, reproduction in sandbox, causal chain, affected components, evidence-based confidence (high/medium/low), alternatives considered | M | No reproduction => low confidence |
| FR-09 | Minimal patch proposals: unified diff artifact, explanation, alternatives, risk level + reasons, linked to finding/root cause | M | Diff size limits; protected-path policy |
| FR-10 | Test generation: reproduction tests (fail on base, pass on patch) and optional edge-case tests | M (repro) / S (edge) | Generated tests labelled by origin |
| FR-11 | Verification engine with L0-L5 checks, flaky-test handling, coverage delta, deterministic verdicts (`verified`, `partial`, `unverified`, `failed`, `cancelled`) | M | DB guard + tests; no model-set verdicts |
| FR-12 | Human approval flow with risk-based policy, separation of duties (`strict` option), append-only decisions | M | Approval endpoints idempotent |
| FR-13 | Sandbox runner with Tier 0 hardening locally; hostile fixture suite | M | Tier 1 gVisor gate before multi-tenant |
| FR-14 | Model Gateway: local Ollama adapter, structured outputs, schema validation/repair, fallback, budgets, tenant-scoped cache, `local_only` default | M | External providers opt-in |
| FR-15 | Benchmarking engine: warmups, repeated samples, summary statistics, bootstrap CI, correctness gate, raw sample artifacts | S | Required before any speed claim |
| FR-16 | Security analysis features: OWASP-oriented Semgrep rules, Bandit, pip-audit, secret scanning, triage and remediation verification | S | Evaluation on labelled corpus |
| FR-17 | Dashboard: project/run list, run detail, evidence explorer, diff viewer, verification matrix, benchmark charts, approvals, SSE live updates | M | Minimal usable version in Phase 11 |
| FR-18 | Machine-readable report per run; append-only audit events; org-scoped audit query | M / S | Audit export later |
| FR-19 | Run state machine with outbox, leases, idempotency, cancellation, budgets, bounded repair retries | M | No external side effects in retries |
| FR-20 | Evaluation harness that runs the benchmark and reports all metrics honestly with n and dataset version | M | Benchmark v0 + manifest |
| FR-21 | OpenAPI docs and generated JSON Schema for domain records | S | Operator docs |
| FR-22 | Deployment via Docker Compose for single-host self-hosting | S | Later Phase 13 |
| FR-23 | Optimisation proposals for time/space/database/network hot paths with profiler evidence | S | No unmeasured claims |
| FR-24 | Multi-language support | W | Adapter interfaces only |
| FR-25 | Automatic push/merge, PR creation without approval | W | Explicitly forbidden |

## 8. Non-functional requirements

### Security and privacy

- NFR-SEC-01: Never execute repository code outside the sandbox runner. API/worker never run untrusted code.
- NFR-SEC-02: Sandbox has no database or model credentials, network disabled by default, resource limits enforced.
- NFR-SEC-03: `local_only` is the default AI policy; external providers require explicit owner/admin allowlist and audit.
- NFR-SEC-04: No plaintext secrets in database, logs, prompts or artifacts; API tokens hashed.
- NFR-SEC-05: Tenant-scoped queries and composite foreign keys; cross-tenant access returns 404; authorisation tests on every new endpoint.
- NFR-SEC-06: Threat-model controls verified at their phase gates (see `THREAT_MODEL.md`).

### Reliability

- NFR-REL-01: A worker crash or duplicate queue message must not corrupt run state or create duplicate logical results.
- NFR-REL-02: Every run reaches a defined state; bounded retries and budgets prevent infinite loops.
- NFR-REL-03: Verdicts must be reproducible from stored evidence and checks.

### Performance (provisional targets, to be measured)

- NFR-PERF-01: Index a 50k-LOC Python repository in under 60 s on the developer machine; incremental re-index under 10 s for a small change.
- NFR-PERF-02: Read API p95 under 300 ms at expected early load (excluding streaming).
- NFR-PERF-03: Analysis throughput and latency reported per stage; no unmeasured claims.
- NFR-PERF-04: A typical small-repo run stays within the configured model and wall-time budgets.

### Maintainability and quality

- NFR-QUAL-01: Core domain test coverage at least 80%; integration tests use real PostgreSQL and Valkey, not mocks for the queue.
- NFR-QUAL-02: Typed Python (mypy/pyright), Ruff lint/format, migrations reviewed, docs updated with behaviour changes.
- NFR-QUAL-03: ADRs for reversible-cost decisions; every phase reviewed for weaknesses.

### Cost and portability

- NFR-COST-01: Local development and single-user self-hosting run at zero software licensing cost, with all large data on F:.
- NFR-COST-02: Every model call records token and cost telemetry; per-run budgets are enforced.
- NFR-PORT-01: Linux containers via Docker Compose; no dependency on a specific hosted model provider.

### Usability and accessibility

- NFR-UX-01: A reviewer can expand any claim to its evidence in at most two clicks.
- NFR-UX-02: Verdict labels and reasons are shown without jargon; partial/unverified states are visually distinct.
- NFR-UX-03: Keyboard navigation and readable contrast on primary flows (baseline accessibility check in Phase 11).

## 9. Success metrics

| Area | Metric | Target |
|---|---|---|
| Detection | Precision / recall on benchmark v0 | Baseline first; targets locked after Phase 5 |
| Localisation | Top-1 / top-3 file or function accuracy | Top-1 >= 60%, top-3 >= 80% (provisional) |
| Root cause | Correctness against grading rubric | >= 70% on graded subset (provisional) |
| Repair | Verified patch rate on benchmark v0 | Beat the defined LLM-only baseline; measured with n |
| Safety | Regression rate among verified patches | <= 5% |
| Integrity | Verified verdicts without executed evidence | 0 |
| Optimisation | Speed claims without benchmark + passing tests | 0 |
| Security | Sandbox escapes / secret leaks in hostile suite | 0 |
| Reliability | Run success rate; read API p95 | >= 95% (supported repos); < 300 ms |
| Cost | Cost per analysis (tokens, CPU-s, USD) | Tracked from day one; dev cost ~ $0 |
| Usability | Time to first verified fix on demo repo | Measured, target set after Phase 8 |

Rules of evidence: every report includes dataset version, n, model/prompt version, commit SHA and date. Failed runs are included. No fabricated numbers.

## 10. Release plan and acceptance

**MVP (internal, after Phases 0-8):** ingest a Python repo, index, detect, reproduce, RCA, propose patch, verify, approve in API/dashboard, show honest report.

**v0.1 (after Phase 12/13/14 gates):**
- Benchmark v0 report committed with actual metrics and limitations.
- Hostile sandbox suite passes at the chosen tier.
- Threat-model phase gates met.
- Required docs (README, ARCHITECTURE, API, DB, SECURITY/THREAT_MODEL, TESTING, PERFORMANCE, ADRs) current.
- No open critical security findings; backup restore verified.

## 11. Assumptions, dependencies and risks

| Assumption / risk | Impact if wrong | Mitigation |
|---|---|---|
| Users value independent verification over fast generation | Product thesis fails | Interview users; benchmark head-to-head vs baseline; position as verification layer |
| Small local models are adequate for bounded tasks | Repair quality poor on 4 GB GPU | Eval-driven model selection; optional consented external providers |
| Benchmark v0 (QuixBugs + curated repo tasks) represents enough of the problem | Misleading metrics | Label limitations; add real-world repo tasks (BugsInPy/SWE-bench subset) in v1 |
| Typical Python projects can be reproduced with lockfiles | Many runs unverified | Capability report; clear unsupported-environment errors |
| gVisor/microVM is affordable for multi-tenant | Public execution delayed or costly | Stay single-tenant/self-hosted until Tier 1 validates; managed microVM only if budget allows |
| Human approval does not become a bottleneck | Low adoption | Risk-based defaults; clear evidence to speed review |

## 12. Out of scope for v1

Multi-language support, organisation-wide multi-repo analysis, automatic merges, billing, SSO/SCIM, mobile app, plugin marketplace, model training, IDE extension (API/dashboard first), public cloud hosting SLA.

## 13. Open questions

- Which user segment to interview first for the strongest verification pain (indie vs small team)?
- Is "verified patch rate" or "time to verified fix" the primary north-star metric?
- What risk threshold and approval roles will small teams actually accept?
- How much repo-level realism is required in benchmark v0 before results are credible?
- Which external model provider, if any, should be the first opt-in adapter after local Ollama?

## 14. Change log

- 2026-12-18: Draft v0 created from the Phase 1 architecture and market scan. Phase 0 benchmark v0 referenced; competitive claims in `COMPETITIVE_ANALYSIS.md`.