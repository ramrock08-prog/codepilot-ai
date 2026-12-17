# ADR-001: Modular monolith with isolated execution

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** Ram Charan (project owner), architecture review
- **Related:** [ADR-002](0002-postgres-source-of-truth-and-outbox.md), [ADR-003](0003-sandbox-isolation-tiers.md), [ADR-004](0004-model-gateway-and-provider-abstraction.md)

## Context

CodePilot AI is a verification-first debugging platform. It must ingest repositories, analyse code, coordinate AI reasoning, execute untrusted builds and tests, and persist evidence for every claim. The product is pre-implementation and will be built by one developer with part-time mentorship, targeting a Python-only v1.

Several forces shape the architecture:

- **Strong consistency is required.** A run, its findings, patches, verification evidence, approvals and audit events must remain mutually consistent. Partial state is dangerous: a patch must never be shown as verified when its verification run failed or is missing.
- **Execution is hostile.** Repository code, build scripts, tests and dependencies are untrusted. They must never run in the API or worker process.
- **Work is long-running and failure-prone.** Analysis involves subprocesses, external models, retries and timeouts. Workflow state must survive worker crashes and restarts.
- **Scale is unknown.** There is no evidence yet of the concurrency or repository sizes that would justify a distributed system. Premature distribution would add network partitions, versioning, observability and operational cost before product-market fit.
- **Resources are constrained.** Development runs on Windows with WSL2, 16 GB RAM, a 4 GB GPU and one Docker host. The free-tier requirement favours simple, self-hosted infrastructure.
- **The design must leave a credible path to multi-tenant SaaS and enterprise self-hosting.** Hard-coding single-user assumptions would make later isolation expensive.

The core question is not "monolith or microservices" in the abstract. It is: *which boundaries must be real from day one, and which can remain module boundaries until measurements justify physical separation?*

## Decision

We will build **one repository and one Python codebase** with explicit module boundaries, deployed as **several runtime process types**. Only the sandbox boundary is physically isolated from the start.

### 1. Codebase modules

| Module | Responsibility | Dependency direction |
|---|---|---|
| `domain` | Entities, value objects, policies, state transitions | No I/O; depends on nothing |
| `application` | Use cases, workflow orchestration, ports/interfaces | Depends on `domain` |
| `infrastructure` | PostgreSQL, Valkey/Celery, object storage, model providers, analyzer adapters | Implements ports; depends on `domain`/`application` |
| `api` | FastAPI HTTP interface, auth, validation, SSE | Wires application + infrastructure |
| `workers` | Celery task entry points and workflow advancement | Wires application + infrastructure |
| `sandbox_runner` | Isolated execution service and its minimal client | Separate image; no database or model credentials |
| `web` | React/TypeScript dashboard | Talks only to the API |

The dependency rule is: `domain` <- `application` <- `infrastructure`/`api`/`workers`. There are no cycles. This is enforced initially by code review and later by an import-linter check in CI.

### 2. Runtime processes

1. **API/control plane** - FastAPI under Uvicorn. Handles authentication, tenancy, validation, run creation, approvals, reporting and SSE. It never executes repository code.
2. **Analysis workers** - Celery workers running the ingestion, indexing, static analysis, AI workflow, verification coordination and benchmarking steps. They call the sandbox through a narrow client interface.
3. **Sandbox runner** - a separate service and image that receives a snapshot reference and a command specification, executes it in an ephemeral container or microVM, and returns logs, exit codes and bounded artifacts. It has **no database credentials, no object-store credentials and no model API keys**.
4. **Frontend** - a static React build served by a reverse proxy or the API in development.
5. **Infrastructure** - PostgreSQL, Valkey and object storage, run via Docker Compose in development and small self-hosted deployments.

### 3. State ownership

PostgreSQL is the source of truth for workflow state. A run is a persisted state machine, not a chain of in-memory callbacks. The transactional outbox pattern records "work to be done" in the same database transaction that changes run state; a dispatcher publishes those messages to Valkey. Every task is idempotent and re-reads state before acting.

The queue is a delivery mechanism, not a database. Losing or duplicating a message must not corrupt a run.

### 4. Isolation

The control plane and workers never execute untrusted repository code. The sandbox runner is the only execution path. It receives a copy of a pinned snapshot, runs with a non-root user, a read-only root filesystem, writable temporary workspace, dropped capabilities, `no-new-privileges`, seccomp, cgroup limits and no network by default. Model keys and database credentials are never mounted into it.

For local single-user development, hardened Docker containers are acceptable under the documented threat model. Before exposing execution to untrusted multi-tenant users, the runner moves to **gVisor or a microVM** on a dedicated Linux host.

### 5. Deployment

Development and initial self-hosting use Docker Compose on one Linux host (WSL2 on the developer machine). API and workers share one application image with different entry points; the sandbox runner uses a separate, minimal image. This keeps local parity with production while avoiding Kubernetes.

### 6. Observability

Every run has a `run_id` propagated through API requests, queue messages, worker tasks and sandbox jobs. Structured logs, traces and metrics use that identifier. No secrets or private source code are written to logs.

## Alternatives considered

| Alternative | Why it was rejected (for now) |
|---|---|
| **Microservices from day one** (separate ingestion, analysis, AI, verification services) | Distributed transactions and sagas for run state; service versioning; duplicated observability; harder local development and debugging; no measured scaling need; a small team cannot operate it well. It would slow learning without improving security - the sandbox is the actual security boundary and is isolated regardless. |
| **Single process** running API, workers and user code | Unacceptable security blast radius; a runaway test can starve the API; blocking work harms latency; one crash takes down everything; secrets would be exposed to generated code. |
| **Serverless functions** for analysis and execution | Long-running jobs, cold starts, limited local-model access, weak control over sandboxing and filesystem, vendor lock-in, unpredictable cost, and difficult reproduction of repository environments. |
| **Celery chains/chords as the workflow source of truth** | Workflow state becomes implicit in broker messages. A lost or duplicated message leaves runs stuck or half-complete; auditing and resuming become guesswork. |
| **Kubernetes now** | Significant operational and cost overhead with no multi-node requirement. Compose is sufficient for development and early self-hosting. |
| **Plain Docker as the only sandbox** | Containers share the host kernel; this is a weak boundary for hostile multi-tenant code. Acceptable only for local single-user development. |
| **One shared queue for every workload** | Long AI or benchmark jobs starve fast ingestion and verification tasks. Separate queues and worker pools are required even inside one codebase. |

## Consequences

### Positive

- Fast iteration with one schema, one migration history and real database transactions.
- Straightforward local development and debugging on a single machine.
- Shared domain types and contracts, reducing integration drift.
- Lower infrastructure cost and operational burden at the current stage.
- The sandbox is already a separate process, so the hardest security boundary is not deferred.
- Clear extraction seams: sandbox runner first, then indexing/analysis stages, then the API if needed.
- Easier refactoring while the domain model is still changing.

### Negative

- API and workers share a release unit; a bad deploy can affect both.
- Without discipline, module boundaries erode into a tangled monolith.
- Python's GIL means CPU-bound work must run in subprocesses or containers, not the API event loop.
- A single host is not highly available; a disk or host failure takes everything down.
- Shared dependencies can bloat worker images and increase attack surface.
- Extraction later requires careful contract design and data migration.

### Mitigations

- Enforce the dependency rule with review and, from Phase 3, `import-linter`.
- Keep domain logic free of FastAPI, SQLAlchemy and Celery imports.
- Use separate queues and worker pools for ingestion, AI, verification and benchmarks.
- Add contract tests for ports and adapters.
- Keep the sandbox runner image minimal and credential-free.
- Record decisions in ADRs and review them when assumptions change.
- Measure queue latency, failure rates and resource saturation before splitting anything.

## Evolution triggers

Physical separation becomes justified when one of these is observed, not before:

1. **Sandbox:** any public multi-tenant or hostile-code exposure requires a dedicated runner host and gVisor/microVM isolation.
2. **Indexing/analysis:** p95 queue wait or CPU saturation cannot be fixed by adding workers, or a stage needs independent release cadence.
3. **API:** API and worker deployments interfere, or the API needs independent scaling and availability.
4. **Orchestration:** multiple hosts, autoscaling or enterprise scheduling requirements justify Kubernetes.
5. **Events:** external integrations require durable event streaming or replay, justifying a broker beyond the task queue.

## Validation

- **Phase 2:** a walking skeleton with API, worker, PostgreSQL, Valkey and a sandbox `hello-world` job starts with one command.
- **Phase 3:** integration tests cover run-state transitions, retries, idempotency and outbox delivery; killing a worker mid-run must not corrupt state.
- **Phase 6:** the first real code execution occurs only through the sandbox runner.
- **End of Phase 6 review:** inspect measured queue latency, failure modes and operational friction; confirm or supersede this ADR.
- **Security check:** no user code runs in API/worker; the sandbox has no database or model credentials; network is disabled by default.

## References

- Martin Fowler, *MonolithFirst* - https://martinfowler.com/bliki/MonolithFirst.html
- Sam Newman, *Monolith to Microservices* (O'Reilly)
- C4 model for visualising architecture - https://c4model.com
- The Twelve-Factor App - https://12factor.net
- NIST SP 800-190, *Application Container Security Guide*
- gVisor documentation - https://gvisor.dev/docs/