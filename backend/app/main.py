"""FastAPI application factory: middleware, error envelope, routers."""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError, error_envelope
from app.core.logging import configure_logging, get_logger, request_id_var, user_id_var

logger = get_logger("sfd.api")

REPO_ROOT = Path(__file__).resolve().parents[2]
LEGACY_DASHBOARD = REPO_ROOT / "SFD_Football_Data_Academy.html"

_HTTP_CODES = {
    400: "bad_request",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
}


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.validate_runtime()

    app = FastAPI(
        title=settings.app_name,
        version=settings.api_version,
        description=(
            "Backend API for the SFD Football Data Academy. Modular monolith: identity, "
            "curriculum, learning, assessment, AI tutor, coding lab, datasets, portfolio, audit."
        ),
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        user_token = user_id_var.set(None)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
            user_id_var.reset(user_token)
        duration_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        logger.info(
            "http.request",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                }
            },
        )
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(
                exc.code, exc.message, details=exc.details, request_id=request_id_var.get()
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(error.get("loc", [])), "msg": error.get("msg", ""), "type": error.get("type")}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=error_envelope(
                "validation_error",
                "Request validation failed.",
                details=details,
                request_id=request_id_var.get(),
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(
                code, str(exc.detail), request_id=request_id_var.get()
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("http.unhandled_exception")
        return JSONResponse(
            status_code=500,
            content=error_envelope(
                "internal_error",
                "An unexpected error occurred. Quote the request id when contacting support.",
                request_id=request_id_var.get(),
            ),
        )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "name": settings.app_name,
            "version": settings.api_version,
            "environment": settings.environment,
            "api": settings.api_v1_prefix,
            "docs": "/docs",
            "legacy_dashboard": "/legacy",
        }

    if LEGACY_DASHBOARD.exists():

        @app.get("/legacy", include_in_schema=False)
        def legacy_dashboard() -> FileResponse:
            return FileResponse(LEGACY_DASHBOARD, media_type="text/html")

    return app


app = create_app()
