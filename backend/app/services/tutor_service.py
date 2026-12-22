"""AI tutor orchestration: conversations, usage accounting, code review, grading proposals."""
from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.context import build_tutor_messages, truncate
from app.ai.prompts import build_code_review_system, build_grading_system
from app.ai.provider import ChatMessage, ChatProvider, get_provider
from app.core.config import Settings, get_settings
from app.core.errors import BudgetExceeded, NotFound, PermissionDenied, ProviderError, RateLimited
from app.core.logging import get_logger, request_id_var
from app.core.security import utcnow
from app.models.ai import AiUsageEvent, Conversation, Message
from app.models.assessment import QuizQuestion
from app.models.curriculum import Lesson
from app.models.lab import CodeRun

logger = get_logger(__name__)


def _cost(settings: Settings, prompt_tokens: int, completion_tokens: int) -> float:
    cost = (
        prompt_tokens / 1_000_000 * settings.ai_price_prompt_per_1m
        + completion_tokens / 1_000_000 * settings.ai_price_completion_per_1m
    )
    return round(cost, 6)


def _month_start(now: datetime | None = None) -> datetime:
    now = now or utcnow()
    return datetime(now.year, now.month, 1, tzinfo=UTC)


def monthly_spend(db: Session, settings: Settings | None = None) -> float:
    settings = settings or get_settings()
    total = db.scalar(
        select(func.coalesce(func.sum(AiUsageEvent.cost_usd), 0.0)).where(
            AiUsageEvent.created_at >= _month_start()
        )
    )
    return float(total or 0.0)


def assert_budget_available(db: Session, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    if monthly_spend(db, settings) >= settings.ai_monthly_budget_usd:
        raise BudgetExceeded(
            "The academy AI budget for this month has been reached. Contact an administrator.",
            details={"budget_usd": settings.ai_monthly_budget_usd},
        )


def requests_this_hour(db: Session, user_id: uuid.UUID) -> int:
    since = utcnow().timestamp() - 3600
    since_dt = datetime.fromtimestamp(since, tz=UTC)
    count = db.scalar(
        select(func.count())
        .select_from(AiUsageEvent)
        .where(AiUsageEvent.user_id == user_id, AiUsageEvent.created_at >= since_dt)
    )
    return int(count or 0)


def assert_user_rate_limit(db: Session, user_id: uuid.UUID, settings: Settings) -> None:
    used = requests_this_hour(db, user_id)
    if used >= settings.ai_user_requests_per_hour:
        raise RateLimited(
            "AI request limit reached for this hour. Please try again later.",
            details={"limit": settings.ai_user_requests_per_hour},
        )


def record_usage(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    provider: str,
    model: str,
    purpose: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: int = 0,
    status: str = "success",
    error_code: str | None = None,
    settings: Settings | None = None,
) -> AiUsageEvent:
    settings = settings or get_settings()
    event = AiUsageEvent(
        user_id=user_id,
        conversation_id=conversation_id,
        request_id=request_id_var.get() or "",
        provider=provider,
        model=model,
        purpose=purpose,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        cost_usd=_cost(settings, prompt_tokens, completion_tokens),
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
    )
    db.add(event)
    db.flush()
    return event


def _call_provider(
    db: Session,
    *,
    provider: ChatProvider,
    messages: list[ChatMessage],
    user_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    purpose: str,
    settings: Settings,
) -> Any:
    started = time.perf_counter()
    try:
        result = provider.complete(messages)
    except ProviderError as exc:
        record_usage(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            provider=provider.name,
            model=provider.model,
            purpose=purpose,
            latency_ms=int((time.perf_counter() - started) * 1000),
            status="error",
            error_code=exc.code,
            settings=settings,
        )
        logger.warning("ai.provider_error", extra={"extra_fields": {"purpose": purpose}})
        raise
    record_usage(
        db,
        user_id=user_id,
        conversation_id=conversation_id,
        provider=result.provider,
        model=result.model,
        purpose=purpose,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        latency_ms=result.latency_ms,
        settings=settings,
    )
    return result


# --- conversations --------------------------------------------------------
def create_conversation(
    db: Session,
    *,
    user_id: uuid.UUID,
    lesson_id: uuid.UUID | None = None,
    title: str = "",
    mode: str = "tutor",
) -> Conversation:
    if lesson_id is not None and db.get(Lesson, lesson_id) is None:
        raise NotFound("Lesson not found.")
    conversation = Conversation(
        user_id=user_id,
        lesson_id=lesson_id,
        title=(title or "New conversation")[:200],
        mode=mode,
    )
    db.add(conversation)
    db.flush()
    return conversation


def list_conversations(db: Session, user_id: uuid.UUID) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        )
    )


def get_conversation(
    db: Session, conversation_id: uuid.UUID, *, user_id: uuid.UUID | None = None
) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise NotFound("Conversation not found.")
    if user_id is not None and conversation.user_id != user_id:
        raise PermissionDenied("This conversation belongs to another learner.")
    return conversation


def archive_conversation(db: Session, conversation: Conversation) -> Conversation:
    conversation.is_archived = True
    db.flush()
    return conversation


def send_message(
    db: Session,
    *,
    user_id: uuid.UUID,
    conversation: Conversation,
    text: str,
    settings: Settings | None = None,
) -> tuple[Message, AiUsageEvent]:
    settings = settings or get_settings()
    assert_budget_available(db, settings)
    assert_user_rate_limit(db, user_id, settings)

    user_message = Message(conversation_id=conversation.id, role="user", content=text.strip())
    db.add(user_message)
    db.flush()

    messages, digest = build_tutor_messages(
        db, user_id=user_id, conversation=conversation, user_message=text, settings=settings
    )
    provider = get_provider(settings)
    result = _call_provider(
        db,
        provider=provider,
        messages=messages,
        user_id=user_id,
        conversation_id=conversation.id,
        purpose="tutor",
        settings=settings,
    )
    assistant_message = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=result.text,
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        latency_ms=result.latency_ms,
        context_digest=digest,
        meta={"provider": result.provider, "prompt_version": "2026-12-22.1"},
    )
    db.add(assistant_message)
    if conversation.title in ("", "New conversation"):
        conversation.title = text.strip().replace("\n", " ")[:80] or "New conversation"
    conversation.updated_at = utcnow()
    db.flush()

    usage = db.scalar(
        select(AiUsageEvent)
        .where(AiUsageEvent.conversation_id == conversation.id)
        .order_by(AiUsageEvent.created_at.desc())
    )
    return assistant_message, usage


# --- usage & cost monitoring ----------------------------------------------
def _month_bounds(month: str | None) -> tuple[datetime, datetime]:
    now = utcnow()
    if month:
        year, _, mon = month.partition("-")
        start = datetime(int(year), int(mon), 1, tzinfo=UTC)
    else:
        start = _month_start(now)
    end = (
        datetime(start.year + 1, 1, 1, tzinfo=UTC)
        if start.month == 12
        else datetime(start.year, start.month + 1, 1, tzinfo=UTC)
    )
    return start, end


def usage_summary(
    db: Session, *, settings: Settings | None = None, month: str | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    start, end = _month_bounds(month)
    filters = [AiUsageEvent.created_at >= start, AiUsageEvent.created_at < end]
    totals = db.execute(
        select(
            func.count(),
            func.sum(AiUsageEvent.prompt_tokens),
            func.sum(AiUsageEvent.completion_tokens),
            func.sum(AiUsageEvent.cost_usd),
        ).where(*filters)
    ).one()
    failed = db.scalar(
        select(func.count())
        .select_from(AiUsageEvent)
        .where(*filters, AiUsageEvent.status != "success")
    )
    purpose_rows = db.execute(
        select(
            AiUsageEvent.purpose,
            func.count(),
            func.sum(AiUsageEvent.prompt_tokens),
            func.sum(AiUsageEvent.completion_tokens),
            func.sum(AiUsageEvent.cost_usd),
        )
        .where(*filters)
        .group_by(AiUsageEvent.purpose)
    ).all()
    user_rows = db.execute(
        select(AiUsageEvent.user_id, func.count(), func.sum(AiUsageEvent.cost_usd))
        .where(*filters)
        .group_by(AiUsageEvent.user_id)
    ).all()
    cost = round(float(totals[3] or 0.0), 4)
    return {
        "month": start.strftime("%Y-%m"),
        "requests": int(totals[0] or 0),
        "failed_requests": int(failed or 0),
        "prompt_tokens": int(totals[1] or 0),
        "completion_tokens": int(totals[2] or 0),
        "total_tokens": int((totals[1] or 0) + (totals[2] or 0)),
        "cost_usd": cost,
        "budget_usd": settings.ai_monthly_budget_usd,
        "budget_remaining_usd": round(max(settings.ai_monthly_budget_usd - cost, 0.0), 4),
        "by_purpose": [
            {
                "purpose": row[0],
                "requests": int(row[1] or 0),
                "prompt_tokens": int(row[2] or 0),
                "completion_tokens": int(row[3] or 0),
                "cost_usd": round(float(row[4] or 0.0), 4),
            }
            for row in purpose_rows
        ],
        "by_user": [
            {
                "user_id": str(row[0]) if row[0] else None,
                "requests": int(row[1] or 0),
                "cost_usd": round(float(row[2] or 0.0), 4),
            }
            for row in user_rows
        ],
    }


def tutor_info(db: Session, *, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    provider = get_provider(settings)
    return {
        "provider": provider.name,
        "model": provider.model,
        "online": provider.name != "offline",
        "monthly_budget_usd": settings.ai_monthly_budget_usd,
        "monthly_spend_usd": round(monthly_spend(db, settings), 4),
        "requests_remaining_this_hour": settings.ai_user_requests_per_hour,
    }


# --- code review ----------------------------------------------------------
def review_code(
    db: Session,
    *,
    user_id: uuid.UUID,
    code_run: CodeRun,
    lesson: Lesson | None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    assert_budget_available(db, settings)
    assert_user_rate_limit(db, user_id, settings)

    exercise = ""
    if lesson is not None:
        for block in sorted(lesson.blocks, key=lambda b: b.position):
            if block.kind == "exercise":
                exercise = block.body
                break
    conversation = create_conversation(
        db,
        user_id=user_id,
        lesson_id=lesson.id if lesson else None,
        title="Code review",
        mode="code_review",
    )
    header = f"LESSON FOCUS: {lesson.title} — {lesson.topic}\n" if lesson else ""
    prompt = (
        header
        + (f"EXERCISE: {exercise}\n\n" if exercise else "")
        + f"LEARNER CODE:\n```python\n{code_run.source_code}\n```\n\n"
        + f"RUN STATUS: {code_run.status}\n"
        + f"STDOUT:\n{truncate(code_run.stdout or '', 2000)}\n"
        + f"STDERR:\n{truncate(code_run.stderr or '', 2000)}\n"
    )
    db.add(Message(conversation_id=conversation.id, role="user", content=prompt))
    db.flush()
    messages = [
        ChatMessage("system", build_code_review_system()),
        ChatMessage("user", prompt),
    ]
    provider = get_provider(settings)
    result = _call_provider(
        db,
        provider=provider,
        messages=messages,
        user_id=user_id,
        conversation_id=conversation.id,
        purpose="code_review",
        settings=settings,
    )
    db.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=result.text,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms,
            meta={"provider": result.provider, "code_run_id": str(code_run.id)},
        )
    )
    code_run.ai_review = result.text
    db.flush()
    return {
        "code_run_id": code_run.id,
        "review": result.text,
        "provider": result.provider,
        "model": result.model,
        "cost_usd": _cost(settings, result.prompt_tokens, result.completion_tokens),
    }


# --- grading proposals (advisory only) ------------------------------------
def propose_grade(
    db: Session,
    *,
    user_id: uuid.UUID,
    question: QuizQuestion,
    answer_text: str,
    rubric_text: str = "",
    settings: Settings | None = None,
) -> tuple[float, str]:
    settings = settings or get_settings()
    assert_budget_available(db, settings)
    system = build_grading_system(float(question.points or 1), rubric_text)
    user_prompt = (
        f"QUESTION: {question.prompt}\n\n"
        f"MAX POINTS: {question.points}\n\n"
        f"LEARNER ANSWER:\n{answer_text or '(empty answer)'}"
    )
    provider = get_provider(settings)
    result = _call_provider(
        db,
        provider=provider,
        messages=[ChatMessage("system", system), ChatMessage("user", user_prompt)],
        user_id=user_id,
        conversation_id=None,
        purpose="grading",
        settings=settings,
    )
    text = result.text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            payload = json.loads(text[start : end + 1])
            points = float(payload.get("awarded_points", 0.0))
            feedback = str(payload.get("feedback", ""))
            return min(max(points, 0.0), float(question.points or 0)), feedback[:2000]
        except (ValueError, TypeError):
            pass
    return 0.0, truncate(text, 2000)



