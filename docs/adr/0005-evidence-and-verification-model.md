# ADR-005: Evidence, findings and verification result model

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** Ram Charan
- **Related:** [ADR-002](0002-postgres-source-of-truth-and-outbox.md), [ADR-003](0003-sandbox-isolation-tiers.md), [ADR-004](0004-model-gateway-and-provider-abstraction.md), [Database Design](../DATABASE_DESIGN.md)

## Context

CodePilot AI's promise is that diagnoses and fixes are backed by evidence. That promise is only credible if the data model makes unsupported claims difficult or impossible.

Requirements:

- Deterministic tools, sandbox runs, benchmarks and AI outputs must share one versioned representation.
- Every finding, root cause and patch must cite machine-checkable evidence: tool output, code location, test result, reproduction log or benchmark sample.
- Verification verdicts must be computed from executed checks, never from model confidence.
- Partial verification (for example, a repository with no existing test suite) must be represented honestly.
- The dashboard, API, audit log and evaluation harness must read the same facts.
- Schemas will evolve; changes must be versioned and validated.

## Decision

### 1. Typed, versioned domain records

All AI outputs and analysis results are typed Pydantic models persisted in PostgreSQL, with large payloads stored as content-addressed artifacts. Each serialised record carries a `schema_version`. Additive changes are backward compatible; breaking changes introduce a new version and a migration.

Core records:

| Record | Purpose | Key fields |
|---|---|---|
| `Evidence` | Immutable, machine-checkable support for a claim | `id`, `run_id`, `kind`, `source_tool`, `tool_version`, `location`, `content_hash`, `artifact_id`, `excerpt`, `created_at` |
| `Finding` | A detected defect or risk | `id`, `fingerprint`, `category`, `severity`, `severity_basis`, `title`, `description`, `locations`, `evidence_ids`, `detector`, `status` |
| `RootCause` | Causal explanation linked to a finding | `finding_id`, `summary`, `causal_chain` (ordered steps, each citing evidence IDs), `affected_components`, `reproduction`, `confidence_level`, `confidence_basis`, `alternatives_considered` |
| `PatchProposal` | Minimal proposed change | `base_snapshot_id`, `diff` (unified diff artifact), `diff_hash`, `explanation`, `alternatives`, `risk_level`, `risk_reasons`, `status`, `model_call_id` |
| `VerificationRun` | One attempt to verify a patch | `patch_id`, `verdict`, `verdict_reason`, `environment`, `coverage_before`, `coverage_after`, timestamps |
| `VerificationCheck` | One executed check within a verification | `verification_id`, `level` (`L0`-`L5`), `name`, `status`, `command`, `exit_code`, `evidence_id`, `duration_ms` |
| `BenchmarkResult` | Before/after performance measurement | `verification_id`, `metric`, `baseline_samples`, `patched_samples`, `summary_statistics`, `effect`, `significant`, `artifact_id` |
| `Report` | Machine-readable summary of a run | counts, links to findings, root causes, patches, verification verdicts and benchmark results |

### 2. Evidence rules

- **Evidence is append-only and immutable.** It is created by a deterministic tool, the sandbox or the orchestrator - never invented by a model.
- **Locations are verifiable.** A code location records path, line range, symbol (if known) and content hash. Validators check that the path exists in the snapshot and that the hash matches.
- **AI outputs cite evidence IDs from the supplied context.** The orchestrator rejects unknown IDs and fabricated locations. If the model needs more evidence, it must request an allowlisted tool; the tool result becomes a new evidence record.
- **Tool outputs are preserved.** SARIF results, test logs, stack traces, exit codes and coverage reports are stored as artifacts with hashes; the database keeps metadata and references.
- **Excerpts are redacted.** Secrets never enter evidence excerpts, prompts or logs.

### 3. Findings

- **Category:** `syntax`, `type`, `logic`, `runtime`, `null_or_undefined`, `concurrency`, `memory`, `dependency`, `api_integration`, `database`, `security`, `performance`, `maintainability`, `other`.
- **Severity:** `critical`, `high`, `medium`, `low`, `info`. Deterministic tools supply their own severity; AI may propose an adjustment only with a recorded rationale and `severity_basis = ai_adjusted`. The original tool severity is retained.
- **Detector:** identifies tool and rule (e.g. `ruff: F821`) or the AI workflow and prompt version. Deterministic and AI findings are distinguishable.
- **Fingerprint:** stable hash used to deduplicate across tools and runs, derived from rule/tool identity, normalised location and message, or a reviewed semantic cluster for AI findings.
- **Status:** `open`, `confirmed`, `false_positive`, `fixed_in_sandbox`, `verified_fixed`, `wont_fix`. Only verification can set `verified_fixed`.

### 4. Root-cause confidence is evidence-based, not self-reported

Model self-confidence is stored separately as optional diagnostic data and is **never** shown as a calibrated probability.

| Level | Rule |
|---|---|
| `high` | Failure reproduced deterministically in the sandbox, the causal chain is supported by evidence, and at least one causal experiment confirms it (for example, the patch fixes the failure or an instrumented check toggles the behaviour), with no unexcluded alternative |
| `medium` | Failure reproduced and the evidence chain is consistent, but no causal experiment has confirmed the mechanism |
| `low` | No reproduction; the explanation is a static/model hypothesis only and is labelled as such |

An un-reproduced diagnosis is never presented as confirmed. `alternatives_considered` records hypotheses that were rejected and the evidence that rejected them.

### 5. Verification verdicts are computed by rules

Each verification check records a status: `passed`, `failed`, `skipped`, `not_applicable` or `error`. The verdict is computed by a deterministic function over the checks; no model may set or override it. The database enforces that a `verified` verdict has the required passed checks with evidence.

| Level | Check | Required for `verified`? |
|---|---|---|
| **L0** | Patch applies; syntax, compile, lint and type checks pass | Yes |
| **L1** | At least one fail-to-pass test: fails on the base snapshot and passes on the patched snapshot. May be an existing test or a generated reproduction test (recorded with its origin) | Yes |
| **L2** | Regression: every test that passed on the base snapshot still passes on the patched snapshot | Yes, and must be applicable (a real existing suite must run) |
| **L3** | Generated edge-case tests | Required to pass if generated; otherwise `not_applicable` |
| **L4** | Security re-scan and policy review (forbidden paths, disabled tests, CI changes, secret access) | Yes |
| **L5** | Benchmark before/after | Only for optimisation claims; handled as a separate benchmark result |

**Verdict definitions:**

| Verdict | Rule |
|---|---|
| `verified` | L0, L1, L2 and L4 are all `passed`; any L3 checks are `passed` or `not_applicable`. At least one executed fail-to-pass test exists. |
| `partial` | No executed check failed, at least one check passed, and L1 passed with a generated reproduction test, but L2 is `not_applicable` because the repository has no existing test suite. Reason must say `no_existing_regression_suite`. |
| `unverified` | No execution evidence exists for the patch, verification could not run, or L1 could not be established (for example, no existing failing test and no generated reproduction test). Reason is recorded. |
| `failed` | The patch could not be applied or built, or any applicable required check failed. The failing checks and evidence are attached. |
| `cancelled` | Verification was cancelled before a verdict was reached. |

If a test that failed after the patch passes on immediate re-runs, it is marked `flaky`; the test is excluded from the regression set only with an explicit flag and reason. If flakiness cannot be resolved, L2 cannot be `passed`, so the verdict cannot be `verified`.

A verification failure is evidence for the repair step. Repair retries are bounded; each attempt gets its own verification run. The latest verdict is displayed, and the history is preserved.

### 6. Benchmarks

- Warm-up runs are excluded; raw samples are stored as an artifact.
- Report sample count, median, spread (MAD/IQR), environment metadata (container image digest, CPU, Python version) and a bootstrap confidence interval for the speedup ratio.
- A speed-up claim requires that the confidence interval excludes 1.0 **and** the improvement exceeds a pre-registered practical threshold (provisionally 10%, to be recalibrated from measurements), **and** the patch's correctness verification is `verified` or the caveat is shown explicitly.
- Results are reported as `significant improvement`, `no significant difference` or `inconclusive`; "faster" is never claimed from a single run or a p-value alone.

### 7. Storage and lifecycle

- Metadata lives in PostgreSQL; logs, diffs, SARIF, coverage and raw samples live in object storage with SHA-256 hashes and tenant-scoped paths.
- Evidence, run events and audit events are append-only. Corrections are new records, not edits.
- Artifacts follow the tenant retention policy; verification and audit records retain their references even if large artifacts expire, with the expiry marked.

### 8. Enforcement in PostgreSQL

The verdict rules are enforced in two layers so that a software bug cannot silently produce an unsupported `verified` label:

1. **Application service.** `compute_verdict(checks)` is the only producer of a verdict. It writes the `verifications` row, all `verification_checks` rows and the final verdict in one transaction and sets `finished_at` at the end. Verifications are append-only: a new attempt creates a new row. Checks are insert-only while the parent verification is unfinished; triggers reject `UPDATE`/`DELETE` on checks and reject inserts after `finished_at` is set.
2. **Deferred constraint trigger (`verifications_verdict_guard`).** An `AFTER INSERT OR UPDATE` constraint trigger on `verifications`, declared `DEFERRABLE INITIALLY DEFERRED`, runs at `COMMIT` and inspects the verification's checks:

| Verdict | Condition checked at commit |
|---|---|
| `verified` | At least one `passed` check with a non-null `evidence_id` exists at **each** of L0, L1, L2 and L4; no check has status `failed`; L2 is `passed` (not `not_applicable`); every L3 check is `passed` or `not_applicable` |
| `partial` | L0, L1 and L4 each have a `passed` check with evidence; L2 has a `not_applicable` check with `details->>'reason' = 'no_existing_regression_suite'`; no check has status `failed`; `verdict_reason = 'no_existing_regression_suite'`; the L1 evidence comes from a check marked `details->>'origin' = 'generated'` |
| `failed` | At least one check has status `failed`; a patch that does not apply is recorded as a failed L0 check with evidence |
| `unverified`, `cancelled` | No passed-set requirement; the reason is recorded |

A violation raises an exception and rolls back the transaction, so an invalid verdict can never be committed. The trigger is a backstop, not the source of business logic: the service still computes the verdict and the human-readable reason. Trigger logic and ADR-005 must change together.

**Trade-off:** constraint triggers add write-path complexity and must be tested thoroughly. A table-driven integration suite will attempt raw SQL inserts for every verdict/check combination and assert that invalid states fail. If the trigger becomes too complex to maintain, the alternative is a stored procedure that owns verification insertion and verdict computation; that would supersede this part of the ADR. The database design records the same rules in `DATABASE_DESIGN.md`.

## Alternatives considered

| Alternative | Why it was rejected |
|---|---|
| **Free-text model output with a self-reported confidence score** | Unvalidated, uncalibrated, impossible to audit and easy to mislead users. |
| **One JSONB blob per run** | Easy to write, impossible to query, enforce invariants or attach evidence to individual claims. |
| **SARIF as the only result format** | Excellent for static-analysis findings, but does not model root causes, patches, verification checks or benchmarks. We use SARIF as an input adapter, not the domain model. |
| **Let the AI set the verification verdict** | Directly violates the product's core promise. The model may interpret failures for the repair loop, but only executed checks determine the label. |
| **Binary pass/fail verification** | Hides important cases such as "no existing tests". A partial verdict is more honest and more useful. |
| **Storing every payload in PostgreSQL** | Bloats the database and backups. Content-addressed artifacts with hashed references are cheaper and easier to retain or expire. |

## Consequences

### Positive

- Every displayed claim can be expanded to evidence.
- Verification labels are reproducible, testable and enforceable by database constraints.
- Honest partial/unverified outcomes are first-class rather than hidden.
- Benchmark claims have a fixed, auditable methodology.
- The evaluation harness can consume the same records the product produces.

### Negative

- More tables, validators and contract tests than an unstructured design.
- Strict verdict rules mean fewer "verified" patches on repositories with weak test suites - an intended trade-off.
- Schema evolution requires discipline and migrations.
- Artifact retention and redaction add operational work.

### Mitigations

- Share Pydantic models between API, workers and tests; export JSON Schema for contract checks.
- Add database constraints and service-level guards so `verified` without required evidence fails tests.
- Version every schema and record the version in API responses.
- Seed a contract test suite in Phase 3 and extend it with every new record type.

## Validation

- **Schema tests:** serialisation round-trips, unknown evidence IDs rejected, fabricated paths rejected, enum validation.
- **Verdict tests:** table-driven cases for every combination of L0-L4 outcomes, including no-test repositories, flaky tests, patch-apply failure and cancellation; property test that `verified` always implies passed L0/L1/L2/L4 with evidence.
- **Benchmark tests:** fixed sample distributions produce expected significance classifications; single-run results are never significant.
- **Phase 8 evaluation:** verified-patch rate, regression rate and partial/unverified counts are computed directly from these records on benchmark v0.

## References

- SARIF 2.1.0 specification - https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html
- JSON Schema - https://json-schema.org/
- Pydantic documentation - https://docs.pydantic.dev/
- NIST SP 800-218, *Secure Software Development Framework*