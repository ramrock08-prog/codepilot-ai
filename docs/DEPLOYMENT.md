# Deploying CodePilot AI

## Local (Windows + WSL2 Docker)

1. Start infrastructure (already included in `docker-compose.yml`):
   ```powershell
   wsl -d Ubuntu -- docker compose -f /mnt/f/codepilot-ai/docker-compose.yml up -d postgres valkey
   ```
2. Point Alembic/app at PostgreSQL. On Windows, WSL publishes ports on the WSL
   IP (`wsl -d Ubuntu -- hostname -I`) when localhost forwarding is unavailable:
   ```powershell
   $env:CODEPILOT_DATABASE_URL = "postgresql+asyncpg://codepilot:changeme@172.22.48.90:5432/codepilot"
   $env:CODEPILOT_DATABASE_URL_SYNC = "postgresql+psycopg://codepilot:changeme@172.22.48.90:5432/codepilot"
   .\.venv\Scripts\alembic.exe upgrade head
   ```
3. Build the dashboard once: `cd frontend; & F:\Tools\nodejs\npm.cmd run build`.
4. Run the API (it serves `frontend/dist` automatically when present):
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn codepilot_ai.api.main:app --port 8000
   ```
5. Open <http://127.0.0.1:8000>. Default API key: `dev-api-key`.
6. Ollama local models: `ollama pull llama3.2` and keep `ollama serve` running.

### Local all-in-one container

`docker compose up --build` builds the multi-stage image (Node frontend + Python
runtime) and runs it with PostgreSQL and Valkey. Because containers have no Docker
daemon, the compose file sets `CODEPILOT_SANDBOX_BACKEND=paizaio` for the container.

## Public demo on Render

**Current deployment:** <https://codepilot-ai-y0ts.onrender.com> (free Docker web service
`srv-dcmnbr3tqb8s73adva9g`, free Postgres `codepilot-db`, region Oregon). Verified
end-to-end on the public URL: sandbox execution via PaizaIO, Gemini RCA, `/solve`
returned `verified` on attempt 1 and the run moved to `succeeded`.

`render.yaml` defines:

- a free **web service** built from `Dockerfile`, health check `/healthz`
- a free **PostgreSQL** database wired into `DATABASE_URL` (the app converts it to
  asyncpg/psycopg URLs automatically)

Steps:

1. Push this repository to GitHub (`ramrock08-prog/codepilot-ai`).
2. In Render: **New → Blueprint**, select the repo, apply `render.yaml`.
3. When prompted for `CODEPILOT_GEMINI_API_KEY` (`sync: false`), paste a Gemini API
   key. The blueprint defaults the deployment to `CODEPILOT_AI_PROVIDER=gemini`,
   `CODEPILOT_DEFAULT_AI_POLICY=external_allowed` and
   `CODEPILOT_DEFAULT_ALLOWED_PROVIDERS=gemini`, so AI actions work on the public
   instance without a local Ollama server.
4. Render assigns a URL such as `https://codepilot-ai.onrender.com`. The dashboard
   uses `/api/v1` on the same origin and the demo key `dev-api-key` (change
   `CODEPILOT_API_KEY` and the key in the dashboard settings for a real deployment).

### Tradeoffs on the public instance

| Concern | Local default | Public Render demo |
|---|---|---|
| Sandbox | Hardened Docker container (`backend="docker"`, Tier 0) | Remote PaizaIO (`backend="paizaio"`) because Render containers have no Docker daemon |
| AI provider | Ollama local (`llama3.2:latest`) | Gemini OpenAI-compatible API (external, allowlisted by default policy) |
| Data | Stays on the machine | Code snippets and prompts are sent to PaizaIO / Gemini; do not use for private repositories |
| Valkey | Available in docker-compose | Optional; `/healthz` is used for Render health checks, `/readyz` reports `valkey: optional_unavailable` without it and still returns 200 when the database is healthy |

`gVisor` (Tier 1) can be enabled on a dedicated Linux host with
`CODEPILOT_SANDBOX_RUNTIME=runsc`; the runner passes `--runtime runsc` and fails
closed with `sandbox_unavailable` if the runtime is missing. It is not tested on WSL2.
