"""Enrolment, derived progress, notebook and the learner dashboard."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, PermissionDenied
from app.core.security import utcnow
from app.models.assessment import LearnerCompetency, QuizAttempt
from app.models.curriculum import Lesson, Module, Programme
from app.models.learning import Enrollment, LearnerNote, LessonProgress
from app.schemas.learning import (
    CompetencyProgress,
    DashboardSummary,
    EnrollmentOut,
    NoteCreate,
    NoteUpdate,
    ProgressUpdateRequest,
)
from app.services import audit_service


def published_lesson_ids(db: Session, programme_id: uuid.UUID) -> list[uuid.UUID]:
    stmt = (
        select(Lesson.id)
        .join(Module, Lesson.module_id == Module.id)
        .where(
            Module.programme_id == programme_id,
            Module.is_published.is_(True),
            Lesson.is_published.is_(True),
        )
    )
    return list(db.scalars(stmt))


def get_enrollment(
    db: Session, *, user_id: uuid.UUID, programme_id: uuid.UUID
) -> Enrollment | None:
    return db.scalar(
        select(Enrollment).where(
            Enrollment.user_id == user_id, Enrollment.programme_id == programme_id
        )
    )


def list_enrollments(db: Session, user_id: uuid.UUID) -> list[Enrollment]:
    return list(
        db.scalars(
            select(Enrollment)
            .where(Enrollment.user_id == user_id)
            .order_by(Enrollment.enrolled_at.desc())
        )
    )


def enroll(
    db: Session,
    *,
    user_id: uuid.UUID,
    programme: Programme,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> tuple[Enrollment, bool]:
    existing = get_enrollment(db, user_id=user_id, programme_id=programme.id)
    if existing:
        return existing, False
    enrollment = Enrollment(user_id=user_id, programme_id=programme.id, status="active")
    db.add(enrollment)
    db.flush()
    audit_service.record(
        db,
        action="learning.enrolled",
        actor_id=actor_id or user_id,
        resource_type="programme",
        resource_id=programme.id,
        metadata={"user_id": str(user_id), "programme": programme.slug},
        request=request,
    )
    return enrollment, True


def compute_progress(db: Session, enrollment: Enrollment) -> dict[str, int]:
    lesson_ids = published_lesson_ids(db, enrollment.programme_id)
    completed = 0
    if lesson_ids:
        rows = db.scalars(
            select(LessonProgress.lesson_id).where(
                LessonProgress.enrollment_id == enrollment.id,
                LessonProgress.status == "completed",
                LessonProgress.lesson_id.in_(lesson_ids),
            )
        )
        completed = len(list(rows))
    total = len(lesson_ids)
    percent = int(round(completed / total * 100)) if total else 0
    return {"lessons_total": total, "lessons_completed": completed, "progress_percent": percent}


def enrollment_out(db: Session, enrollment: Enrollment) -> EnrollmentOut:
    progress = compute_progress(db, enrollment)
    return EnrollmentOut(
        id=enrollment.id,
        programme_id=enrollment.programme_id,
        programme_title=enrollment.programme.title if enrollment.programme else "",
        status=enrollment.status,
        enrolled_at=enrollment.enrolled_at,
        completed_at=enrollment.completed_at,
        **progress,
    )


def update_lesson_progress(
    db: Session,
    *,
    user_id: uuid.UUID,
    lesson: Lesson,
    data: ProgressUpdateRequest,
    request: Any = None,
) -> LessonProgress:
    module = db.get(Module, lesson.module_id)
    if module is None:
        raise NotFound("Lesson module not found.")
    programme = db.get(Programme, module.programme_id)
    if programme is None:
        raise NotFound("Programme not found.")
    enrollment, _ = enroll(db, user_id=user_id, programme=programme, request=request)

    row = db.scalar(
        select(LessonProgress).where(
            LessonProgress.enrollment_id == enrollment.id,
            LessonProgress.lesson_id == lesson.id,
        )
    )
    now = utcnow()
    if row is None:
        row = LessonProgress(
            enrollment_id=enrollment.id,
            lesson_id=lesson.id,
            status=data.status,
            started_at=now,
            completed_at=now if data.status == "completed" else None,
            last_block_position=data.last_block_position or 0,
        )
        db.add(row)
    else:
        if row.status != "completed":
            row.status = data.status
            if data.status == "completed":
                row.completed_at = now
        if data.last_block_position is not None:
            row.last_block_position = data.last_block_position
    row.time_spent_seconds = (row.time_spent_seconds or 0) + data.time_spent_seconds
    db.flush()

    progress = compute_progress(db, enrollment)
    if progress["lessons_total"] and progress["progress_percent"] >= 100:
        if enrollment.status != "completed":
            enrollment.status = "completed"
            enrollment.completed_at = now
            audit_service.record(
                db,
                action="learning.programme.completed",
                actor_id=user_id,
                resource_type="programme",
                resource_id=programme.id,
                metadata={"programme": programme.slug},
                request=request,
            )
    db.flush()
    return row


def _streak_days(db: Session, user_id: uuid.UUID) -> int:
    rows = db.scalars(
        select(LessonProgress.completed_at)
        .join(Enrollment, LessonProgress.enrollment_id == Enrollment.id)
        .where(Enrollment.user_id == user_id, LessonProgress.completed_at.is_not(None))
    )
    days = {dt.date() for dt in rows if dt is not None}
    streak = 0
    cursor = date.today()
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    if streak == 0 and (date.today() - timedelta(days=1)) in days:
        cursor = date.today() - timedelta(days=1)
        while cursor in days:
            streak += 1
            cursor -= timedelta(days=1)
    return streak


def dashboard(db: Session, user_id: uuid.UUID) -> DashboardSummary:
    enrollments = list_enrollments(db, user_id)
    outs = [enrollment_out(db, enrollment) for enrollment in enrollments]
    total = sum(out.lessons_total for out in outs)
    completed = sum(out.lessons_completed for out in outs)
    percent = int(round(completed / total * 100)) if total else 0

    latest_attempt = db.scalar(
        select(QuizAttempt)
        .where(QuizAttempt.user_id == user_id, QuizAttempt.status != "in_progress")
        .order_by(QuizAttempt.started_at.desc())
    )
    competency_rows = db.scalars(
        select(LearnerCompetency)
        .where(LearnerCompetency.user_id == user_id)
        .order_by(LearnerCompetency.score.desc())
    )
    competencies = [
        CompetencyProgress(
            code=row.competency.code,
            name=row.competency.name,
            domain=row.competency.domain,
            score=row.score,
            level=row.level,
            evidence_count=row.evidence_count,
        )
        for row in competency_rows
    ]
    return DashboardSummary(
        enrollments=outs,
        lessons_completed=completed,
        lessons_total=total,
        progress_percent=percent,
        latest_quiz_score=latest_attempt.percentage if latest_attempt else None,
        streak_days=_streak_days(db, user_id),
        competencies=competencies,
    )


# --- notebook -----------------------------------------------------------
def list_notes(db: Session, user_id: uuid.UUID) -> list[LearnerNote]:
    return list(
        db.scalars(
            select(LearnerNote)
            .where(LearnerNote.user_id == user_id)
            .order_by(LearnerNote.updated_at.desc())
        )
    )


def _owned_note(db: Session, note_id: uuid.UUID, user_id: uuid.UUID) -> LearnerNote:
    note = db.get(LearnerNote, note_id)
    if note is None:
        raise NotFound("Note not found.")
    if note.user_id != user_id:
        raise PermissionDenied("You can only access your own notes.")
    return note


def create_note(db: Session, user_id: uuid.UUID, data: NoteCreate) -> LearnerNote:
    note = LearnerNote(
        user_id=user_id,
        lesson_id=data.lesson_id,
        title=data.title,
        content=data.content,
    )
    db.add(note)
    db.flush()
    return note


def update_note(db: Session, note_id: uuid.UUID, user_id: uuid.UUID, data: NoteUpdate) -> LearnerNote:
    note = _owned_note(db, note_id, user_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(note, field, value)
    db.flush()
    return note


def delete_note(db: Session, note_id: uuid.UUID, user_id: uuid.UUID) -> None:
    note = _owned_note(db, note_id, user_id)
    db.delete(note)
    db.flush()

