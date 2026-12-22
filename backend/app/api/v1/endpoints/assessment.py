"""Assessment endpoints: quizzes, attempts, grading, competencies."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.models.assessment import QuizAttempt
from app.schemas.assessment import (
    AttemptOut,
    AttemptStartResponse,
    AttemptSubmitRequest,
    LearnerCompetencyOut,
    ManualGradeRequest,
    QuizDetail,
    QuizSummary,
)
from app.services import assessment_service, tutor_service

router = APIRouter(prefix="/assessments", tags=["assessments"])
grade_guard = [Depends(require_permissions("assessment:grade"))]


@router.get("/quizzes", response_model=list[QuizSummary])
def list_quizzes(db: DbSession, user: CurrentUser) -> list[QuizSummary]:
    quizzes = assessment_service.list_quizzes(
        db, include_unpublished=user.has_permission("curriculum:write")
    )
    return [assessment_service.quiz_summary(quiz) for quiz in quizzes]


@router.get("/quizzes/{quiz_id}", response_model=QuizDetail)
def get_quiz(quiz_id: uuid.UUID, db: DbSession, user: CurrentUser) -> QuizDetail:
    quiz = assessment_service.get_quiz(
        db, quiz_id, include_unpublished=user.has_permission("curriculum:write")
    )
    return assessment_service.quiz_detail(quiz)


@router.post(
    "/quizzes/{quiz_id}/attempts",
    response_model=AttemptStartResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_attempt(quiz_id: uuid.UUID, request: Request, db: DbSession, user: CurrentUser) -> AttemptStartResponse:
    quiz = assessment_service.get_quiz(db, quiz_id)
    response = assessment_service.start_attempt(db, user_id=user.id, quiz=quiz, request=request)
    db.commit()
    return response


@router.post("/attempts/{attempt_id}/submit", response_model=AttemptOut)
def submit_attempt(
    attempt_id: uuid.UUID,
    payload: AttemptSubmitRequest,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> AttemptOut:
    attempt = assessment_service.get_attempt(db, attempt_id, user_id=user.id)
    assessment_service.submit_attempt(db, attempt=attempt, answers=payload.answers, request=request)
    db.commit()
    quiz = assessment_service.get_quiz(db, attempt.quiz_id, include_unpublished=True)
    return assessment_service.attempt_out(attempt, quiz)


@router.get("/attempts/{attempt_id}", response_model=AttemptOut)
def get_attempt(attempt_id: uuid.UUID, db: DbSession, user: CurrentUser) -> AttemptOut:
    attempt = assessment_service.get_attempt(db, attempt_id)
    if attempt.user_id != user.id and not user.has_permission("assessment:read_all"):
        assessment_service.get_attempt(db, attempt_id, user_id=user.id)
    quiz = assessment_service.get_quiz(db, attempt.quiz_id, include_unpublished=True)
    return assessment_service.attempt_out(attempt, quiz)


@router.get("/attempts", response_model=list[AttemptOut])
def list_attempts(db: DbSession, user: CurrentUser) -> list[AttemptOut]:
    attempts = list(
        db.scalars(
            select(QuizAttempt)
            .where(QuizAttempt.user_id == user.id)
            .order_by(QuizAttempt.started_at.desc())
            .limit(50)
        )
    )
    out: list[AttemptOut] = []
    for attempt in attempts:
        quiz = assessment_service.get_quiz(db, attempt.quiz_id, include_unpublished=True)
        out.append(assessment_service.attempt_out(attempt, quiz))
    return out


@router.post("/attempts/{attempt_id}/grade", response_model=AttemptOut, dependencies=grade_guard)
def grade_answer(
    attempt_id: uuid.UUID,
    payload: ManualGradeRequest,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> AttemptOut:
    attempt = assessment_service.get_attempt(db, attempt_id)
    assessment_service.manual_grade(
        db,
        attempt=attempt,
        question_id=payload.question_id,
        data=payload,
        grader_id=user.id,
        request=request,
    )
    db.commit()
    quiz = assessment_service.get_quiz(db, attempt.quiz_id, include_unpublished=True)
    return assessment_service.attempt_out(attempt, quiz)


@router.post(
    "/attempts/{attempt_id}/questions/{question_id}/ai-proposal",
    response_model=AttemptOut,
    dependencies=grade_guard,
)
def ai_grading_proposal(
    attempt_id: uuid.UUID,
    question_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
) -> AttemptOut:
    """Store an advisory AI grading proposal. Awarded points are untouched."""
    from app.core.config import get_settings
    from app.core.errors import PermissionDenied

    if not user.has_permission("ai:use"):
        raise PermissionDenied("AI usage is not enabled for this account.")
    attempt = assessment_service.get_attempt(db, attempt_id)
    quiz = assessment_service.get_quiz(db, attempt.quiz_id, include_unpublished=True)
    question = next((q for q in quiz.questions if q.id == question_id), None)
    if question is None:
        from app.core.errors import NotFound

        raise NotFound("Question not found in this assessment.")
    answer = next((a for a in attempt.answers if a.question_id == question_id), None)
    response = answer.response if answer else {}
    answer_text = str(
        response.get("text") or response.get("code") or response.get("selected_index") or ""
    )
    points, feedback = tutor_service.propose_grade(
        db,
        user_id=user.id,
        question=question,
        answer_text=answer_text,
        settings=get_settings(),
    )
    assessment_service.set_ai_proposal(
        db,
        attempt=attempt,
        question_id=question_id,
        proposed_points=points,
        feedback=feedback,
    )
    db.commit()
    return assessment_service.attempt_out(attempt, quiz)


@router.get("/competencies", response_model=list[LearnerCompetencyOut])
def my_competencies(db: DbSession, user: CurrentUser) -> list[LearnerCompetencyOut]:
    return [
        LearnerCompetencyOut(
            competency_id=row.competency_id,
            code=row.competency.code,
            name=row.competency.name,
            domain=row.competency.domain,
            score=row.score,
            level=row.level,
            evidence_count=row.evidence_count,
        )
        for row in assessment_service.list_competencies(db, user.id)
    ]
