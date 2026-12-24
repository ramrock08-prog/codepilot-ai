# Deploying CodePilot AI

## Local development

### SQLite quick start (lightweight)

With Python 3.12, the virtual environment active, and `uv pip install -e ".[dev]"` completed:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
New-Item -ItemType Directory -Force tmp | Out-Null
$env:CODEPILOT_DATABASE_URL = "sqlite+aiosqlite:///./tmp/dev.db"
$env:CODEPILOT_DATABASE_URL_SYNC = "sqlite:///./tmp/dev.db"
python -m alembic upgrade head
python -m uvicorn codepilot_ai.api.main:app --port 8000
```

**Linux/macOS:**

```bash
cp .env.example .env
mkdir -p tmp
export CODEPILOT_DATABASE_URL="sqlite+aiosqlite:///./tmp/dev.db"
export CODEPILOT_DATABASE_URL_SYNC="sqlite:///./tmp/dev.db"
python -m alembic upgrade head
python -m uvicorn codepilot_ai.api.main:app --port 8000
```

Build the dashboard once so FastAPI can serve it from `frontend/dist`:

```bash
cd frontend
npm ci
npm run build
cd ..
```

Open <http://127.0.0.1:8000>. Default API key: `dev-api-key`. Interactive API
docs: <http://127.0.0.1:8000/docs>.

### PostgreSQL + Valkey on the host

1. Start the infrastructure services from `docker-compose.yml`:

   ```bash
   docker compose up -d postgres valkey
   ```

   If Docker runs inside WSL2, run the same command from the repository
   directory inside WSL (for example under `/mnt/<drive>/codepilot-ai`).

2. If localhost forwarding to WSL is unavailable, point the database URLs at
   the WSL address printed by `wsl -d Ubuntu -- hostname -I`:

   ```powershell
   $env:CODEPILOT_DATABASE_URL = "postgresql+asyncpg://codepilot:changeme@<wsl-ip>:5432/codepilot"
   $env:CODEPILOT_DATABASE_URL_SYNC = "postgresql+psycopg://codepilot:changeme@<wsl-ip>:5432/codepilot"
   ```

3. Apply migrations and start the API:

   ```bash
   python -m alembic upgrade head
   python -m uvicorn codepilot_ai.api.main:app --port 8000
   ```

4. Ollama local models:

   ```bash
   ollama pull llama3.2
   ollama serve
   ```

### Local all-in-one container

`docker compose up --build` builds the multi-stage image (Node 22 frontend +
Python 3.12 runtime) and runs it with PostgreSQL 17 and Valkey 7.2. Because
containers have no Docker daemon, the compose file sets
`CODEPILOT_SANDBOX_BACKEND=paizaio` for the app container and points Ollama at
`host.docker.internal:11434`.

> **Verification note:** the Docker image build was verified locally with WSL2
> Docker. The runtime image installs runtime dependencies only (`aiosqlite` is a
> development dependency), so it is intended for PostgreSQL deployments. The
> full Compose stack was not started end-to-end during verification.

## Public demo on Render

**Current deployment:** <https://codepilot-ai-y0ts.onrender.com> (free Docker
web service, free PostgreSQL database `codepilot-db`, region Oregon).

`render.yaml` defines:

- a free **web service** built from `Dockerfile`, health check `/healthz`;
- a free **PostgreSQL** database wired into `DATABASE_URL` (the app converts it
  to asyncpg/psycopg URLs automatically);
- `CODEPILOT_SANDBOX_BACKEND=paizaio` because Render containers have no Docker
  daemon (every result is labelled `backend="paizaio"`);
- `CODEPILOT_AI_PROVIDER=gemini`,
  `CODEPILOT_DEFAULT_AI_POLICY=external_allowed`, and
  `CODEPILOT_DEFAULT_ALLOWED_PROVIDERS=gemini`;
- `CODEPILOT_API_KEY=dev-api-key` for the demo; rotate it before sharing the
  deployment publicly.

Steps:

1. Push this repository to GitHub (`ramrock08-prog/codepilot-ai`).
2. In Render: **New → Blueprint**, select the repo, apply `render.yaml`.
3. When prompted for `CODEPILOT_GEMINI_API_KEY` (`sync: false`), paste a Gemini
   API key. The blueprint defaults the deployment to Gemini with external
   providers allowlisted, so AI actions work on the public instance without a
   local Ollama server.
4. Render assigns a URL such as `https://codepilot-ai.onrender.com`. The
   dashboard uses `/api/v1` on the same origin and the demo key `dev-api-key`
   (change `CODEPILOT_API_KEY` and the key in the dashboard settings for a real
   deployment).

### Tradeoffs on the public instance

| Concern | Local default | Public Render demo |
| --- | --- | --- |
| Sandbox | Hardened Docker container (`backend="docker"`, Tier 0) | Remote PaizaIO (`backend="paizaio"`) because Render containers have no Docker daemon |
| AI provider | Ollama local (`llama3.2:latest`) | Gemini OpenAI-compatible API (external, allowlisted by default policy) |
| Data | Stays on the machine | Code snippets and prompts are sent to PaizaIO / Gemini; do not use for private repositories |
| Valkey | Available in docker-compose | Optional; `/healthz` is used for Render health checks, `/readyz` reports `valkey: optional_unavailable` without it and still returns 200 when the database is healthy |

`gVisor` (Tier 1) can be enabled on a dedicated Linux host with
`CODEPILOT_SANDBOX_RUNTIME=runsc`; the runner passes `--runtime runsc` and fails
closed with `sandbox_unavailable` if the runtime is missing. It is not tested on
WSL2.
