import os

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CODEPILOT_", env_file=".env", extra="ignore")

    app_name: str = "CodePilot AI"
    environment: str = "dev"
    log_level: str = "INFO"

    # Database (control plane). Default matches docker-compose.yml.
    database_url: str = "postgresql+asyncpg://codepilot:changeme@localhost:5432/codepilot"
    database_url_sync: str = "postgresql+psycopg://codepilot:changeme@localhost:5432/codepilot"

    # Valkey/Redis-compatible queue/cache.
    valkey_url: str = "redis://localhost:6379/0"

    # Auth (dev-only default; override in real env).
    api_key: str = "dev-api-key"
    default_tenant_slug: str = "local"

    # Worker/outbox
    outbox_poll_interval_seconds: float = 1.0
    outbox_batch_size: int = 50

    # Model gateway (Phase 7). Ollama is the local, default provider.
    ai_provider: str = "ollama"
    ai_fallback_provider: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:latest"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "llama-3.3-70b-versatile"
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    gemini_model: str = "gemini-3.5-flash-lite"
    default_ai_policy: str = "local_only"
    default_allowed_providers: str = ""
    ai_timeout_seconds: float = 120.0
    ai_max_repair_attempts: int = 2
    ai_max_calls_per_request: int = 8
    ai_max_tokens_per_request: int = 60000
    ai_max_prompt_chars: int = 60000

    # Sandbox runner (Phases 6, 8, 12). Tier 0 Docker by default.
    sandbox_backend: str = "docker"  # "docker" (local / Tier 0-1) or "paizaio" (remote demo)
    paiza_url: str = "https://api.paiza.io"
    paiza_language: str = "python3"
    wandbox_url: str = "https://wandbox.org"
    wandbox_compiler: str = "cpython-3.12.16"
    sandbox_runtime: str = ""  # e.g. "runsc" for Tier 1 gVisor hosts
    sandbox_image: str = "python:3.12-slim"
    sandbox_wsl_distro: str = "Ubuntu"
    sandbox_memory: str = "256m"
    sandbox_cpus: str = "0.5"
    sandbox_pids_limit: int = 64
    sandbox_output_limit_bytes: int = 1024 * 1024

    # Observability / frontend
    serve_frontend: bool = False
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _normalise_database_url(self) -> "Settings":
        """Accept a standard DATABASE_URL (Render/Railway style) as well."""
        if os.environ.get("CODEPILOT_DATABASE_URL"):
            return self
        raw = os.environ.get("DATABASE_URL")
        if not raw:
            return self
        url = raw.strip()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            rest = url[len("postgresql://") :]
            self.database_url = f"postgresql+asyncpg://{rest}"
            self.database_url_sync = f"postgresql+psycopg://{rest}"
        return self


settings = Settings()
