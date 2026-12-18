# Contributing to CodePilot AI

## Development setup (Windows + WSL2, F: drive)

1. Install Python 3.12 and uv on `F:` (no C: drive usage for project artifacts).
2. Create the venv and install dev deps:
   ```powershell
   cd F:\codepilot-ai
   uv venv --python 3.12
   uv pip install --python .venv\Scripts\python.exe tree-sitter tree-sitter-python ruff pytest pytest-timeout pre-commit
   ```
3. Start local infra (PostgreSQL + Valkey) via WSL2 Docker:
   ```powershell
   wsl docker compose -f /mnt/f/codepilot-ai/docker-compose.yml up -d
   ```
4. Run checks:
   ```powershell
   .venv\Scripts\python.exe -m pytest -q
   .venv\Scripts\ruff.exe check .
   ```

## Conventions

- **Python 3.12**, managed with `uv`. All project files live on `F:`.
- **Layout**: `codepilot_ai/domain` (pure logic, no I/O), `codepilot_ai/application` (use cases), `codepilot_ai/infrastructure` (DB/queue/HTTP), `codepilot_ai/api`, `codepilot_ai/workers`, `codepilot_ai/sandbox_runner`.
- **Style**: Ruff for lint/format. Keep functions small, typed, and testable.
- **Tests**: pytest. New behavior needs a test. Prefer deterministic tests; no network in unit tests.
- **Commits**: small, focused, imperative subject (e.g. `core: add run state machine`).
- **Safety**: never log secrets; treat repo content and model output as untrusted; sandboxed execution has no DB creds or model keys.

## Pre-commit

```powershell
.venv\Scripts\python.exe -m pip install pre-commit  # or uv pip install ...
.venv\Scripts\pre-commit.exe install
```
