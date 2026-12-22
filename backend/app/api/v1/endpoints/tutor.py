"""AI tutor endpoints: conversations, messages, tutor info and usage reporting."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.models.ai import Conversation
from app.schemas.ai import (
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    MessageOut,
    TutorInfo,
    UsageInfo,
    UsageSummary,
)
from app.services import tutor_service

router = APIRouter(prefix="/tutor", tags=["tutor"])


def _conversation_out(conversation: Conversation) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        lesson_id=conversation.lesson_id,
        mode=conversation.mode,
        is_archived=conversation.is_archived,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=len(conversation.messages),
    )


@router.get("/info", response_model=TutorInfo)
def tutor_info(db: DbSession, user: CurrentUser) -> TutorInfo:
    return TutorInfo(**tutor_service.tutor_info(db))


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(db: DbSession, user: CurrentUser) -> list[ConversationOut]:
    return [_conversation_out(c) for c in tutor_service.list_conversations(db, user.id)]


@router.post(
    "/conversations", response_model=ConversationDetail, status_code=status.HTTP_201_CREATED
)
def create_conversation(
    payload: ConversationCreate, db: DbSession, user: CurrentUser
) -> ConversationDetail:
    conversation = tutor_service.create_conversation(
        db,
        user_id=user.id,
        lesson_id=payload.lesson_id,
        title=payload.title,
        mode=payload.mode,
    )
    db.commit()
    return ConversationDetail(
        **_conversation_out(conversation).model_dump(), messages=[]
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: uuid.UUID, db: DbSession, user: CurrentUser) -> ConversationDetail:
    conversation = tutor_service.get_conversation(db, conversation_id, user_id=user.id)
    return ConversationDetail(
        **_conversation_out(conversation).model_dump(),
        messages=[MessageOut.model_validate(m) for m in conversation.messages],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=ChatResponse)
def send_message(
    conversation_id: uuid.UUID, payload: ChatRequest, db: DbSession, user: CurrentUser
) -> ChatResponse:
    conversation = tutor_service.get_conversation(db, conversation_id, user_id=user.id)
    message, usage = tutor_service.send_message(
        db, user_id=user.id, conversation=conversation, text=payload.message
    )
    db.commit()
    return ChatResponse(
        conversation_id=conversation.id,
        message=MessageOut.model_validate(message),
        usage=UsageInfo(
            provider=usage.provider if usage else "",
            model=usage.model if usage else "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            total_tokens=usage.total_tokens if usage else 0,
            cost_usd=usage.cost_usd if usage else 0.0,
            latency_ms=usage.latency_ms if usage else 0,
        ),
    )


@router.post("/conversations/{conversation_id}/archive", response_model=ConversationOut)
def archive_conversation(conversation_id: uuid.UUID, db: DbSession, user: CurrentUser) -> ConversationOut:
    conversation = tutor_service.get_conversation(db, conversation_id, user_id=user.id)
    tutor_service.archive_conversation(db, conversation)
    db.commit()
    return _conversation_out(conversation)


@router.get(
    "/usage",
    response_model=UsageSummary,
    dependencies=[Depends(require_permissions("ai:admin"))],
)
def usage_summary(db: DbSession, month: str | None = None) -> UsageSummary:
    return UsageSummary(**tutor_service.usage_summary(db, month=month))
