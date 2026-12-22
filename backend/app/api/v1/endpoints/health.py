"""Health and meta endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.ai.provider import get_provider
from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.security import utcnow
from app.schemas.common import ApiInfo, HealthResponse, StatusResponse

router = APIRouter(tags=["system"])


@router.get("/health/live", response_model=StatusResponse)
def liveness() -> StatusResponse:
    return StatusResponse(status="ok", detail="API process is running.")


@router.get("/health/ready", response_model=HealthResponse)
def readiness(db: DbSession) -> HealthResponse:
    settings = get_settings()
    database_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - report degraded rather than crash
        database_status = "unavailable"
    provider = get_provider(settings)
    return HealthResponse(
        status="ok" if database_status == "ok" else "degraded",
        database=database_status,
        version=settings.api_version,
        ai_provider=provider.name,
        time=utcnow(),
    )


@router.get("/meta", response_model=ApiInfo)
def meta() -> ApiInfo:
    settings = get_settings()
    return ApiInfo(name=settings.app_name, version=settings.api_version, environment=settings.environment)
