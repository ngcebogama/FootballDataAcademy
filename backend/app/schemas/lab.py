"""Coding laboratory contracts."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class CodeRunRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20000)
    lesson_id: uuid.UUID | None = None
    stdin: str = Field(default="", max_length=4000)
    language: str = Field(default="python", pattern=r"^python$")


class CodeRunOut(ORMModel):
    id: uuid.UUID
    language: str
    status: str
    stdout: str
    stderr: str
    exit_code: int | None = None
    duration_ms: int
    timed_out: bool
    ai_review: str | None = None
    created_at: datetime


class CodeReviewResponse(BaseModel):
    code_run_id: uuid.UUID
    review: str
    provider: str
    model: str
    cost_usd: float = 0.0
