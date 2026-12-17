# Development Log

Chronological record of engineering work, decisions and open questions. This is not a replacement for ADRs; it captures the day-to-day context around them.

## 2026-12-18 — Phase 0/1 setup

### Environment

- Windows development machine, 16 GB RAM, 12 logical CPUs, NVIDIA RTX 2050 with 4 GB VRAM.
- WSL2 2.5.10 with Ubuntu 24.04.3 LTS.
- Ubuntu virtual disk moved from `C:` to `F:\WSL\Ubuntu\ext4.vhdx`; home files and Miniconda preserved. Backup at `F:\WSL\ubuntu-backup-before-move.tar` (4.13 GB) retained temporarily.
- Docker Engine 29.10.2 and Docker Compose v5.8.1 installed inside Ubuntu; `hello-world` verified as the normal user.
- Docker data lives in `/var/lib/docker` inside the WSL virtual disk on `F:`.
- `.wslconfig` limits WSL to 8 GB RAM, 8 CPUs and 2 GB swap. It remains on `C:` because WSL requires it in the Windows user profile; it contains no project data.
- Sparse VHD is disabled by WSL due to a reported corruption risk; not forced. Disk usage will be monitored.
- Project path chosen by the owner: `F:\codepilot-ai`. (`F:\PROJECTS` was renamed to `F:\hardware_PROJECTS`; it was not modified.)

### Completed

- Initialized the repository with documentation only.
- Added `README.md`, `.gitignore`, `.editorconfig` and `.gitattributes`.
- Added `docs/ARCHITECTURE.md` (draft), documentation index, ADR index and ADR template.
- Wrote and accepted `ADR-001: Modular monolith with isolated execution`.

### Decisions

- Python-only v1; other languages arrive through analyzer adapters.
- Modular monolith with separate API, worker and sandbox-runner processes.
- PostgreSQL is the source of truth; the queue only delivers work (to be formalised in ADR-002).
- Sandbox runner has no database or model credentials (to be detailed in ADR-003).
- Local-first AI with model-provider abstraction; external APIs are optional and policy-controlled.

### Open questions

- Exact sandbox runtime for local development versus public multi-tenant deployment.
- Dependency installation strategy for projects with native build steps.
- Data-retention policy for snapshots, logs and prompts.
- Minimum API contract for the dashboard and future CLI.
- Which retrieval signals improve localisation, measured rather than assumed.

### Next

- ADR-002: PostgreSQL as source of truth with transactional outbox.
- ADR-003: sandbox isolation tiers and threat model.
- Draft `THREAT_MODEL.md`, the initial ERD and the API contract.
- Run the three Phase 1 validation spikes.