# ---- Frontend build ----
FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- Runtime ----
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY codepilot_ai ./codepilot_ai
COPY alembic ./alembic
COPY alembic.ini ./
RUN pip install --no-cache-dir . ruff bandit \
    && useradd --create-home --uid 10001 codepilot

COPY --from=frontend /frontend/dist ./frontend/dist

USER codepilot
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn codepilot_ai.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
