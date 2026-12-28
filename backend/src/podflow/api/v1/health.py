from contextlib import asynccontextmanager

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from podflow.core.event_log import failure
from podflow.persistence.db.session import get_db

router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/live", response_model=HealthResponse)
def health_live() -> HealthResponse:
    """
    Liveness probe. Indicates if the application process is running.
    """
    return HealthResponse(status="ok")


@router.get("/ready", response_model=HealthResponse)
async def health_ready(response: Response) -> HealthResponse:
    """
    Readiness probe. Indicates if the application is ready to handle requests.
    Checks database connectivity.
    """
    try:
        async with asynccontextmanager(get_db)() as db:
            await db.execute(text("SELECT 1"))
        return HealthResponse(status="ok")
    except Exception as exc:
        failure("health.database.unavailable", exc)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="error")
