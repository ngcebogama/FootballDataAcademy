"""Assessment contracts. Correct answers are only exposed after submission."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class QuizSummary(ORMModel):
    id: uuid.UUID
    slug: str
    title: str
    description: str
    kind: str
    lesson_id: uuid.UUID | None = None
    programme_id: uuid.UUID | None = None
    passing_percentage: int
    max_attempts: int
    question_count: int = 0


class QuestionPublic(BaseModel):
    id: uuid.UUID
    kind: str
    prompt: str
    options: list[Any] = Field(default_factory=list)
    points: float
    position: int


class QuizDetail(QuizSummary):
    questions: list[QuestionPublic] = Field(default_factory=list)


class AttemptStartResponse(BaseModel):
    attempt_id: uuid.UUID
    quiz: QuizDetail
    started_at: datetime
    expires_at: datetime | None = None
    attempts_used: int = 1
    attempts_remaining: int = 0


class AnswerSubmission(BaseModel):
    question_id: uuid.UUID
    response: dict[str, Any] = Field(default_factory=dict)


class AttemptSubmitRequest(BaseModel):
    answers: list[AnswerSubmission] = Field(default_factory=list)


class AttemptAnswerOut(BaseModel):
    question_id: uuid.UUID
    kind: str
    prompt: str
    options: list[Any] = Field(default_factory=list)
    response: dict[str, Any] = Field(default_factory=dict)
    is_correct: bool | None = None
    awarded_points: float = 0.0
    max_points: float = 0.0
    feedback: str = ""
    graded_by: str | None = None
    correct_index: int | None = None
    explanation: str | None = None
    needs_review: bool = False
    ai_proposed_points: float | None = None
    ai_feedback: str = ""


class AttemptOut(BaseModel):
    id: uuid.UUID
    quiz_id: uuid.UUID
    quiz_title: str = ""
    status: str
    started_at: datetime
    submitted_at: datetime | None = None
    graded_at: datetime | None = None
    score: float = 0.0
    max_score: float = 0.0
    percentage: float = 0.0
    passed: bool = False
    answers: list[AttemptAnswerOut] = Field(default_factory=list)
    pending_review: int = 0


class ManualGradeRequest(BaseModel):
    question_id: uuid.UUID
    awarded_points: float = Field(ge=0)
    is_correct: bool | None = None
    feedback: str = Field(default="", max_length=4000)
    accept_ai_proposal: bool = False


class AiProposalRequest(BaseModel):
    question_id: uuid.UUID


class LearnerCompetencyOut(BaseModel):
    competency_id: uuid.UUID
    code: str
    name: str
    domain: str
    score: float
    level: int
    evidence_count: int


class RubricCriterionOut(ORMModel):
    id: uuid.UUID
    code: str
    title: str
    description: str
    max_points: float
    position: int


class RubricOut(ORMModel):
    id: uuid.UUID
    code: str
    title: str
    description: str
    total_points: float
    criteria: list[RubricCriterionOut] = Field(default_factory=list)


GradeStatus = Literal["auto", "ai_proposed", "instructor"]
