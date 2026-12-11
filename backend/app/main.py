import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import platform_sso
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.errors import register_exception_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="REST API for My Calendar — personal & professional calendar management.",
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    # WorkflowHub Platform SSO: /api/auth/platform-config and /api/auth/platform-session.
    app.include_router(platform_sso.router, prefix="/api")
    return app


app = create_app()
