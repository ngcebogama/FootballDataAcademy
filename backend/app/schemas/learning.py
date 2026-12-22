"""Enrolment, progress and notebook contracts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class EnrollRequest(BaseModel):
    programme_slug: str | None = Field(default=None, max_length=120)
    programme_id: uuid.UUID | None = None


class EnrollmentOut(ORMModel):
    id: uuid.UUID
    programme_id: uuid.UUID
    programme_title: str = ""
    status: str
    enrolled_at: datetime
    completed_at: datetime | None = None
    lessons_total: int = 0
    lessons_completed: int = 0
    progress_percent: int = 0


class ProgressUpdateRequest(BaseModel):
    status: Literal["in_progress", "completed"] = "in_progress"
    time_spent_seconds: int = Field(default=0, ge=0, le=86400)
    last_block_position: int | None = Field(default=None, ge=0)


class LessonProgressOut(ORMModel):
    lesson_id: uuid.UUID
    status: str
    started_at: datetime
    completed_at: datetime | None = None
    time_spent_seconds: int
    last_block_position: int


class NoteCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=20000)
    lesson_id: uuid.UUID | None = None


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=20000)


class NoteOut(ORMModel):
    id: uuid.UUID
    lesson_id: uuid.UUID | None
    title: str
    content: str
    created_at: datetime
    updated_at: datetime


class DashboardSummary(BaseModel):
    enrollments: list[EnrollmentOut]
    lessons_completed: int
    lessons_total: int
    progress_percent: int
    latest_quiz_score: float | None = None
    streak_days: int = 0
    competencies: list[CompetencyProgress] = Field(default_factory=list)


class CompetencyProgress(BaseModel):
    code: str
    name: str
    domain: str
    score: float
    level: int
    evidence_count: int


DashboardSummary.model_rebuild()
