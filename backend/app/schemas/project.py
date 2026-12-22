"""Projects, submissions and portfolio contracts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProjectOut(ORMModel):
    id: uuid.UUID
    slug: str
    programme_id: uuid.UUID
    module_id: uuid.UUID | None = None
    title: str
    description: str
    brief: str
    checklist: list[str] = Field(default_factory=list)
    position: int
    is_published: bool
    required_for_completion: bool
    rubric_id: uuid.UUID | None = None


class SubmissionCreate(BaseModel):
    project_id: uuid.UUID
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=50000)
    dataset_id: uuid.UUID | None = None
    submit: bool = False


class SubmissionUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=50000)
    dataset_id: uuid.UUID | None = None
    submit: bool = False


class SubmissionOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    title: str
    content: str
    dataset_id: uuid.UUID | None = None
    status: str
    submitted_at: datetime | None = None
    score: float
    max_score: float
    feedback: str
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ReviewRequest(BaseModel):
    status: Literal["in_review", "changes_requested", "graded"] = "graded"
    score: float = Field(default=0.0, ge=0)
    max_score: float = Field(default=100.0, gt=0)
    feedback: str = Field(default="", max_length=5000)


class PortfolioItemCreate(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(default="", max_length=2000)
    kind: Literal["project_submission", "code_run", "dataset_analysis", "note"] = "project_submission"
    ref_type: str = Field(default="project_submission", max_length=32)
    ref_id: uuid.UUID | None = None
    is_public: bool = False


class PortfolioItemOut(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    summary: str
    kind: str
    ref_type: str
    ref_id: uuid.UUID | None = None
    is_public: bool
    created_at: datetime
