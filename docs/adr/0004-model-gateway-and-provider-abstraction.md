# ADR-004: Model Gateway and provider abstraction

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** Ram Charan
- **Related:** [ADR-001](0001-modular-monolith-with-isolated-execution.md), [ADR-002](0002-postgres-source-of-truth-and-outbox.md), [ADR-005](0005-evidence-and-verification-model.md), [Threat Model](../THREAT_MODEL.md), [Spikes](../SPIKES.md)

## Context

AI is used only where reasoning adds value: ranking hypotheses, synthesising a root cause from evidence, proposing minimal patches, generating tests and reviewing diffs. Those tasks need typed outputs, bounded cost and predictable failure behaviour.

The environment and product impose constraints:

- The developer machine has a 4 GB GPU and 16 GB RAM. Local models must be small and quantised; the currently installed `llama3.2` is a general-purpose placeholder, not a code-specialised model.
- Free-tier hosted APIs may be used optionally, but their quotas, models and data-use policies can change without notice. Private code must not be sent to them by default.
- Different providers expose different APIs, context limits, structured-output support and pricing.
- Model calls are slow and can fail, rate-limit or return malformed output. Workflows must degrade honestly rather than fabricate results.
- The platform must be model-independent: changing a model or provider should be configuration plus, at most, one adapter - never a workflow rewrite.

## Decision

### 1. A single Model Gateway port

All model access goes through a `ModelGateway` interface in the application layer. Workflows depend only on this interface and on typed request/response objects. Infrastructure adapters implement it for specific providers.

Initial adapters (only as needed):

- **Ollama** - local models, default provider.
- **OpenAI-compatible HTTP** - covers many hosted and self-hosted endpoints, including free-tier services that expose a compatible API.
- Additional native adapters (for example Gemini) only if a concrete need and an evaluation justify them.

The gateway owns policy, routing, structured-output validation, retries, fallback, budgets, caching and telemetry. Individual workflows do not call provider SDKs directly.

### 2. Capability registry

Each configured provider/model entry records measured or documented capabilities:

- context window and maximum output tokens;
- structured-output / JSON-schema support and reliability notes;
- tool-calling support;
- latency and throughput observed in our spikes and evaluations;
- cost per input/output token (zero for local models);
- data-policy flags (local-only, external, retention/training terms);
- availability status.

Routing never assumes a capability because a model name suggests it. The Phase 1 spike and the evaluation harness record actual behaviour.

### 3. Task-based routing profiles

Workflows request a **task profile**, not a model name. Profiles are versioned configuration:

| Profile | Typical use | Expected quality need |
|---|---|---|
| `summarise` | File/module summaries, repo map annotations | Low; small local model |
| `triage` | Classify and prioritise findings, deduplicate descriptions | Medium |
| `rca` | Root-cause synthesis from supplied evidence | High |
| `repair` | Minimal patch generation with explanation and alternatives | High |
| `test_gen` | Reproduction and edge-case tests | Medium-high |
| `review` | Critique a diff for side effects and policy concerns | Medium-high |
| `explain` | Human-readable explanations for the dashboard | Low-medium |

A profile specifies an ordered chain of providers/models, generation parameters (temperature, seed, maximum output), timeout and schema. Profiles are stored in versioned configuration and overridable per tenant only within platform-allowed limits.

### 4. Per-tenant data policy

Each organisation has an AI provider policy:

- `local_only` - **default**. External providers are blocked at the gateway; no code or prompt leaves the deployment.
- `external_allowed` - an explicit allowlist of providers configured by an owner/admin, recorded in the audit log.

Before any external call, the gateway:

1. checks the tenant policy and provider allowlist;
2. scans and redacts secrets from the payload;
3. enforces size limits on repository content;
4. records provider, model, prompt version and data-policy decision in telemetry.

Caches are tenant-scoped. Identical prompts from different tenants never share a cached response or artifact.

### 5. Structured outputs only

Every AI step declares a Pydantic model / JSON Schema. The gateway requests structured output when the provider supports it, parses and validates the result, and rejects anything that does not conform. Providers with schema-constrained decoding (for example Ollama's `format` JSON-schema mode and comparable provider modes) are preferred; when only a loose JSON-object mode exists, validation and repair become more important and the model is less likely to be promoted to a default profile.

- On validation failure, the gateway may make a bounded repair attempt (default: one or two) that includes the validation error.
- If validation still fails, the gateway falls back to the next provider in the chain (if policy allows) or fails the step with `model_output_invalid`.
- Raw free-text output is never parsed into a business decision.

Evidence references in outputs (file paths, line ranges, evidence IDs) are validated against the supplied context. Unknown evidence IDs or fabricated locations are rejected by the orchestrator before the output is persisted (ADR-005).

### 6. Tools and context

Models never receive direct shell, network, database or filesystem access. An agent can request only the tools allowlisted for its step (for example: read a file range, search symbols, run a deterministic analyser, submit a sandbox job). The orchestrator executes the tool, records the result as evidence and returns it to the model. Tool loops are bounded by call and token budgets.

Prompts are versioned, code-reviewed files. System instructions are kept separate from untrusted repository data, which is delimited and labelled as data. Secrets are never included in prompts.

### 7. Reliability and budgets

| Concern | Behaviour |
|---|---|
| Timeouts | Per-call timeout, enforced by the gateway; no unbounded waits |
| Transient errors (timeouts, 429, 5xx) | Exponential backoff with jitter; respect `Retry-After`; bounded attempts |
| Fallback | To the next provider in the profile only for availability, timeout or invalid-output errors - never for policy or authorisation denials |
| Circuit breaker | Per provider; opens after repeated failures and recovers gradually |
| Budgets | Per-call token limits; per-step and per-run token, estimated-cost and wall-time caps; exceeding a cap stops the step with `budget_exceeded` |
| Duplicate work | Response cache keyed by tenant + provider + model + prompt version + schema version + parameters + redacted input hash |
| Provider outage | Deterministic stages still complete; AI-dependent stages fail honestly or the run ends with an explicit "AI unavailable" reason |
| Cost telemetry | Every call records provider, model, tokens, latency, estimated cost and outcome |

### 8. Local-first model strategy

- Default development and `local_only` deployments use small quantised models that fit the 4 GB GPU, with CPU fallback when necessary.
- Candidate model families to evaluate on the benchmark subset include Qwen2.5-Coder 3B/7B, StarCoder2-3B, CodeLlama-7B and newer equivalents. Selection is by measured task success, schema validity and latency - not reputation.
- A model is not promoted to a default profile until it passes the evaluation gate on the versioned benchmark and schema-reliability tests.
- No fine-tuning in v1. The priority is context quality, deterministic tools and verification, not training.

## Alternatives considered

| Alternative | Why it was rejected (for now) |
|---|---|
| **Direct SDK calls in each workflow** | Couples every workflow to a vendor; duplicates retries, validation and telemetry; makes local-only policy impossible to enforce centrally. |
| **An agent framework (LangGraph, CrewAI, AutoGen, OpenAI Agents SDK) as the core** | Useful orchestration ideas, but implicit state, vendor coupling and harder testing. Our workflow is an explicit persisted state machine (ADR-002); a library can be adopted behind the gateway if a concrete gap appears. |
| **LiteLLM as a universal adapter/proxy** | Attractive for provider breadth and worth evaluating in a spike, but it does not replace our policy, budget, evidence-validation or caching requirements. It can be used as an implementation detail behind our gateway. |
| **One hosted API only** | Fails local-only and privacy requirements; exposes the product to price, quota and model-deprecation changes; creates vendor lock-in. |
| **Free-tier APIs as the default** | Rate limits and data-use terms are outside our control. Acceptable only as an explicit, consented fallback for tenants that allow external providers. |
| **Fine-tuning a local model now** | High cost and effort before we have a benchmark or enough clean data. Not the bottleneck. |

## Consequences

### Positive

- Workflows are model-independent and testable with fake providers.
- Tenant data policy is enforced in one place and is auditable.
- Structured outputs prevent malformed model text from corrupting state.
- Budgets make AI cost predictable and visible.
- Local-first operation works without paid APIs; hosted models are an opt-in upgrade.
- Model or prompt changes are gated by evaluation rather than intuition.

### Negative

- An abstraction layer adds code and must not hide provider-specific limitations.
- Structured-output support and reliability vary by provider and model.
- Small local models will be weaker on complex repairs; quality expectations must be set by benchmark results.
- Caching and redaction add complexity and failure modes.
- Cost estimates can drift from provider pricing.

### Mitigations

- Keep adapters thin and expose capability differences explicitly.
- Record schema-validity rates, retries and fallbacks in telemetry.
- Use the evaluation harness before changing defaults.
- Conservative budgets and hard caps; never auto-retry a non-idempotent side effect.
- Phase 1 spike measures structured-output validity and latency on the actual machine.

## Validation

- **Phase 1 spike (completed 2026-12-18):** with Ollama 0.40.22 and `llama3.2:latest`, a schema-constrained evidence-backed RCA task returned **3/3 schema-valid** responses with identical content. Latency was 12.1 s on the cold first call and about 1.4 s on warm calls (204 prompt tokens, 49 output tokens). Details and raw output are in [Spikes](../SPIKES.md). This validates the schema plumbing only: one tiny task, three trials and a general-purpose model are not evidence of code-reasoning quality or general schema reliability. A larger schema matrix and code-specialised candidates remain an evaluation task before any model becomes a default.
- **Phase 3/7 tests:** invalid output triggers a bounded repair attempt; fallback works; `local_only` blocks external providers; budgets stop a run; tenants never share cache entries; every call is recorded.
- **Evaluation gate:** changing a default model or prompt requires a benchmark run with reported metrics; regressions block promotion.
- Review at the end of Phase 8 with measured schema-validity and task-success data.

## References

- Ollama documentation - https://ollama.com/
- JSON Schema - https://json-schema.org/
- Pydantic documentation - https://docs.pydantic.dev/
- OWASP Top 10 for LLM Applications - https://genai.owasp.org/llm-top-10/
- LiteLLM documentation - https://docs.litellm.ai/