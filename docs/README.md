# CodePilot AI Documentation

> **Phase 1 — architecture and design.** Documents marked *planned* do not exist yet.

## Document map

| Document | Purpose | Status |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System context, components, data flow and guiding principles | Draft (Phase 1) |
| [adr/](adr/README.md) | Architecture Decision Records and their rationale | Active — ADR-001 accepted, ADR-002–005 proposed |
| [THREAT_MODEL.md](THREAT_MODEL.md) | Threat model, trust boundaries and security controls | Draft v1 (Phase 1) |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Entity model, relationships, indexes and migration policy | Draft (Phase 1) |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | API contracts, errors, pagination, SSE and examples | Draft (Phase 1) |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Chronological record of work, decisions and open questions | Active |
| SECURITY.md | Security policy, disclosure process and controls | Planned |
| TESTING.md | Test strategy, fixtures and quality gates | Planned (Phase 3) |
| PERFORMANCE.md | Benchmark methodology and measured results | Planned (Phase 9) |
| INTERVIEW_PREPARATION.md | Concepts, trade-offs and interview question bank | Planned |
| CONTRIBUTING.md | Development workflow and review standards | Planned (Phase 2) |

## Documentation rules

1. **Decisions get an ADR.** If a choice is expensive to reverse, record the context, alternatives and consequences.
2. **ADRs are append-only.** To change a decision, write a new ADR that supersedes the old one. Do not rewrite history.
3. **Claims require evidence.** Performance, correctness and security statements must reference a benchmark, test or threat-model entry.
4. **No secrets.** Never commit API keys, tokens, passwords or private repository content.
5. **Docs move with code.** A change that alters behaviour updates the relevant document in the same pull request.
6. **Write for a future maintainer.** Explain *why*, not only *what*.

## Current phase

Phase 1: architecture and technology selection.

Exit criteria:

- Architecture approved and recorded in ADRs.
- Threat model v1 reviewed.
- Initial entity-relationship diagram and API contract drafted.
- Validation spikes completed for the riskiest assumptions.
- No product code beyond throwaway spike code.