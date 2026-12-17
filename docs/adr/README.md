# Architecture Decision Records

An Architecture Decision Record (ADR) captures a significant decision, the context that forced it, the alternatives considered, and the consequences we accept. ADRs are short, dated and immutable: to change a decision, add a new ADR that supersedes the old one.

## When to write an ADR

Write one when a decision is:

- expensive or slow to reverse;
- likely to be questioned by a future maintainer;
- a choice between credible alternatives;
- a constraint on security, performance, cost or deployment.

Routine implementation details belong in code review, not ADRs.

## Status values

| Status | Meaning |
|---|---|
| Proposed | Under discussion; not yet binding |
| Accepted | Approved and in force |
| Superseded | Replaced by a later ADR |
| Deprecated | No longer relevant, but kept for history |

## Index

| ADR | Title | Status | Date |
|---|---|---|---|
| [0001](0001-modular-monolith-with-isolated-execution.md) | Modular monolith with isolated execution | Accepted | 2026-12-18 |
| [0002](0002-postgres-source-of-truth-and-outbox.md) | PostgreSQL as source of truth with a transactional outbox | Proposed | 2026-12-18 |
| [0003](0003-sandbox-isolation-tiers.md) | Sandbox isolation tiers and execution boundary | Proposed | 2026-12-18 |
| [0004](0004-model-gateway-and-provider-abstraction.md) | Model Gateway and provider abstraction | Proposed | 2026-12-18 |
| [0005](0005-evidence-and-verification-model.md) | Evidence, findings and verification result model | Proposed | 2026-12-18 |

## Template

Use [template.md](template.md). Number sequentially (`0002-...`), keep the title short, and link related ADRs.

## Review

Revisit an ADR when its assumptions stop holding — for example, when a measured scaling limit is reached or a security boundary changes. Record the review in the ADR or a superseding record; do not silently edit the original rationale.