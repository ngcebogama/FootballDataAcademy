"""Assessment engine: attempts, authoritative grading and competency evidence."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, InvalidState, NotFound
from app.core.security import utcnow
from app.models.assessment import (
    LearnerCompetency,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    QuizQuestion,
    competency_level,
)
from app.schemas.assessment import (
    AnswerSubmission,
    AttemptAnswerOut,
    AttemptOut,
    AttemptStartResponse,
    ManualGradeRequest,
    QuestionPublic,
    QuizDetail,
    QuizSummary,
)
from app.services import audit_service

_NON_WORD = re.compile(r"[^a-z0-9\s]+")


def list_quizzes(db: Session, *, include_unpublished: bool = False) -> list[Quiz]:
    stmt = select(Quiz).order_by(Quiz.position, Quiz.title)
    if not include_unpublished:
        stmt = stmt.where(Quiz.is_published.is_(True))
    return list(db.scalars(stmt))


def get_quiz(db: Session, quiz_id: uuid.UUID, *, include_unpublished: bool = False) -> Quiz:
    quiz = db.get(Quiz, quiz_id)
    if quiz is None or (not include_unpublished and not quiz.is_published):
        raise NotFound("Quiz not found.")
    return quiz


def question_public(question: QuizQuestion) -> QuestionPublic:
    return QuestionPublic(
        id=question.id,
        kind=question.kind,
        prompt=question.prompt,
        options=list(question.options or []),
        points=question.points,
        position=question.position,
    )


def quiz_summary(quiz: Quiz) -> QuizSummary:
    return QuizSummary(
        id=quiz.id,
        slug=quiz.slug,
        title=quiz.title,
        description=quiz.description,
        kind=quiz.kind,
        lesson_id=quiz.lesson_id,
        programme_id=quiz.programme_id,
        passing_percentage=quiz.passing_percentage,
        max_attempts=quiz.max_attempts,
        question_count=len(quiz.questions),
    )


def quiz_detail(quiz: Quiz) -> QuizDetail:
    return QuizDetail(
        **quiz_summary(quiz).model_dump(),
        questions=[question_public(q) for q in quiz.questions],
    )


def attempts_used(db: Session, *, user_id: uuid.UUID, quiz_id: uuid.UUID) -> int:
    count = db.scalar(
        select(func.count())
        .select_from(QuizAttempt)
        .where(QuizAttempt.user_id == user_id, QuizAttempt.quiz_id == quiz_id)
    )
    return int(count or 0)


def start_attempt(
    db: Session,
    *,
    user_id: uuid.UUID,
    quiz: Quiz,
    enrollment_id: uuid.UUID | None = None,
    request: Any = None,
) -> AttemptStartResponse:
    existing = db.scalar(
        select(QuizAttempt).where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.quiz_id == quiz.id,
            QuizAttempt.status == "in_progress",
        )
    )
    used = attempts_used(db, user_id=user_id, quiz_id=quiz.id)
    if existing is None:
        if used >= quiz.max_attempts:
            raise InvalidState(
                f"Maximum attempts ({quiz.max_attempts}) reached for this assessment."
            )
        existing = QuizAttempt(
            quiz_id=quiz.id,
            user_id=user_id,
            enrollment_id=enrollment_id,
            status="in_progress",
            max_score=sum(q.points for q in quiz.questions),
        )
        db.add(existing)
        db.flush()
        used += 1
    return AttemptStartResponse(
        attempt_id=existing.id,
        quiz=quiz_detail(quiz),
        started_at=existing.started_at,
        expires_at=None,
        attempts_used=used,
        attempts_remaining=max(quiz.max_attempts - used, 0),
    )


def _normalise(value: str) -> str:
    return " ".join(_NON_WORD.sub(" ", value.lower()).split())


def grade_answer(
    question: QuizQuestion, response: dict[str, Any]
) -> tuple[bool | None, float, str, str | None]:
    """Return (is_correct, awarded_points, feedback, graded_by)."""
    points = float(question.points or 0)
    if question.kind == "multiple_choice":
        selected = response.get("selected_index")
        if selected is None:
            return False, 0.0, "No answer submitted.", "auto"
        try:
            selected_int = int(selected)
        except (TypeError, ValueError):
            return False, 0.0, "Invalid answer format.", "auto"
        if selected_int == question.correct_index:
            return True, points, question.explanation or "Correct.", "auto"
        return False, 0.0, f"Not quite. {question.explanation}".strip(), "auto"

    if question.kind == "short_answer":
        text = str(response.get("text") or "").strip()
        if not text:
            return False, 0.0, "No answer submitted.", "auto"
        expected = (question.expected_answer or "").strip()
        if not expected:
            return None, 0.0, "Awaiting instructor review.", None
        candidates = [_normalise(part) for part in re.split(r"[|,]", expected) if part.strip()]
        answer = _normalise(text)
        if any(candidate and candidate in answer for candidate in candidates):
            return True, points, question.explanation or "Correct.", "auto"
        return False, 0.0, f"Not quite. {question.explanation}".strip(), "auto"

    # code and any future kind: never auto-graded from text.
    return None, 0.0, "Awaiting instructor review.", None


def record_competency_evidence(
    db: Session, *, user_id: uuid.UUID, competency_id: uuid.UUID, percentage: float
) -> LearnerCompetency:
    """Move a competency score with a running mean over graded evidence."""
    percentage = max(0.0, min(100.0, float(percentage)))
    row = db.scalar(
        select(LearnerCompetency).where(
            LearnerCompetency.user_id == user_id,
            LearnerCompetency.competency_id == competency_id,
        )
    )
    if row is None:
        row = LearnerCompetency(
            user_id=user_id,
            competency_id=competency_id,
            score=percentage,
            evidence_count=1,
            level=competency_level(percentage),
        )
        db.add(row)
    else:
        count = row.evidence_count or 0
        row.score = round((row.score * count + percentage) / (count + 1), 2)
        row.evidence_count = count + 1
        row.level = competency_level(row.score)
    db.flush()
    return row


def _apply_competency_evidence(db: Session, attempt: QuizAttempt, quiz: Quiz) -> None:
    answers = {answer.question_id: answer for answer in attempt.answers}
    for question in quiz.questions:
        if question.competency_id is None:
            continue
        answer = answers.get(question.id)
        if answer is None or answer.graded_by not in ("auto", "instructor"):
            continue
        max_points = float(question.points or 0)
        if max_points <= 0:
            continue
        record_competency_evidence(
            db,
            user_id=attempt.user_id,
            competency_id=question.competency_id,
            percentage=float(answer.awarded_points) / max_points * 100.0,
        )


def _recompute(db: Session, attempt: QuizAttempt, quiz: Quiz) -> None:
    answers = {answer.question_id: answer for answer in attempt.answers}
    total_max = sum(float(q.points or 0) for q in quiz.questions)
    score = 0.0
    pending = 0
    for question in quiz.questions:
        answer = answers.get(question.id)
        if answer is None or answer.graded_by not in ("auto", "instructor"):
            pending += 1
            continue
        score += float(answer.awarded_points or 0)
    attempt.max_score = total_max
    attempt.score = round(score, 2)
    attempt.percentage = round(score / total_max * 100.0, 2) if total_max else 0.0
    attempt.passed = attempt.percentage >= quiz.passing_percentage
    now = utcnow()
    if pending == 0:
        first_grading = attempt.status != "graded"
        attempt.status = "graded"
        attempt.graded_at = now
        if first_grading:
            _apply_competency_evidence(db, attempt, quiz)
    else:
        attempt.status = "submitted"
    db.flush()


def submit_attempt(
    db: Session,
    *,
    attempt: QuizAttempt,
    answers: list[AnswerSubmission],
    request: Any = None,
) -> QuizAttempt:
    if attempt.status != "in_progress":
        raise InvalidState("This attempt has already been submitted.")
    quiz = db.get(Quiz, attempt.quiz_id)
    if quiz is None:
        raise NotFound("Quiz not found.")
    questions = {question.id: question for question in quiz.questions}
    submitted = {answer.question_id: answer.response for answer in answers}
    unknown = set(submitted) - set(questions)
    if unknown:
        raise BadRequest("One or more answers reference questions outside this assessment.")

    existing = {answer.question_id: answer for answer in attempt.answers}
    now = utcnow()
    for question in quiz.questions:
        response = submitted.get(question.id) or {}
        is_correct, awarded, feedback, graded_by = grade_answer(question, response)
        row = existing.get(question.id)
        if row is None:
            row = QuizAttemptAnswer(attempt_id=attempt.id, question_id=question.id)
            db.add(row)
            attempt.answers.append(row)
        row.response = response
        row.is_correct = is_correct
        row.awarded_points = awarded
        row.max_points = float(question.points or 0)
        row.feedback = feedback
        row.graded_by = graded_by
        row.graded_at = now if graded_by else None
    attempt.submitted_at = now
    attempt.status = "submitted"
    db.flush()
    _recompute(db, attempt, quiz)
    audit_service.record(
        db,
        action="assessment.attempt.submitted",
        actor_id=attempt.user_id,
        resource_type="quiz_attempt",
        resource_id=attempt.id,
        metadata={
            "quiz": quiz.slug,
            "percentage": attempt.percentage,
            "status": attempt.status,
        },
        request=request,
    )
    return attempt


def _find_answer(db: Session, attempt: QuizAttempt, question: QuizQuestion) -> QuizAttemptAnswer:
    answer = next((a for a in attempt.answers if a.question_id == question.id), None)
    if answer is None:
        answer = QuizAttemptAnswer(
            attempt_id=attempt.id,
            question_id=question.id,
            max_points=float(question.points or 0),
            response={},
        )
        db.add(answer)
        attempt.answers.append(answer)
        db.flush()
    return answer


def manual_grade(
    db: Session,
    *,
    attempt: QuizAttempt,
    question_id: uuid.UUID,
    data: ManualGradeRequest,
    grader_id: uuid.UUID,
    request: Any = None,
) -> QuizAttempt:
    quiz = db.get(Quiz, attempt.quiz_id)
    if quiz is None:
        raise NotFound("Quiz not found.")
    question = next((q for q in quiz.questions if q.id == question_id), None)
    if question is None:
        raise NotFound("Question not found in this assessment.")
    answer = _find_answer(db, attempt, question)

    points = float(data.awarded_points)
    feedback = data.feedback
    if data.accept_ai_proposal and answer.ai_proposed_points is not None:
        if points == 0:
            points = float(answer.ai_proposed_points)
        if not feedback:
            feedback = answer.ai_feedback
    points = min(max(points, 0.0), float(question.points or 0))
    answer.awarded_points = points
    if data.is_correct is not None:
        answer.is_correct = data.is_correct
    else:
        answer.is_correct = points > 0 and points >= float(question.points or 0) / 2
    if feedback:
        answer.feedback = feedback
    answer.graded_by = "instructor"
    answer.graded_at = utcnow()
    db.flush()
    _recompute(db, attempt, quiz)
    audit_service.record(
        db,
        action="assessment.answer.graded",
        actor_id=grader_id,
        resource_type="quiz_attempt",
        resource_id=attempt.id,
        metadata={
            "question_id": str(question_id),
            "awarded_points": points,
            "accept_ai_proposal": data.accept_ai_proposal,
        },
        request=request,
    )
    return attempt


def set_ai_proposal(
    db: Session,
    *,
    attempt: QuizAttempt,
    question_id: uuid.UUID,
    proposed_points: float,
    feedback: str,
) -> QuizAttemptAnswer:
    """Store an advisory AI proposal. Never changes awarded points."""
    quiz = db.get(Quiz, attempt.quiz_id)
    if quiz is None:
        raise NotFound("Quiz not found.")
    question = next((q for q in quiz.questions if q.id == question_id), None)
    if question is None:
        raise NotFound("Question not found in this assessment.")
    answer = _find_answer(db, attempt, question)
    answer.ai_proposed_points = min(
        max(float(proposed_points), 0.0), float(question.points or 0)
    )
    answer.ai_feedback = feedback[:4000]
    db.flush()
    return answer


def attempt_out(attempt: QuizAttempt, quiz: Quiz | None = None) -> AttemptOut:
    questions = {q.id: q for q in (quiz.questions if quiz else [])}
    reveal = attempt.status != "in_progress"
    answers_out: list[AttemptAnswerOut] = []
    pending = 0
    if reveal:
        for answer in attempt.answers:
            question = questions.get(answer.question_id)
            if question is None:
                continue
            if answer.graded_by is None:
                pending += 1
            answers_out.append(
                AttemptAnswerOut(
                    question_id=answer.question_id,
                    kind=question.kind,
                    prompt=question.prompt,
                    options=list(question.options or []),
                    response=answer.response or {},
                    is_correct=answer.is_correct,
                    awarded_points=answer.awarded_points,
                    max_points=answer.max_points,
                    feedback=answer.feedback,
                    graded_by=answer.graded_by,
                    correct_index=question.correct_index,
                    explanation=question.explanation,
                    needs_review=answer.graded_by is None,
                    ai_proposed_points=answer.ai_proposed_points,
                    ai_feedback=answer.ai_feedback,
                )
            )
    return AttemptOut(
        id=attempt.id,
        quiz_id=attempt.quiz_id,
        quiz_title=quiz.title if quiz else "",
        status=attempt.status,
        started_at=attempt.started_at,
        submitted_at=attempt.submitted_at,
        graded_at=attempt.graded_at,
        score=attempt.score,
        max_score=attempt.max_score,
        percentage=attempt.percentage,
        passed=attempt.passed,
        answers=answers_out,
        pending_review=pending,
    )


def list_competencies(db: Session, user_id: uuid.UUID) -> list[LearnerCompetency]:
    return list(
        db.scalars(
            select(LearnerCompetency)
            .where(LearnerCompetency.user_id == user_id)
            .order_by(LearnerCompetency.score.desc())
        )
    )


def get_attempt(db: Session, attempt_id: uuid.UUID, *, user_id: uuid.UUID | None = None) -> QuizAttempt:
    attempt = db.get(QuizAttempt, attempt_id)
    if attempt is None:
        raise NotFound("Attempt not found.")
    if user_id is not None and attempt.user_id != user_id:
        raise NotFound("Attempt not found.")
    return attempt


