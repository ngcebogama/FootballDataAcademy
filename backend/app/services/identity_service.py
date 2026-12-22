"""Administration service: users, roles, audit and instructor oversight."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.core.security import hash_password, validate_password_strength
from app.models.audit import AuditLog
from app.models.identity import Role, User
from app.models.learning import Enrollment
from app.schemas.auth import UserCreateRequest, UserUpdateRequest
from app.services import audit_service, auth_service, learning_service


def list_users(db: Session, *, limit: int = 200) -> list[User]:
    return list(db.scalars(select(User).order_by(User.email).limit(limit)))


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found.")
    return user


def create_user(
    db: Session, data: UserCreateRequest, *, actor_id: uuid.UUID | None = None, request: Any = None
) -> User:
    user = auth_service.register_user(
        db,
        email=data.email,
        password=data.password,
        full_name=data.full_name,
        roles=data.roles or ["learner"],
    )
    audit_service.record(
        db,
        action="users.created",
        actor_id=actor_id,
        resource_type="user",
        resource_id=user.id,
        metadata={"email": user.email, "roles": user.role_names},
        request=request,
    )
    return user


def update_user(
    db: Session,
    user: User,
    data: UserUpdateRequest,
    *,
    actor_id: uuid.UUID | None = None,
    request: Any = None,
) -> User:
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.is_active is not None:
        if user.id == actor_id and not data.is_active:
            raise Conflict("You cannot deactivate your own account.")
        user.is_active = data.is_active
    if data.roles is not None:
        user.roles = auth_service.get_roles_by_names(db, data.roles)
    if data.password:
        try:
            validate_password_strength(data.password)
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        user.hashed_password = hash_password(data.password)
    db.flush()
    audit_service.record(
        db,
        action="users.updated",
        actor_id=actor_id,
        resource_type="user",
        resource_id=user.id,
        metadata={
            "roles": user.role_names,
            "is_active": user.is_active,
            "password_reset": bool(data.password),
        },
        request=request,
    )
    return user


def list_roles(db: Session) -> list[Role]:
    return list(db.scalars(select(Role).order_by(Role.name)))


def list_audit_logs(
    db: Session,
    *,
    limit: int = 100,
    action: str | None = None,
    actor_id: uuid.UUID | None = None,
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_id)
    return list(db.scalars(stmt))


def programme_learners(db: Session, programme_id: uuid.UUID) -> list[dict[str, Any]]:
    """Instructor overview: enrolment and derived progress per learner."""
    stmt = select(Enrollment).where(Enrollment.programme_id == programme_id)
    rows: list[dict[str, Any]] = []
    for enrollment in db.scalars(stmt):
        user = db.get(User, enrollment.user_id)
        if user is None:
            continue
        progress = learning_service.compute_progress(db, enrollment)
        rows.append(
            {
                "user_id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "enrollment_status": enrollment.status,
                "enrolled_at": enrollment.enrolled_at.isoformat(),
                "lessons_completed": progress["lessons_completed"],
                "lessons_total": progress["lessons_total"],
                "progress_percent": progress["progress_percent"],
            }
        )
    rows.sort(key=lambda row: row["progress_percent"], reverse=True)
    return rows
