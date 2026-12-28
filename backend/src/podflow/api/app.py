from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from podflow.api.access_logs import install_access_log_filters
from podflow.api.request_logging import TRACE_HEADER, RequestLoggingMiddleware
from podflow.api.v1.health import router as health_router
from podflow.api.v1.knowledge_exports import router as knowledge_exports_router
from podflow.api.v1.knowledge_runs import router as knowledge_router
from podflow.api.v1.resource_extraction import router as extraction_router
from podflow.api.v1.workflows import router as workflows_router
from podflow.core.config import get_settings
from podflow.core.event_log import configure_event_logging

_SHARE_PATH_PREFIX = "/api/v1/shares/"
_SHARE_NO_CACHE_HEADERS = {
    "Cache-Control": "private, no-store, no-cache, max-age=0, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
    "Surrogate-Control": "no-store",
}


def create_app() -> FastAPI:
    """
    Factory pattern to create and configure the FastAPI application.
    """
    install_access_log_filters()
    settings = get_settings()
    configure_event_logging(settings.log_level)
    app = FastAPI(
        title="PodFlow API",
        description="PodFlow backend API and knowledge engine",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.app_url.rstrip("/")],
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["Content-Disposition", TRACE_HEADER],
    )

    # Register API v1 routers
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(workflows_router)
    app.include_router(extraction_router)
    app.include_router(knowledge_router)
    app.include_router(knowledge_exports_router)

    @app.middleware("http")
    async def prevent_share_caching(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(_SHARE_PATH_PREFIX):
            response.headers.update(_SHARE_NO_CACHE_HEADERS)
        return response

    return app
