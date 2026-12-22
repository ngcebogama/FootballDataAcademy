"""Append-only audit trail writer."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def _client_meta(request: Any) -> tuple[str, str]:
    if request is None:
        return "", ""
    ip = ""
    if getattr(request, "client", None) is not None:
        ip = request.client.host or ""
    forwarded = request.headers.get("x-forwarded-for") if hasattr(request, "headers") else None
    if forwarded:
        ip = forwarded.split(",")[0].strip()
    user_agent = request.headers.get("user-agent", "") if hasattr(request, "headers") else ""
    return ip[:64], user_agent[:255]


def record(
    db: Session,
    *,
    action: str,
    actor_id: uuid.UUID | None = None,
    resource_type: str = "",
    resource_id: str | uuid.UUID = "",
    metadata: dict[str, Any] | None = None,
    request: Any = None,
) -> AuditLog:
    ip, user_agent = _client_meta(request)
    entry = AuditLog(
        actor_user_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else "",
        ip_address=ip,
        user_agent=user_agent,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
