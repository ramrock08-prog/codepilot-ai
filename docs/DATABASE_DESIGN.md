# CodePilot AI Database Design

- **Status:** Draft (Phase 1) - logical model; migrations begin in Phase 3
- **Database:** PostgreSQL 16/17
- **Related:** [ADR-002](adr/0002-postgres-source-of-truth-and-outbox.md), [ADR-005](adr/0005-evidence-and-verification-model.md)

## 1. Conventions

| Rule | Decision |
|---|---|
| Naming | `snake_case`, plural table names, singular column names |
| Primary keys | UUID (`gen_random_uuid()` initially; time-ordered UUIDv7/ULID can replace later without semantic change) |
| Timestamps | `timestamptz`, stored in UTC, `created_at` default `now()`; `updated_at` only where rows are mutable |
| Flexible payloads | `jsonb` for configuration, evidence locations, check details, statistics; validated by application schemas |
| Enumerations | Text columns with `CHECK` constraints owned by the domain layer (easier to evolve than native enum types) |
| Tenancy | `org_id uuid NOT NULL` on **every** tenant-owned table, even when derivable through a parent |
| Money/cost | `numeric(12,6)` for estimated model cost in USD |
| Deletion | Soft delete (`deleted_at`) for user-facing containers; append-only records are retained or purged by policy |
| Migrations | Alembic, single head, reviewed, forward-only in production, expand/contract for breaking changes |

**Tenant integrity pattern:** parent tables expose a unique constraint on `(id, org_id)`. Child tables use composite foreign keys `(parent_id, org_id) -> parent(id, org_id)` so a row can never reference a parent belonging to another tenant. This is defence in depth on top of service-layer authorisation and, later, row-level security.

## 2. Entity-relationship diagram

Relationship overview (Mermaid renders on GitHub and in VS Code with a Mermaid extension):

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ MEMBERSHIPS : has
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ API_TOKENS : issues
    ORGANIZATIONS ||--o{ PROJECTS : owns
    PROJECTS ||--o{ REPOSITORIES : contains
    REPOSITORIES ||--o{ SNAPSHOTS : pins
    SNAPSHOTS ||--o{ FILES : contains
    SNAPSHOTS ||--o{ SYMBOLS : contains
    SYMBOLS ||--o{ SYMBOL_EDGES : from
    SNAPSHOTS ||--o{ RUNS : analysed_in
    RUNS ||--o{ RUN_STEPS : executes
    RUNS ||--o{ RUN_EVENTS : records
    RUNS ||--o{ FINDINGS : produces
    FINDINGS ||--o{ EVIDENCE : supported_by
    FINDINGS ||--o{ ROOT_CAUSES : explained_by
    RUNS ||--o{ PATCHES : proposes
    PATCHES ||--o{ VERIFICATIONS : checked_by
    VERIFICATIONS ||--o{ VERIFICATION_CHECKS : contains
    VERIFICATIONS ||--o{ BENCHMARK_RUNS : measures
    PATCHES ||--o{ APPROVALS : requires
    RUNS ||--o{ MODEL_CALLS : invokes
    ORGANIZATIONS ||--o{ ARTIFACTS : stores
    ORGANIZATIONS ||--o{ AUDIT_EVENTS : audits
    ORGANIZATIONS ||--o{ OUTBOX_MESSAGES : dispatches
```

`OUTBOX_MESSAGES` and `IDEMPOTENCY_KEYS` are infrastructure tables with no drawn relationships.

## 3. Tables

Every table below has `id uuid PRIMARY KEY` and `org_id uuid NOT NULL REFERENCES organizations(id)` unless stated otherwise. `created_at`/`updated_at` are omitted from the column lists when obvious.

### 3.1 Identity and tenancy

**`organizations`** - tenant root; `id` is the organisation ID.

| Column | Type | Notes |
|---|---|---|
| `name` | text | Display name |
| `slug` | text | Unique, URL-safe |
| `settings` | jsonb | AI provider policy, retention overrides, feature flags |
| `created_at`, `updated_at` | timestamptz | |

**`users`** - global identities; no `org_id` (membership links them to tenants).

| Column | Type | Notes |
|---|---|---|
| `email` | citext | Unique, lower-cased |
| `password_hash` | text | Argon2id; null for future SSO-only users |
| `display_name` | text | |
| `is_active` | boolean | |
| `created_at`, `updated_at` | timestamptz | |

**`memberships`** - `(org_id, user_id)` unique.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `user_id` | uuid | FKs |
| `role` | text | `owner`, `admin`, `member`, `viewer` |
| `created_at` | timestamptz | |

**`api_tokens`** - personal access tokens for CLI/automation.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `user_id` | uuid | Owner of the token |
| `name` | text | Human label |
| `token_prefix` | text | Unique lookup prefix; safe to display |
| `token_hash` | text | Hash of the secret; plaintext shown once |
| `scopes` | text[] | e.g. `read`, `runs:write`, `approvals:write` |
| `expires_at`, `last_used_at`, `revoked_at` | timestamptz | Nullable |
| `created_at` | timestamptz | |

### 3.2 Projects, repositories and index

**`projects`** - `(org_id, slug)` unique; `deleted_at` for soft delete.

| Column | Type | Notes |
|---|---|---|
| `org_id` | uuid | |
| `name`, `slug`, `description` | text | |
| `settings` | jsonb | Verification defaults, protected paths, budgets |
| `created_by` | uuid | FK `users(id)` |
| `deleted_at` | timestamptz | Nullable |

**`repositories`** - `(project_id, name)` unique; `deleted_at` for soft delete.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `project_id` | uuid | |
| `name` | text | |
| `source_type` | text | `local_path`, `archive`, `git_url` |
| `source_url` | text | Nullable; never contains credentials |
| `default_branch` | text | Nullable |
| `created_at`, `updated_at`, `deleted_at` | timestamptz | |

**`snapshots`** - immutable pinned state of a repository.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `repository_id` | uuid | |
| `commit_sha` | text | Nullable for archives |
| `content_hash` | text | Hash of the normalised archive/tree |
| `archive_artifact_id` | uuid | FK `artifacts(id)` |
| `size_bytes`, `file_count` | bigint / integer | Quotas checked at ingest |
| `status` | text | `pending`, `ready`, `failed` |
| `error_message` | text | Nullable |
| `metadata` | jsonb | Detected languages, manifests, tool versions |
| `created_at` | timestamptz | No `updated_at`: once `ready`, the snapshot content never changes |

**`files`** - `(snapshot_id, path)` unique.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `snapshot_id` | uuid | |
| `path` | text | Normalised POSIX relative path; validated |
| `blob_hash` | text | SHA-256 of content |
| `language` | text | Nullable |
| `size_bytes`, `line_count` | integer | |
| `is_binary` | boolean | |

**`symbols`** - syntax/index symbols for a snapshot (rebuildable from the snapshot).

| Column | Type | Notes |
|---|---|---|
| `org_id`, `snapshot_id`, `file_id` | uuid | |
| `parent_symbol_id` | uuid | Nullable, self-referencing |
| `kind` | text | `module`, `class`, `function`, `method`, `variable`, `other` |
| `name`, `qualified_name` | text | `qualified_name` indexed |
| `start_line`, `end_line`, `start_col`, `end_col` | integer | |
| `signature` | text | Nullable |

**`symbol_edges`** - best-effort relationships; `confidence` distinguishes exact from inferred.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `snapshot_id` | uuid | |
| `from_symbol_id` | uuid | FK `symbols(id)` |
| `to_symbol_id` | uuid | Nullable |
| `to_ref` | text | Nullable unresolved reference (e.g. external import) |
| `file_id`, `line` | uuid / integer | Where the relationship occurs |
| `kind` | text | `imports`, `calls`, `inherits`, `contains`, `references` |
| `confidence` | text | `exact`, `inferred` |

Check constraint: at least one of `to_symbol_id` or `to_ref` is present.

**`artifacts`** - metadata for content-addressed files in object storage.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id` | uuid | `run_id` nullable |
| `kind` | text | `snapshot_archive`, `log`, `diff`, `sarif`, `coverage`, `benchmark_samples`, `model_response`, `report`, `other` |
| `storage_uri` | text | Tenant-prefixed object key, never a public URL |
| `content_hash` | text | SHA-256 |
| `size_bytes` | bigint | |
| `content_type` | text | |
| `retention_until` | timestamptz | Nullable |
| `created_at` | timestamptz | |

### 3.3 Runs and workflow

**`runs`** - canonical state machine (ADR-002).

| Column | Type | Notes |
|---|---|---|
| `org_id`, `project_id`, `snapshot_id` | uuid | |
| `kind` | text | `analyze`, `repair`, `optimize`, `security`, `full` |
| `status` | text | `queued`, `running`, `awaiting_approval`, `succeeded`, `failed`, `cancelled` |
| `current_stage` | text | `ingest`, `index`, `analyze`, `triage`, `root_cause`, `repair`, `verify`, `review`, `benchmark`, `report`, `done` |
| `version` | integer | Optimistic concurrency; incremented per transition |
| `config` | jsonb | Run options (verification flags, budgets) |
| `repair_attempts`, `max_repair_attempts` | integer | Bounded loop |
| `lease_owner` | text | Nullable worker ID |
| `lease_expires_at` | timestamptz | Nullable |
| `cancel_requested_at` | timestamptz | Nullable |
| `error_code`, `error_message` | text | Nullable |
| `created_by` | uuid | FK `users(id)` or null for system |
| `created_at`, `started_at`, `finished_at` | timestamptz | |

**`run_steps`** - one attempt of one stage; unique `(run_id, stage, attempt)` and unique `idempotency_key`.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id` | uuid | |
| `stage` | text | Same domain as `runs.current_stage` |
| `attempt` | integer | Starts at 1 |
| `status` | text | `pending`, `running`, `succeeded`, `failed`, `skipped`, `cancelled` |
| `idempotency_key` | text | Unique, deterministic |
| `input_hash` | text | Hash of step inputs for caching/dedupe |
| `external_ref` | text | Sandbox job ID or provider request reference |
| `error_class`, `error_code`, `error_message` | text | Nullable |
| `output_summary` | jsonb | Nullable; large payloads live in artifacts |
| `started_at`, `finished_at` | timestamptz | Nullable |

**`run_events`** - append-only event log; unique `(run_id, seq)`.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id` | uuid | |
| `seq` | bigint | Monotonic per run |
| `event_type` | text | e.g. `run.queued`, `stage.started`, `stage.finished`, `finding.created`, `patch.proposed`, `verification.finished`, `run.awaiting_approval` |
| `payload` | jsonb | Event-specific data |
| `actor_type` | text | `system`, `user` |
| `actor_user_id` | uuid | Nullable |
| `created_at` | timestamptz | |

**`outbox_messages`** - transactional outbox.

| Column | Type | Notes |
|---|---|---|
| `org_id` | uuid | |
| `aggregate_type`, `aggregate_id` | text / uuid | Usually `run` and the run ID |
| `event_type` | text | e.g. `run.advance` |
| `payload` | jsonb | Run ID, stage, expected version |
| `available_at` | timestamptz | Backoff scheduling |
| `dispatched_at` | timestamptz | Null until published |
| `attempts` | integer | Dispatch attempts |
| `last_error` | text | Nullable |
| `created_at` | timestamptz | |

**`idempotency_keys`** - API request deduplication; unique `(org_id, scope, key)`.

| Column | Type | Notes |
|---|---|---|
| `org_id` | uuid | |
| `scope` | text | e.g. `POST /runs`, `POST /patches/{id}/approvals` |
| `key` | text | Client-provided key |
| `request_hash` | text | Detects same key with different body |
| `response_status` | integer | |
| `response_body` | jsonb | Replayed response |
| `expires_at` | timestamptz | |
| `created_at` | timestamptz | |

### 3.4 Analysis results

**`findings`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `snapshot_id` | uuid | |
| `fingerprint` | text | Stable dedupe hash |
| `category` | text | See ADR-005 |
| `severity` | text | `critical`, `high`, `medium`, `low`, `info` |
| `severity_basis` | text | `tool`, `rubric`, `ai_adjusted` |
| `title`, `description` | text | |
| `detector_type` | text | `deterministic`, `ai`, `hybrid` |
| `detector_name`, `rule_id` | text | e.g. `ruff`, `F821` |
| `path`, `start_line`, `end_line` | text / integer | Primary location |
| `symbol_id` | uuid | Nullable |
| `status` | text | `open`, `confirmed`, `false_positive`, `fixed_in_sandbox`, `verified_fixed`, `wont_fix` |
| `created_at`, `updated_at` | timestamptz | |

**`evidence`** - append-only.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id` | uuid | |
| `finding_id` | uuid | Nullable |
| `kind` | text | `tool_output`, `code_span`, `stack_trace`, `test_result`, `command_result`, `coverage`, `benchmark`, `reproduction`, `policy_check` |
| `source_tool`, `tool_version` | text | Nullable for system evidence |
| `location` | jsonb | Path, line range, symbol, content hash |
| `content_hash` | text | Hash of referenced artifact or excerpt |
| `artifact_id` | uuid | Nullable |
| `excerpt` | text | Redacted, bounded |
| `created_at` | timestamptz | |

**`root_causes`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `finding_id` | uuid | |
| `summary` | text | What, where and why |
| `causal_chain` | jsonb | Ordered steps, each with evidence IDs; validated by application |
| `affected_components` | jsonb | Files, symbols, modules, endpoints |
| `reproduction` | jsonb | Sandbox job ID, command, exit code, before/after results |
| `confidence_level` | text | `high`, `medium`, `low` (derived by rules, ADR-005) |
| `confidence_basis` | text | Why that level was assigned |
| `alternatives_considered` | jsonb | Rejected hypotheses and rejecting evidence |
| `model_self_confidence` | numeric | Nullable diagnostic only; never displayed as calibrated |
| `status` | text | `hypothesis`, `supported`, `confirmed`, `refuted` |
| `created_at` | timestamptz | |

**`patches`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `root_cause_id` | uuid | `root_cause_id` nullable |
| `base_snapshot_id` | uuid | |
| `diff_artifact_id` | uuid | Unified diff in object storage |
| `diff_hash` | text | |
| `diff_stat` | jsonb | Files/lines added/removed |
| `explanation` | text | Per-file/hunk rationale |
| `alternatives` | jsonb | Alternative approaches considered |
| `risk_level`, `risk_reasons` | text / jsonb | `low`, `medium`, `high`, `critical` |
| `status` | text | `proposed`, `in_sandbox`, `verified`, `partial`, `failed`, `rejected`, `superseded` |
| `model_call_id` | uuid | Nullable |
| `created_at`, `updated_at`, `decided_at` | timestamptz | |

**`verifications`** - unique `(patch_id, attempt)`.

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `patch_id` | uuid | |
| `attempt` | integer | |
| `verdict` | text | `verified`, `partial`, `unverified`, `failed`, `cancelled` |
| `verdict_reason` | text | Machine-readable reason code plus explanation |
| `environment` | jsonb | Image digest, runtime tier, Python version, runner version |
| `coverage_before`, `coverage_after` | numeric | Nullable percentages |
| `started_at`, `finished_at`, `created_at` | timestamptz | |

**`verification_checks`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `verification_id` | uuid | |
| `level` | text | `L0`-`L5` |
| `name` | text | e.g. `pytest tests/test_parser.py`, `ruff check`, `semgrep` |
| `status` | text | `passed`, `failed`, `skipped`, `not_applicable`, `error` |
| `command` | text | Nullable (for non-command checks) |
| `exit_code` | integer | Nullable |
| `evidence_id` | uuid | Required for `passed` and `failed` |
| `duration_ms` | integer | |
| `details` | jsonb | Flaky flag, excluded tests, reasons |
| `created_at` | timestamptz | |

**`benchmark_runs`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `verification_id`, `patch_id` | uuid | |
| `metric` | text | e.g. `wall_time_ms` |
| `baseline_stats`, `patched_stats` | jsonb | n, median, MAD/IQR, raw sample reference |
| `speedup_ratio`, `ci_low`, `ci_high` | numeric | Bootstrap confidence interval |
| `practical_threshold` | numeric | Pre-registered threshold |
| `significant` | boolean | |
| `result` | text | `significant_improvement`, `no_significant_difference`, `inconclusive` |
| `environment` | jsonb | |
| `raw_artifact_id` | uuid | Raw samples |
| `created_at` | timestamptz | |

**`approvals`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `patch_id` | uuid | |
| `requested_by` | uuid | Nullable for system-created requests |
| `decided_by` | uuid | Nullable until decided |
| `decision` | text | `approved`, `rejected`, `changes_requested` |
| `comment` | text | |
| `risk_level_at_decision` | text | `low`, `medium`, `high`, `critical` as evaluated when the decision was made |
| `policy` | text | `standard` or `strict` |
| `self_approved` | boolean | True when the run creator approved a high/critical-risk patch; always audited |
| `idempotency_key` | text | Unique per org |
| `created_at`, `decided_at` | timestamptz | |

### 3.5 AI and audit

**`model_calls`**

| Column | Type | Notes |
|---|---|---|
| `org_id`, `run_id`, `step_id` | uuid | `step_id` nullable |
| `provider`, `model` | text | |
| `prompt_version`, `schema_version` | text | |
| `request_hash` | text | Tenant-scoped cache/dedupe key |
| `input_tokens`, `output_tokens` | integer | |
| `estimated_cost_usd` | numeric(12,6) | Zero for local models |
| `latency_ms` | integer | |
| `status` | text | `succeeded`, `failed`, `invalid_output`, `timeout`, `rate_limited`, `blocked_by_policy` |
| `error_code` | text | Nullable |
| `response_artifact_id` | uuid | Nullable; redacted payload per policy |
| `created_at` | timestamptz | |

**`audit_events`** - append-only.

| Column | Type | Notes |
|---|---|---|
| `org_id` | uuid | |
| `actor_type` | text | `user`, `system`, `api_token` |
| `actor_user_id` | uuid | Nullable |
| `action` | text | e.g. `patch.approved`, `org.ai_policy_changed`, `token.created` |
| `resource_type`, `resource_id` | text / uuid | |
| `metadata` | jsonb | Redacted |
| `request_id` | text | Correlates with traces |
| `ip` | inet | Nullable |
| `created_at` | timestamptz | |

## 4. Indexes

| Table | Index | Purpose |
|---|---|---|
| `memberships` | `(user_id)`, unique `(org_id, user_id)` | Membership lookups |
| `api_tokens` | unique `(token_prefix)` | Fast token authentication |
| `projects` | `(org_id, updated_at desc) WHERE deleted_at IS NULL` | Project listing |
| `snapshots` | `(repository_id, created_at desc)` | Latest snapshots |
| `files` | unique `(snapshot_id, path)` | Path lookup and dedupe |
| `symbols` | `(snapshot_id, qualified_name)`, `(file_id)` | Symbol search |
| `symbol_edges` | `(snapshot_id, from_symbol_id)` | Graph traversal |
| `runs` | `(org_id, created_at desc)`, `(project_id, created_at desc)` | Listing |
| `runs` | `(lease_expires_at) WHERE status = 'running'` | Lease reaper |
| `run_steps` | unique `(run_id, stage, attempt)`, unique `(idempotency_key)` | Dedupe and retries |
| `run_events` | unique `(run_id, seq)` | SSE resume and history |
| `outbox_messages` | `(available_at) WHERE dispatched_at IS NULL` | Dispatcher polling |
| `findings` | `(run_id)`, `(snapshot_id, fingerprint)` | Result listing and dedupe |
| `evidence` | `(run_id)`, `(finding_id)` | Evidence expansion |
| `root_causes` | `(run_id)`, `(finding_id)` | Lookup |
| `patches` | `(run_id)` | Listing |
| `verifications` | unique `(patch_id, attempt)` | History |
| `verification_checks` | `(verification_id, level)` | Verdict computation |
| `benchmark_runs` | `(verification_id)` | Lookup |
| `approvals` | `(patch_id)` | Lookup |
| `artifacts` | `(org_id, run_id)` | Run artifacts |
| `model_calls` | `(run_id)` | Cost and latency reporting |
| `audit_events` | `(org_id, created_at desc)` | Audit queries |
| `idempotency_keys` | `(expires_at)` | Cleanup job |

## 5. Integrity and invariants

- **Tenant consistency:** composite foreign keys `(parent_id, org_id)` as described in section 1.
- **Run state:** only the domain state machine may change `status`/`current_stage`; every change increments `version` and appends a `run_events` row in the same transaction.
- **Verification integrity:** the application's `compute_verdict(checks)` is the only verdict producer, and a deferred constraint trigger `verifications_verdict_guard` on `verifications` re-checks the verdict at `COMMIT` (ADR-005, section 8). Conditions:
  - `verified` requires passed checks with evidence at L0, L1, L2 and L4, no failed checks, L2 `passed` (not `not_applicable`), and L3 checks `passed` or `not_applicable`.
  - `partial` requires passed L0/L1/L4 with evidence, L2 `not_applicable` with `details->>'reason' = 'no_existing_regression_suite'`, the L1 check marked generated, no failed checks, and the matching `verdict_reason`.
  - `failed` requires at least one failed check (patch-apply failure is an L0 failed check with evidence).
  - `unverified` and `cancelled` have no passed-set requirement.
  A violation rolls back the transaction. A table-driven SQL test suite must prove every combination; the trigger and ADR-005 change together.
- **Verification immutability:** `verification_checks` are insert-only while the parent verification's `finished_at IS NULL`; `UPDATE`/`DELETE` are always rejected. Once `finished_at` is set, the verification row is immutable and a retry creates a new verification attempt. Unique `(verification_id, level, name)` prevents duplicate checks.
- **Check evidence:** `verification_checks.evidence_id` is `NOT NULL` when `status IN ('passed', 'failed')`.
- **Append-only tables:** `evidence`, `run_events`, `audit_events`, `verification_checks` reject `UPDATE`/`DELETE` through normal roles; only a privileged retention job may purge expired rows.
- **Snapshot immutability:** rows with `status = 'ready'` cannot change content fields; corrections create a new snapshot.
- **Outbox:** dispatcher uses `FOR UPDATE SKIP LOCKED`; messages are never deleted before dispatch succeeds or an operator archives them.

## 6. Tenancy and authorisation

- The service layer resolves the caller's memberships and always filters by `org_id`; `org_id` is never trusted from request bodies.
- Cross-tenant lookups return 404. Composite foreign keys prevent accidental cross-tenant links even if application code has a bug.
- Object storage keys use `org/{org_id}/...`; artifact access checks authorisation before issuing a short-lived signed URL.
- Row-level security (RLS) is planned as defence in depth once the authorisation model stabilises; the schema is already compatible because every tenant table carries `org_id`.
- Model caches and prompt caches are keyed with `org_id`; no cross-tenant cache sharing.

## 7. Retention, deletion and privacy

**Proposed default retention** (configurable per organisation; values are defaults for new organisations, not hard-coded limits):

| Data | Default retention | Notes |
|---|---|---|
| Snapshots and repository archives | 30 days after the last run that references them (max 90) | Pinned snapshots are immutable while retained |
| Run artifacts: logs, diffs, SARIF, coverage, benchmark raw samples, reports | 90 days | Metadata rows remain with an `expired` marker |
| Model debug artifacts (redacted request/response) | 14 days | Token, latency and cost metadata retained 90 days |
| Findings, evidence metadata, root causes, patches, verifications | 180 days | Append-only; referenced artifacts may expire first |
| Audit events | 365 days | Enterprise retention overrides are a later feature |
| `outbox_messages` (dispatched) and `idempotency_keys` (expired) | 24 hours after terminal state / expiry | Cleanup job |

- User-facing containers (`projects`, `repositories`) use soft delete; a background job performs hard deletion according to policy.
- Legal holds and extended enterprise retention are future features; the schema stores `retention_until` on artifacts to support them.
- Deleting an organisation disables access immediately, then purges tenant data and artifacts according to policy, retaining only the minimum audit record required.
- Artifacts can expire independently; metadata rows keep the hash and an `expired` marker so audit references remain meaningful.
- No plaintext secrets are stored in the database. API tokens are hashed; model keys live outside the database.

## 8. Migrations and evolution

- Alembic with a single head; migration files are reviewed like code and generated SQL is inspected.
- Deployments run migrations once under a PostgreSQL advisory lock so parallel API/worker starts do not race.
- Breaking changes use expand/contract: add new column/table, dual-write/backfill, switch reads, remove old structure in a later release.
- Destructive migrations require a verified backup and an explicit rollback plan.
- Large tables (`run_events`, `audit_events`, `model_calls`, `evidence`) are candidates for monthly partitioning once volume justifies it.

## 9. Open questions

- When to enable PostgreSQL row-level security (Phase 3 vs before multi-tenant beta).
- Whether `root_causes.causal_chain` and `alternatives_considered` stay JSONB or become normalised child tables; JSONB is simpler, normalisation gives stronger referential integrity.
- Confirm the proposed retention defaults in section 7 with product/legal review before production.
- Search strategy: PostgreSQL full-text search first; `pgvector` only if retrieval evaluations justify it.
- Time-ordered identifiers (UUIDv7/ULID) versus UUIDv4.
- Column-level encryption for particularly sensitive tenant fields.