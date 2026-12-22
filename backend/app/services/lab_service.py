"""Coding laboratory service: rate limiting, sandbox invocation, run history."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import NotFound, PayloadTooLarge, PermissionDenied, RateLimited
from app.models.lab import CodeRun
from app.services import audit_service
from app.workers.executor import execute_python


def _runs_in_last_minute(db: Session, user_id: uuid.UUID) -> int:
    since = datetime.now(UTC) - timedelta(seconds=60)
    count = db.scalar(
        select(func.count())
        .select_from(CodeRun)
        .where(CodeRun.user_id == user_id, CodeRun.created_at >= since)
    )
    return int(count or 0)


def run_code(
    db: Session,
    *,
    user_id: uuid.UUID,
    code: str,
    lesson_id: uuid.UUID | None = None,
    stdin: str = "",
    language: str = "python",
    request: Any = None,
    settings: Settings | None = None,
) -> CodeRun:
    settings = settings or get_settings()
    if len(code) > settings.sandbox_max_source_chars:
        raise PayloadTooLarge(
            f"Code exceeds the {settings.sandbox_max_source_chars} character limit."
        )
    if _runs_in_last_minute(db, user_id) >= settings.sandbox_runs_per_minute:
        raise RateLimited(
            "Too many code runs in the last minute. Take a breath and try again shortly.",
            details={"limit_per_minute": settings.sandbox_runs_per_minute},
        )

    result = execute_python(code, stdin=stdin, settings=settings)
    run = CodeRun(
        user_id=user_id,
        lesson_id=lesson_id,
        language=language,
        source_code=code,
        stdin=stdin,
        status=result.status,
        stdout=result.stdout[: settings.sandbox_max_output_chars],
        stderr=result.stderr[: settings.sandbox_max_output_chars],
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        timed_out=result.timed_out,
    )
    db.add(run)
    db.flush()
    audit_service.record(
        db,
        action="lab.code_run",
        actor_id=user_id,
        resource_type="code_run",
        resource_id=run.id,
        metadata={
            "status": run.status,
            "duration_ms": run.duration_ms,
            "lesson_id": str(lesson_id) if lesson_id else None,
        },
        request=request,
    )
    return run


def list_runs(db: Session, user_id: uuid.UUID, *, limit: int = 20) -> list[CodeRun]:
    return list(
        db.scalars(
            select(CodeRun)
            .where(CodeRun.user_id == user_id)
            .order_by(CodeRun.created_at.desc())
            .limit(limit)
        )
    )


def get_run(db: Session, run_id: uuid.UUID, *, user_id: uuid.UUID | None = None) -> CodeRun:
    run = db.get(CodeRun, run_id)
    if run is None:
        raise NotFound("Code run not found.")
    if user_id is not None and run.user_id != user_id:
        raise PermissionDenied("This code run belongs to another learner.")
    return run
