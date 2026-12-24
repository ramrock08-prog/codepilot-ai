# Contributing to CodePilot AI

## Development setup

1. Install Python 3.12, `uv`, Node.js 22, and Docker Engine (inside WSL2 on
   Windows, or directly on Linux/macOS).
2. Create the virtual environment and install development dependencies:

   ```bash
   uv venv --python 3.12
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   uv pip install -e ".[dev]"
   ```

3. Install frontend dependencies:

   ```bash
   cd frontend
   npm ci
   cd ..
   ```

4. Start local infrastructure (PostgreSQL 17 + Valkey 7.2) with Docker Compose
   when you need the full stack:

   ```bash
   docker compose up -d postgres valkey
   ```

   If Docker runs inside WSL2, run the command from the repository directory
   inside WSL.

5. Apply migrations and run the API:

   ```bash
   python -m alembic upgrade head
   python -m uvicorn codepilot_ai.api.main:app --port 8000
   ```

   For a lightweight SQLite setup, see
   [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md#sqlite-quick-start-lightweight).

## Conventions

- **Python 3.12**, managed with `uv`.
- **Layout**: `codepilot_ai/domain` (pure logic, no I/O),
  `codepilot_ai/application` (use cases), `codepilot_ai/infrastructure`
  (database/queue/HTTP), `codepilot_ai/api`, `codepilot_ai/workers`,
  `codepilot_ai/sandbox_runner`.
- **Style**: Ruff for lint and formatting. Keep functions small, typed, and
  testable.
- **Tests**: pytest. New behavior needs a test. Prefer deterministic tests; no
  network in unit tests.
- **Commits**: small, focused, imperative subjects (for example
  `core: add run state machine`).
- **Safety**: never log secrets; treat repository content and model output as
  untrusted; sandboxed execution has no database credentials or model keys.
- **Docs move with code**: update the relevant document in the same change.

## Testing expectations

Run the default backend suite and lint:

```bash
python -m pytest -q
python -m ruff check .
```

Expected baseline in the current repository state:

- **68 passed, 2 skipped** by default. The two skips are the PostgreSQL outbox
  integration test (`CODEPILOT_RUN_DB_TESTS=1`) and the Docker sandbox
  integration test (`CODEPILOT_RUN_SANDBOX_TESTS=1`).
- With Docker available:
  `CODEPILOT_RUN_SANDBOX_TESTS=1 python -m pytest codepilot_ai/tests/test_sandbox.py -q`
  runs all 5 sandbox tests.
- CI enables `CODEPILOT_RUN_DB_TESTS=1` against its PostgreSQL and Valkey
  service containers.

Frontend checks:

```bash
cd frontend
npm run lint
npm run build
```

Additional expectations:

- Add regression tests for bug fixes.
- Keep model calls out of unit tests; mock providers or use the Model Gateway
  test doubles.
- Do not add tests that depend on a live external provider or private
  credentials.
- Benchmark or performance claims must reference an executed run and the
  methodology in `docs/BENCHMARK_RESULTS.md`.

## Pull request requirements

- Clear description of the problem, approach, and trade-offs.
- Tests and checks run, with results.
- Updated documentation and ADR when a decision changes.
- No unrelated refactors in the same change.
- No secrets, `.env` files, private code, generated databases, or artifacts.

## Security and secret-handling expectations

Never commit or expose:

- `.env` files, `CODEPILOT_GEMINI_API_KEY`, `CODEPILOT_GROQ_API_KEY`, or
  `CODEPILOT_API_KEY` values used in real deployments
- private repository content, prompts containing user code, or model outputs
  that include secrets
- database dumps, generated `tmp/` files, or local artifacts
- `frontend/node_modules/`, `frontend/dist/`, or `.venv/`

Additional rules:

- The default `dev-api-key` is for local development only; real deployments
  must rotate `CODEPILOT_API_KEY`.
- External model providers stay blocked under the default `local_only` tenant
  policy. Do not bypass the policy gate.
- Sandboxed execution must remain isolated: no network, read-only filesystem,
  dropped capabilities, non-root user, and resource limits.
- Do not weaken the gVisor fail-closed behavior or silently downgrade sandbox
  isolation.
- The public Render demo sends code to PaizaIO and Gemini; do not use it for
  private repositories.
- If you discover a security vulnerability, report it privately to the
  repository maintainer rather than opening a public issue with exploit details.

## Pre-commit

```bash
pre-commit install
pre-commit run --all-files
```

## Related documents

- [`README.md`](README.md) — project overview and setup.
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — local, Docker, and Render
  deployment.
- [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) — phase
  status and known limitations.
- [`docs/README.md`](docs/README.md) — documentation map and rules.
