"""AI tutor and usage contracts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel

ConversationMode = Literal["tutor", "code_review", "grading"]


class ConversationCreate(BaseModel):
    lesson_id: uuid.UUID | None = None
    title: str = Field(default="", max_length=200)
    mode: ConversationMode = "tutor"


class MessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    model: str | None = None
    created_at: datetime
    latency_ms: int = 0


class ConversationOut(ORMModel):
    id: uuid.UUID
    title: str
    lesson_id: uuid.UUID | None = None
    mode: str
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationDetail(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class UsageInfo(BaseModel):
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message: MessageOut
    usage: UsageInfo


class UsageSummary(BaseModel):
    month: str
    requests: int
    failed_requests: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    budget_usd: float
    budget_remaining_usd: float
    by_purpose: list[dict[str, Any]] = Field(default_factory=list)
    by_user: list[dict[str, Any]] = Field(default_factory=list)


class TutorInfo(BaseModel):
    provider: str
    model: str
    online: bool
    monthly_budget_usd: float
    monthly_spend_usd: float
    requests_remaining_this_hour: int
