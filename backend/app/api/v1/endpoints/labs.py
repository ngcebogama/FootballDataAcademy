"""Coding laboratory endpoints: run code in the sandbox and request AI code review."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.core.errors import PermissionDenied
from app.schemas.lab import CodeReviewResponse, CodeRunOut, CodeRunRequest
from app.services import curriculum_service, lab_service, tutor_service

router = APIRouter(prefix="/labs", tags=["labs"])
lab_guard = [Depends(require_permissions("lab:run"))]


@router.post("/runs", response_model=CodeRunOut, status_code=status.HTTP_201_CREATED, dependencies=lab_guard)
def run_code(payload: CodeRunRequest, request: Request, db: DbSession, user: CurrentUser) -> CodeRunOut:
    run = lab_service.run_code(
        db,
        user_id=user.id,
        code=payload.code,
        lesson_id=payload.lesson_id,
        stdin=payload.stdin,
        language=payload.language,
        request=request,
    )
    db.commit()
    return CodeRunOut.model_validate(run)


@router.get("/runs", response_model=list[CodeRunOut])
def list_runs(db: DbSession, user: CurrentUser, limit: int = 20) -> list[CodeRunOut]:
    return [
        CodeRunOut.model_validate(run)
        for run in lab_service.list_runs(db, user.id, limit=max(1, min(limit, 100)))
    ]


@router.get("/runs/{run_id}", response_model=CodeRunOut)
def get_run(run_id: uuid.UUID, db: DbSession, user: CurrentUser) -> CodeRunOut:
    run = lab_service.get_run(db, run_id, user_id=user.id)
    return CodeRunOut.model_validate(run)


@router.post("/runs/{run_id}/review", response_model=CodeReviewResponse)
def review_run(run_id: uuid.UUID, db: DbSession, user: CurrentUser) -> CodeReviewResponse:
    if not user.has_permission("ai:use"):
        raise PermissionDenied("AI usage is not enabled for this account.")
    run = lab_service.get_run(db, run_id, user_id=user.id)
    lesson = (
        curriculum_service.get_lesson(db, run.lesson_id, include_unpublished=True)
        if run.lesson_id
        else None
    )
    result = tutor_service.review_code(db, user_id=user.id, code_run=run, lesson=lesson)
    db.commit()
    return CodeReviewResponse(**result)
