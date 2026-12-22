"""Context assembly and reference retrieval for the AI tutor."""
from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.ai import ReferenceChunk
from app.models.assessment import LearnerCompetency, QuizAttempt
from app.models.curriculum import Competency, Lesson
from app.models.dataset import Dataset
from app.models.learning import Enrollment, LessonProgress

_TOKEN = re.compile(r"[a-z0-9_]+")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "how", "why", "when",
    "your", "you", "are", "was", "were", "have", "has", "into", "can", "does", "about",
    "them", "they", "their", "then", "than", "but", "not", "all", "any", "one", "two",
}


def tokenize(text: str) -> set[str]:
    return {
        token
        for token in _TOKEN.findall((text or "").lower())
        if len(token) > 2 and token not in _STOPWORDS
    }


def rebuild_reference_index(db: Session) -> int:
    """Rebuild the retrieval index from lessons, competencies and datasets."""
    db.query(ReferenceChunk).delete()
    chunks: list[ReferenceChunk] = []

    lessons = db.scalars(select(Lesson).where(Lesson.is_published.is_(True))).all()
    for lesson in lessons:
        body_parts = [lesson.topic, lesson.objective]
        for block in sorted(lesson.blocks, key=lambda b: b.position):
            body_parts.append(block.title)
            body_parts.append(block.body)
            if block.code:
                body_parts.append(block.code)
        content = "\n".join(part for part in body_parts if part).strip()
        chunks.append(
            ReferenceChunk(
                source_type="lesson",
                source_id=str(lesson.id),
                title=lesson.title,
                content=content[:8000],
                keywords=" ".join(sorted(tokenize(f"{lesson.title} {lesson.topic}"))),
            )
        )

    for competency in db.scalars(select(Competency)).all():
        chunks.append(
            ReferenceChunk(
                source_type="competency",
                source_id=str(competency.id),
                title=f"{competency.code} — {competency.name}",
                content=competency.description or competency.name,
                keywords=" ".join(sorted(tokenize(f"{competency.code} {competency.name}"))),
            )
        )

    for dataset in db.scalars(select(Dataset).where(Dataset.is_public.is_(True))).all():
        columns = ", ".join(c.get("name", "") for c in (dataset.columns or [])[:20])
        chunks.append(
            ReferenceChunk(
                source_type="dataset",
                source_id=str(dataset.id),
                title=dataset.name,
                content=f"{dataset.description}\nColumns: {columns}\nRows: {dataset.row_count}",
                keywords=" ".join(sorted(tokenize(f"{dataset.name} {dataset.description}"))),
            )
        )

    db.add_all(chunks)
    db.flush()
    return len(chunks)


def retrieve_reference(
    db: Session, query: str, *, limit: int = 4, lesson_id: uuid.UUID | None = None
) -> list[ReferenceChunk]:
    """Portable keyword-overlap retrieval (see TD-4 for the pgvector upgrade path)."""
    tokens = tokenize(query)
    candidates = list(db.scalars(select(ReferenceChunk)))
    if not candidates:
        return []
    scored: list[tuple[float, ReferenceChunk]] = []
    for chunk in candidates:
        chunk_tokens = tokenize(f"{chunk.title} {chunk.keywords} {chunk.content[:2000]}")
        if not chunk_tokens:
            continue
        overlap = len(tokens & chunk_tokens)
        if overlap == 0:
            continue
        score = overlap / (1 + len(chunk_tokens) ** 0.5)
        if lesson_id is not None and chunk.source_type == "lesson" and chunk.source_id == str(lesson_id):
            score += 1.0
        scored.append((score, chunk))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _, chunk in scored[:limit]]


def build_learner_profile(db: Session, user_id: uuid.UUID) -> str:
    enrollments = list(db.scalars(select(Enrollment).where(Enrollment.user_id == user_id)))
    completed = 0
    for enrollment in enrollments:
        completed += len(
            list(
                db.scalars(
                    select(LessonProgress.id).where(
                        LessonProgress.enrollment_id == enrollment.id,
                        LessonProgress.status == "completed",
                    )
                )
            )
        )
    latest_attempt = db.scalar(
        select(QuizAttempt)
        .where(QuizAttempt.user_id == user_id, QuizAttempt.status != "in_progress")
        .order_by(QuizAttempt.started_at.desc())
    )
    competencies = list(
        db.scalars(
            select(LearnerCompetency)
            .where(LearnerCompetency.user_id == user_id)
            .order_by(LearnerCompetency.score.asc())
        )
    )
    lines = [
        "LEARNER PROFILE",
        f"- enrolled programmes: {len(enrollments)}; lessons completed: {completed}",
        "- latest assessment: "
        + (
            f"{latest_attempt.percentage:.0f}% ({'passed' if latest_attempt.passed else 'not yet passed'})"
            if latest_attempt
            else "none yet"
        ),
    ]
    if competencies:
        weakest = ", ".join(
            f"{row.competency.code} ({row.score:.0f}%)" for row in competencies[:3]
        )
        strongest = ", ".join(
            f"{row.competency.code} ({row.score:.0f}%)" for row in competencies[-2:]
        )
        lines.append(f"- weakest competencies: {weakest}")
        lines.append(f"- strongest competencies: {strongest}")
    else:
        lines.append("- competency evidence: none yet (treat as a beginner and build foundations first)")
    return "\n".join(lines)


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20].rstrip() + "\n…[truncated]"


def lesson_context_text(lesson: Lesson) -> str:
    parts = [
        f"LESSON FOCUS: {lesson.title} — {lesson.topic}",
        f"LESSON OBJECTIVE: {lesson.objective}",
    ]
    for block in sorted(lesson.blocks, key=lambda b: b.position):
        body = block.body or ""
        chunk = f"[{block.kind}] {block.title}: {body}".strip()
        if block.code:
            chunk += f"\nCode sample:\n{block.code}"
        parts.append(chunk)
    return "\n\n".join(parts)


def build_tutor_messages(
    db: Session,
    *,
    user_id: uuid.UUID,
    conversation: Any,
    user_message: str,
    settings: Settings | None = None,
) -> tuple[list[Any], str]:
    """Assemble the deterministic prompt for a tutor turn and its digest."""
    from app.ai.prompts import build_tutor_system
    from app.ai.provider import ChatMessage

    settings = settings or get_settings()
    parts: list[str] = []
    lesson = db.get(Lesson, conversation.lesson_id) if conversation.lesson_id else None
    if lesson is not None:
        parts.append(lesson_context_text(lesson))
    parts.append(build_learner_profile(db, user_id))
    references = retrieve_reference(
        db, user_message, limit=4, lesson_id=lesson.id if lesson else None
    )
    if references:
        parts.append(
            "REFERENCE EXCERPTS:\n"
            + "\n".join(f"- {ref.title}: {ref.content[:600]}" for ref in references)
        )
    context = truncate("\n\n".join(parts), settings.ai_max_context_chars)
    digest = hashlib.sha256(context.encode("utf-8")).hexdigest()[:32]
    messages = [ChatMessage("system", build_tutor_system(context))]
    history = sorted(conversation.messages, key=lambda m: (m.created_at, str(m.id)))
    for message in history[-settings.ai_history_messages :]:
        if message.role in ("user", "assistant"):
            messages.append(ChatMessage(message.role, message.content))
    return messages, digest
