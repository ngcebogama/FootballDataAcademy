"""Learning endpoints: enrolment, progress, notebook and dashboard."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, status

from app.api.deps import CurrentUser, DbSession
from app.core.errors import NotFound
from app.schemas.common import StatusResponse
from app.schemas.learning import (
    DashboardSummary,
    EnrollmentOut,
    EnrollRequest,
    LessonProgressOut,
    NoteCreate,
    NoteOut,
    NoteUpdate,
    ProgressUpdateRequest,
)
from app.services import curriculum_service, learning_service

router = APIRouter(prefix="/learning", tags=["learning"])


@router.get("/dashboard", response_model=DashboardSummary)
def dashboard(db: DbSession, user: CurrentUser) -> DashboardSummary:
    return learning_service.dashboard(db, user.id)


@router.get("/enrollments", response_model=list[EnrollmentOut])
def list_enrollments(db: DbSession, user: CurrentUser) -> list[EnrollmentOut]:
    return [
        learning_service.enrollment_out(db, enrollment)
        for enrollment in learning_service.list_enrollments(db, user.id)
    ]


@router.post("/enroll", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
def enroll(payload: EnrollRequest, request: Request, db: DbSession, user: CurrentUser) -> EnrollmentOut:
    if payload.programme_slug:
        programme = curriculum_service.get_programme(db, slug=payload.programme_slug)
    elif payload.programme_id:
        programme = curriculum_service.get_programme(db, programme_id=payload.programme_id)
    else:
        raise NotFound("Provide programme_slug or programme_id.")
    enrollment, created = learning_service.enroll(
        db, user_id=user.id, programme=programme, actor_id=user.id, request=request
    )
    db.commit()
    return learning_service.enrollment_out(db, enrollment)


@router.put("/lessons/{lesson_id}/progress", response_model=LessonProgressOut)
def update_progress(
    lesson_id: uuid.UUID,
    payload: ProgressUpdateRequest,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> LessonProgressOut:
    lesson = curriculum_service.get_lesson(db, lesson_id)
    row = learning_service.update_lesson_progress(
        db, user_id=user.id, lesson=lesson, data=payload, request=request
    )
    db.commit()
    return LessonProgressOut.model_validate(row)


@router.get("/notes", response_model=list[NoteOut])
def list_notes(db: DbSession, user: CurrentUser) -> list[NoteOut]:
    return [NoteOut.model_validate(note) for note in learning_service.list_notes(db, user.id)]


@router.post("/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, db: DbSession, user: CurrentUser) -> NoteOut:
    note = learning_service.create_note(db, user.id, payload)
    db.commit()
    return NoteOut.model_validate(note)


@router.patch("/notes/{note_id}", response_model=NoteOut)
def update_note(note_id: uuid.UUID, payload: NoteUpdate, db: DbSession, user: CurrentUser) -> NoteOut:
    note = learning_service.update_note(db, note_id, user.id, payload)
    db.commit()
    return NoteOut.model_validate(note)


@router.delete("/notes/{note_id}", response_model=StatusResponse)
def delete_note(note_id: uuid.UUID, db: DbSession, user: CurrentUser) -> StatusResponse:
    learning_service.delete_note(db, note_id, user.id)
    db.commit()
    return StatusResponse(status="ok", detail="Note deleted.")
