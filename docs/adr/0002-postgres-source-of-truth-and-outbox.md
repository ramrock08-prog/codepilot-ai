# ADR-002: PostgreSQL as source of truth with a transactional outbox

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** Ram Charan
- **Related:** [ADR-001](0001-modular-monolith-with-isolated-execution.md), [ADR-003](0003-sandbox-isolation-tiers.md), [ADR-005](0005-evidence-and-verification-model.md)

## Context

An analysis run is a long-running, multi-step workflow: ingest, index, static analysis, triage, root-cause investigation, repair, sandbox verification, review, optional benchmarking and reporting. Steps call subprocesses, external models and sandbox jobs. Any of them can fail, time out or be interrupted by a worker crash or deployment.

Three properties are required:

1. **Durability.** A crash must not lose a run or leave it in an ambiguous state.
2. **Auditability.** Every state change, attempt and evidence record must be reconstructable.
3. **Safe concurrency.** Duplicate or stale work must never advance the same run twice or corrupt results.

Celery delivers tasks with at-least-once semantics: a message can be redelivered after a worker crash, and a chain or chord stores its progress in the broker rather than in our database. Writing to PostgreSQL and then publishing to Valkey as two separate operations creates the classic **dual-write problem**: one can succeed while the other fails.

We need a design that keeps PostgreSQL authoritative, makes task delivery replaceable, and remains simple enough for a single-maintainer project.

## Decision

### 1. A run is a persisted state machine

The `runs` table stores the canonical state:

| Field | Purpose |
|---|---|
| `status` | `queued`, `running`, `awaiting_approval`, `succeeded`, `failed`, `cancelled` |
| `current_stage` | `ingest`, `index`, `analyze`, `triage`, `root_cause`, `repair`, `verify`, `review`, `benchmark`, `report`, `done` |
| `version` | Optimistic concurrency version, incremented on every state transition |
| `lease_owner`, `lease_expires_at` | The worker currently allowed to advance the run |
| `cancel_requested_at` | Cooperative cancellation signal |
| `repair_attempts`, `max_repair_attempts` | Bounded repair-loop counters |

Each attempted step is a row in `run_steps` (stage, attempt, status, idempotency key, external reference, timestamps, error class). Every transition appends to `run_events`, an append-only event log with a per-run sequence number. The dashboard and audit views derive from these events rather than from worker memory.

`awaiting_approval` is a first-class state. A run paused there consumes no worker and resumes only through an authenticated approval action.

Transitions are validated by the domain layer and backed by database constraints. Invalid transitions raise a domain error; they are never silently ignored.

### 2. Short transactions around external work

A database transaction is **never held open** while calling a model, a sandbox or a slow subprocess. Each step follows a four-phase pattern:

1. **Claim.** In a short transaction, lock the run row (`SELECT ... FOR UPDATE`), verify that the message matches the current state and stage, acquire the lease, and record the step attempt as `running` with a deterministic idempotency key.
2. **Execute.** Perform the external work outside any transaction, passing the idempotency key to the sandbox or model gateway.
3. **Record.** In a short transaction, verify that we still own the lease, persist evidence and artifacts, mark the step succeeded or failed, advance `current_stage`/`status`, and insert the next outbox message.
4. **Acknowledge.** Acknowledge the queue message only after the record transaction commits.

If the worker crashes between execute and record, another worker repeats the step. Repetition is safe because model responses are cached by request hash (ADR-004), sandbox jobs use persistent job IDs, and verification runs in a fresh isolated sandbox. External side effects that are not idempotent - creating a pull request, sending a notification - are **never** performed inside this loop; they happen only after explicit approval and are protected by an idempotency key.

### 3. Transactional outbox

In the same transaction that changes run state, the application inserts an `outbox_messages` row:

| Column | Purpose |
|---|---|
| `id` | UUID primary key |
| `org_id` | Tenant scope |
| `aggregate_type`, `aggregate_id` | Usually `run` and the run ID |
| `event_type` | e.g. `run.advance` |
| `payload` | JSONB with run ID, stage, expected version |
| `available_at` | Earliest dispatch time (for backoff) |
| `dispatched_at` | Null until published |
| `attempts`, `last_error` | Dispatch diagnostics |

A dispatcher loop (part of the same codebase, run as a lightweight process) selects due, undispatched rows with `FOR UPDATE SKIP LOCKED`, publishes them to Valkey, and marks them dispatched. If publishing fails, the row remains undispatched and is retried with backoff.

This gives **at-least-once delivery**. Exactly-once delivery is neither assumed nor required; the worker side makes duplicate delivery harmless.

**Dispatcher concurrency:** multiple dispatchers are safe because `FOR UPDATE SKIP LOCKED` lets each row be claimed by only one dispatcher. If a dispatcher crashes after publishing but before setting `dispatched_at`, the row is published again on recovery. That duplicate is expected and absorbed by worker idempotency. Dispatchers run under a PostgreSQL advisory lock, or as a single replica initially, and emit metrics for lag, publish failures and duplicate deliveries.

### 4. Idempotency and leases

- **Deterministic step keys:** `run:{run_id}:stage:{stage}:attempt:{n}`. A unique constraint on `run_steps.idempotency_key` prevents two attempts from being created for the same logical unit.
- **Duplicate message:** if the step already succeeded, the worker acknowledges and exits. If it is running under a valid lease, the duplicate is acknowledged as a no-op. If the lease has expired, the message may reclaim the step.
- **Lease expiry:** workers heartbeat while executing. A reaper finds `running` runs whose `lease_expires_at` has passed and marks the step retryable, subject to attempt limits.
- **One active worker per run:** enforced by the lease plus row locks; optimistic `version` checks catch lost updates.
- **External reference reservation:** before submitting a sandbox job, the worker stores a deterministic `job_id` in `run_steps.external_ref` in a short transaction. The runner treats `job_id` as an idempotency key (ADR-003): a retry retrieves the existing job/result if it is known, or safely submits it if it is not. Model calls use the tenant-scoped request-hash cache (ADR-004). This closes the gap between "claimed" and "submitted" so a crash cannot create two sandbox jobs for one step.
- **API idempotency:** `POST /runs` and approval endpoints require an `Idempotency-Key`; a replay returns the original response, and the same key with a different request body is rejected (409).

### 5. Failure handling, retries and cancellation

- **Error classes:** `transient` (timeouts, 429, 5xx, sandbox temporarily unavailable) are retried with exponential backoff and jitter; `permanent` (unsupported repository, invalid patch, policy denial) fail immediately.
- **Attempt limits:** configurable per stage with a hard default; exhausting attempts moves the run to `failed` with a machine-readable error code.
- **Bounded repair loop:** a verification failure returns evidence to repair, not to the start of the run. Repair attempts are capped (default 2-3); when exhausted, the run ends honestly as `failed` with the latest evidence attached.
- **Budgets:** maximum wall time, model tokens/cost and repair attempts per run. Exceeding a budget stops the run with `budget_exceeded`.
- **Cancellation:** `cancel_requested_at` is checked at every step boundary; the worker cancels any active sandbox job and the run ends `cancelled`.

### 6. Read model and live updates

The API serves current state from `runs` and history from `run_events`. The dashboard receives live updates over Server-Sent Events keyed by the event `seq`, with polling as a fallback. SSE is a convenience; PostgreSQL remains the truth.

## Alternatives considered

| Alternative | Why it was rejected (for now) |
|---|---|
| **Celery chains and chords as the source of truth** | Workflow state is implicit in broker messages. A lost message leaves a run stuck; a duplicate can execute a step twice; reconstructing "where am I?" for the UI or an audit is guesswork. |
| **Publish to Valkey after the database commit (no outbox)** | Dual-write failure: the commit succeeds, the publish fails, and the run sits in `queued` forever unless a separate reconciler exists. The outbox is that reconciler built into the write path. |
| **PostgreSQL-only queue using `SKIP LOCKED`** | A credible simpler design. Celery provides task routing, rate limiting, retries and an ecosystem we would otherwise rebuild. The task-dispatch interface stays narrow so we can replace Celery with a database queue if Valkey becomes an operational burden. |
| **Kafka or another event-streaming platform** | Operational weight, no streaming/replay consumers yet, and no need for an event mesh at this stage. |
| **Temporal or another durable-execution engine** | Strong fit for long-running workflows, but adds a substantial service and learning surface (and potentially managed cost). Revisit if hand-written orchestration becomes the dominant source of defects. |
| **One large transaction per run** | Impossible for long-running work; would hold locks across network calls and timeouts. |
| **Enqueue before the database transaction commits** | A worker can read a message for a run that does not exist yet, or a rollback leaves a phantom job. |

## Consequences

### Positive

- Runs survive worker crashes, redeploys and broker restarts.
- The full history of a run is queryable for audit, debugging and evaluation.
- Duplicate delivery is a normal, tested condition rather than an incident.
- The task queue can be replaced without changing domain logic.
- Approvals and cancellation fit naturally as state transitions.
- No extra infrastructure beyond PostgreSQL and Valkey.

### Negative

- More database writes and more code than a simple Celery chain.
- A dispatcher and a lease reaper are additional moving parts to test.
- External calls may occasionally execute more than once; this must be safe and budgeted.
- UI state is eventually consistent - the API may lag a worker by milliseconds to seconds.
- The orchestration pattern must be applied consistently; ad-hoc tasks that bypass it will reintroduce the original problems.

### Mitigations

- Provide a small unit-of-work helper in the application layer so steps use the claim/execute/record pattern by default.
- Integration tests inject crashes between every phase (after claim, after external call, before record, before publish).
- Cache model responses and reuse sandbox job IDs (ADR-004, ADR-003).
- Measure outbox lag, duplicate-task rate, lease-expiry recovery time and retry counts from day one.
- Remind developers in code review: no external side effects inside automatic retries.

## Validation

Phase 3 integration tests (real PostgreSQL and Valkey, no mocks for the queue):

1. Commit succeeds and Valkey publish fails -> dispatcher retries and the run completes.
2. Worker killed after the external call but before the record transaction -> step is retried; cached model response or re-run sandbox produces one logical result.
3. The same Celery message is delivered twice -> second delivery is a no-op.
4. Two workers receive messages for the same run -> exactly one acquires the lease.
5. Worker dies mid-step -> lease expires, reaper requeues, run completes.
6. Run waits in `awaiting_approval` for hours -> approval resumes correctly; rejection ends the run without verification.
7. Cancel during verification -> sandbox job cancelled, run ends `cancelled`.
8. Retry exhaustion -> run ends `failed` with a specific error code and visible evidence.
9. Same `Idempotency-Key` with same body -> identical response; different body -> 409.

A review at the end of Phase 3 inspects outbox lag, duplicate-task rate and recovery time. If the outbox/dispatcher overhead proves disproportionate, this ADR can be superseded.

## References

- microservices.io, *Transactional Outbox* pattern - https://microservices.io/patterns/data/transactional-outbox.html
- PostgreSQL documentation, `SELECT ... FOR UPDATE SKIP LOCKED` - https://www.postgresql.org/docs/current/sql-select.html
- Celery documentation, task acknowledgement and visibility timeout - https://docs.celeryq.dev
- Temporal documentation, durable execution - https://docs.temporal.io