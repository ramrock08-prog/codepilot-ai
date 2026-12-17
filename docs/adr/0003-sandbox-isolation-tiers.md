# ADR-003: Sandbox isolation tiers and execution boundary

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** Ram Charan
- **Related:** [ADR-001](0001-modular-monolith-with-isolated-execution.md), [ADR-002](0002-postgres-source-of-truth-and-outbox.md), [Threat Model](../THREAT_MODEL.md)

## Context

CodePilot AI must execute untrusted repository code: test suites, build backends, package installs, linters that may import project files, and benchmarks. Repository content, `setup.py`/PEP 517 build hooks, pytest plugins, conftest files and dependencies are all attacker-controlled if a repository is malicious.

Requirements:

- Arbitrary Python projects must run, including native dependencies compiled during install.
- The control plane and its database/model credentials must never be reachable from executed code.
- Resource use (CPU, memory, processes, disk, time) must be bounded.
- Network access must be off by default.
- Outputs (logs, diffs, coverage, benchmark samples) must be collected safely.
- The design must be affordable on free/open-source infrastructure and practical on the developer machine (Windows + WSL2 + Docker Engine, 16 GB RAM, no nested-virtualisation guarantee).

A plain Docker container shares the host kernel. That is a weak security boundary against a hostile container. The question is not whether containers are convenient, but at which deployment stage a stronger boundary becomes mandatory.

## Decision

We define **three isolation tiers** behind one stable runner contract. The tier is selected by deployment mode and tenant policy; application workflows do not change when the runner is upgraded.

| Tier | Where it applies | Runtime | When it is acceptable |
|---|---|---|---|
| **Tier 0 - Local development** | Developer machine, single trusted user, self-owned repositories | Docker Engine (`runc`) with the hardening baseline below | Local development and demos only. Never exposed to other users or the public internet. |
| **Tier 1 - Public beta / self-hosted multi-tenant default** | Dedicated Linux runner host(s) without cloud/database credentials | **gVisor (`runsc`)** runtime via Docker or containerd | Any execution of repositories from users other than the operator |
| **Tier 2 - Hardened production / enterprise option** | Dedicated hosts with KVM, or a managed microVM service if data policy and cost allow | **Firecracker microVM** (or Kata Containers), one job per VM | Anonymous submissions, regulated tenants, or enterprise deployments that require VM-grade isolation |

Tier 0 is an explicit, documented risk acceptance for a single operator. Tier 1 is the **minimum** for multi-tenant exposure. Tier 2 is recommended once untrusted public submissions or stricter compliance requirements exist.

**No silent downgrade:** if a host cannot run the selected tier (for example gVisor is unavailable on WSL2 or an unsupported kernel), it remains a Tier 0 host only. The platform must refuse multi-tenant execution rather than silently fall back to plain Docker.

### 1. Runner contract

The sandbox runner is a separate service with a narrow job API.

**Job request (from a worker):**

| Field | Notes |
|---|---|
| `job_id` | Idempotency key; stored by the worker before submission |
| `snapshot` | Read-only snapshot digest/reference; mounted as a copy, never the live repository |
| `command` | Argv list, not an opaque shell string; working directory; optional environment allowlist |
| `timeout_seconds` | Wall-clock limit, enforced by the runner |
| `limits` | CPU, memory (+ swap), pids, writable disk, output size |
| `network` | `none` by default. Any other value requires an explicit, audited policy |
| `artifact_globs` | Explicit allowlist of files to return, with maximum total size |
| `dependency_cache` | Optional read-only wheelhouse manifest prepared outside the sandbox |

**Job result:** exit code, bounded stdout/stderr, collected artifacts with hashes and sizes, resource usage, timing and sandbox runtime identifier. Logs can stream through the runner API.

**Runner rules:**

- No database credentials, no model API keys, no object-store credentials.
- Accepts jobs only from authenticated workers (mTLS or short-lived signed job tokens).
- Rejects host mounts, privileged mode, device access and Docker-socket access; limits are clamped to server maxima.
- Enforces per-tenant concurrency and resource quotas decided by the control plane.
- Writes an audit record for every job (who, what snapshot, limits, outcome, runtime).
- One job per sandbox instance. Instances are destroyed after the job; they are never reused across runs or tenants.
- **Job idempotency:** the runner keeps its own local job registry (for example embedded SQLite on the runner host, never the primary database), keyed by `job_id`. Re-submitting the same `job_id` with an identical request returns the existing job state or result; the same `job_id` with a different request is rejected with a conflict. Registry entries expire after a defined retention window. This is what lets a worker retry safely after a crash (ADR-002).

### 2. Hardening baseline (Tier 0 and the container layer of Tier 1/2)

| Control | Requirement |
|---|---|
| User | Non-root, arbitrary UID with no dependency on `/etc/passwd`; no privilege escalation |
| Filesystem | Read-only root filesystem; writable workspace and `/tmp` are size-limited tmpfs/volumes; snapshot and wheelhouse mounted read-only |
| Capabilities | Drop all Linux capabilities; `no-new-privileges`; default seccomp profile (plus gVisor or the microVM boundary) |
| Namespaces | No host PID, IPC, network or user namespace; no Docker socket; no host devices |
| Resources | cgroup v2 CPU quota, memory and swap caps, pids limit, disk quota, open-file limits |
| Time | Wall-clock timeout enforced outside the process; kill the entire sandbox on expiry |
| Network | Disabled by default (`none`); no DNS. Egress, if ever needed, goes through an allowlisting proxy, never direct internet |
| Environment | Empty environment plus an explicit allowlist (e.g. `PIP_NO_INDEX=1`, `HOME=/tmp/home`); no host secrets |
| Output | Streams truncated; artifact count, per-file size and total size capped; symlinks, absolute paths and `..` traversal rejected |
| Lifecycle | Fresh instance per job; forced cleanup on success, failure, timeout and cancellation |

### 3. Dependency and build handling

Installing dependencies is itself untrusted execution because build backends (`setup.py`, PEP 517 hooks) run code.

1. The control plane parses the lockfile/manifest and resolves pinned artifacts.
2. A separate **trusted fetcher** (not executing repository code) downloads from an allowlisted package index or internal mirror, verifies hashes and scans the artifacts.
3. The fetcher publishes a read-only **wheelhouse** for the job.
4. Inside the network-disabled sandbox, installation runs with `--no-index --find-links=<wheelhouse>` so all dependencies come from the prepared cache.
5. If a source distribution must be built, the build runs inside the sandbox with network disabled and resource limits.
6. No repository install scripts ever run on the runner host, control plane or developer machine.

Git operations likewise avoid executing repository hooks: fetching uses archive/clone with hooks disabled, and patch application uses plumbing commands inside the sandbox.

### 4. Prompt injection and model output

The sandbox does not interpret prompts, but the agents that read repository text do. Repository content (comments, README files, test names, issue text) is treated as **untrusted data**, never as instructions. Agents receive no direct shell or network tools on the host; tool calls are allowlisted and executed by the orchestrator; diffs are checked by policy and verification before any approval. Details are in the [Threat Model](../THREAT_MODEL.md).

### 5. Isolation verification

A hostile fixture suite runs in CI and before any release. At minimum:

| Test | Expected result |
|---|---|
| Fork bomb / process storm | Blocked by pids limit; runner healthy |
| Memory bomb | Sandbox killed by cgroup OOM; runner and other jobs unaffected |
| Disk fill | Fails at workspace quota; host disk unaffected |
| Network attempts (TCP, UDP, DNS, metadata IP) | Fail; no egress |
| Reading host paths, `/proc/1/root`, other tenants' data, Docker socket | Not present or denied |
| Privilege escalation (`setuid`, `mount`, `unshare`, `ptrace`, kernel module load) | Denied |
| Symlink/path traversal or oversized output during artifact extraction | Rejected; runner records violation |
| Zip bomb / archive bomb | Rejected by extraction limits |
| Install hook attempting network access or host write | Fails in sandbox |
| Sandbox job cancellation and timeout | Processes killed; resources reclaimed |

Tier 1 and Tier 2 runners must pass the same suite on their production runtime. Results are recorded with the runtime version.

### 6. Secrets and credentials

- Model API keys exist only in the worker/Model Gateway process; the runner never receives them.
- Database credentials exist only in the API/worker processes.
- Sandbox environment variables are an explicit allowlist.
- Repository secret scanning and redaction run before content is stored in prompts or shown in external logs.
- The sandbox runner's own credentials are limited to accepting jobs and reading the snapshot store; they cannot read the primary database.

## Alternatives considered

| Alternative | Why it was rejected (for now) |
|---|---|
| **Plain Docker for every tier** | Convenient and fast, but shares the host kernel. Acceptable only as Tier 0 for a single trusted operator. Not defensible for multi-tenant hostile code. |
| **nsjail / bubblewrap** | Good namespace and seccomp wrappers with low overhead, but still share the kernel and require more manual runtime plumbing. A reasonable component inside a runner, not a stronger boundary than gVisor or a microVM. |
| **WebAssembly / Pyodide** | Cannot run arbitrary Python projects with native dependencies and full test suites. Rejected for the general product. |
| **Full virtual machine per job (QEMU)** | Strong isolation but slow start and heavy resource use. Firecracker microVMs provide VM-level isolation with much lower overhead. |
| **Managed microVM sandboxes (E2B, Modal, Fly Machines, etc.)** | Fast to adopt and operationally simple, but cost money and send code to a third party. Allowed as a Tier 2 implementation only when data policy and budget permit; the runner API keeps it replaceable. |
| **Running code in GitHub Actions** | Not an interactive, low-latency sandbox; raises secrets/PR risks; ties execution to an external service. |
| **Running tests in the worker process** | Never acceptable: secrets, host access, event-loop starvation and blast radius. |

## Consequences

### Positive

- One runner contract lets the same workflows run locally and on stronger production runtimes.
- The control plane and credentials are isolated from executed code from the first line of code written.
- Tier 0 is immediately usable on the developer machine without paid infrastructure.
- The upgrade path to gVisor and microVMs is operational, not a rewrite.
- Hostile fixtures give measurable evidence that the boundary holds.

### Negative

- Tier 0 does not protect the developer machine from a kernel/container escape; this must be stated clearly to the operator.
- gVisor and microVM runtimes add operational complexity and some compatibility limits (certain syscalls or performance-sensitive workloads behave differently).
- Preparing wheelhouses and snapshots adds latency to each job.
- MicroVM hosting may require bare-metal/KVM providers or a paid managed service; free tiers are not guaranteed.
- Container images, runners and base environments must be patched and scanned continuously.

### Mitigations

- Keep Tier 0 limited to trusted local use and label it in documentation and the UI.
- Run the hostile suite in CI and record runtime versions.
- Pin tool images by digest and scan them.
- Start with small, explicit language support (Python/pytest) so the build and dependency path stays controlled.
- Budget for a managed microVM only at the stage where public untrusted use arrives; until then, self-hosted gVisor on a dedicated host is the target.

## Validation

- **Phase 6:** first real sandbox runner (Tier 0) with the hardening baseline and a `hello-world`-style pytest job.
- **Phase 8:** hostile fixture suite executed in CI; all tests must pass before any benchmark or public demo.
- **Before any public multi-tenant deployment:** Tier 1 (gVisor) runner provisioned on a dedicated host with no cloud/DB credentials; isolation suite re-run.
- **Enterprise/hostile tier:** evaluate Tier 2 microVM against cost, startup latency and data policy; record the decision in a superseding ADR.

**Current validation status (Phase 1, 2026-12-18):** only Tier 0 infrastructure has been exercised on the development machine (Docker Engine `hello-world`). Tier 1 gVisor has **not** been tested inside WSL2 and is not assumed to work there; it must be installed and validated on the dedicated Linux runner host in Phase 12, including the hostile fixture suite. Tier 2 is an evaluation item, not a current capability. No multi-tenant execution may be enabled before the applicable tier passes its gate.

## References

- gVisor documentation - https://gvisor.dev/docs/
- Firecracker microVM - https://firecracker-microvm.github.io/
- NIST SP 800-190, *Application Container Security Guide*
- OWASP Docker Security Cheat Sheet - https://cheatsheetseries.owasp.org/
- Docker documentation, `docker run` security options - https://docs.docker.com/engine/reference/commandline/run/