from fastapi import FastAPI

from codepilot_ai.api.routes.admin import router as admin_router
from codepilot_ai.api.routes.health import router as health_router
from codepilot_ai.api.routes.runs import org_runs_router
from codepilot_ai.api.routes.runs import router as runs_router
from codepilot_ai.config import settings


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.include_router(health_router)
    app.include_router(runs_router, prefix="/api/v1")
    app.include_router(org_runs_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    return app


app = create_app()
