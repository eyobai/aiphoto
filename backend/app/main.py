import logging

from fastapi import FastAPI

from app.api.v1 import health
from app.api.v1.router import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    app = FastAPI(
        title="AI Photo API",
        version="0.1.0",
        docs_url="/docs" if settings.env != "production" else None,
    )
    app.include_router(health.router)
    app.include_router(api_router)
    return app


app = create_app()
