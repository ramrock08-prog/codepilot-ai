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


settings = Settings()
