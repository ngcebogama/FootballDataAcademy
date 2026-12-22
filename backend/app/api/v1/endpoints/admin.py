"""Administration endpoints: users, roles, audit and instructor oversight."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import CurrentUser, DbSession, require_permissions
from app.schemas.admin import AuditLogOut
from app.schemas.auth import RoleOut, UserCreateRequest, UserDetail, UserUpdateRequest
from app.services import auth_service, identity_service

router = APIRouter(prefix="/admin", tags=["admin"])
user_admin = [Depends(require_permissions("users:manage"))]


@router.get("/users", response_model=list[UserDetail], dependencies=user_admin)
def list_users(db: DbSession) -> list[UserDetail]:
    return [auth_service.user_detail(user) for user in identity_service.list_users(db)]


@router.post(
    "/users",
    response_model=UserDetail,
    status_code=status.HTTP_201_CREATED,
    dependencies=user_admin,
)
def create_user(payload: UserCreateRequest, request: Request, db: DbSession, user: CurrentUser) -> UserDetail:
    created = identity_service.create_user(db, payload, actor_id=user.id, request=request)
    db.commit()
    return auth_service.user_detail(created)


@router.patch("/users/{user_id}", response_model=UserDetail, dependencies=user_admin)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    request: Request,
    db: DbSession,
    user: CurrentUser,
) -> UserDetail:
    target = identity_service.get_user(db, user_id)
    identity_service.update_user(db, target, payload, actor_id=user.id, request=request)
    db.commit()
    return auth_service.user_detail(target)


@router.get("/roles", response_model=list[RoleOut], dependencies=user_admin)
def list_roles(db: DbSession) -> list[RoleOut]:
    return [
        RoleOut(
            name=role.name,
            description=role.description,
            permissions=sorted(permission.code for permission in role.permissions),
        )
        for role in identity_service.list_roles(db)
    ]


@router.get(
    "/audit-logs",
    response_model=list[AuditLogOut],
    dependencies=[Depends(require_permissions("audit:read"))],
)
def list_audit_logs(
    db: DbSession, limit: int = 100, action: str | None = None
) -> list[AuditLogOut]:
    logs = identity_service.list_audit_logs(db, limit=limit, action=action)
    return [AuditLogOut.model_validate(log) for log in logs]


@router.get(
    "/programmes/{programme_id}/learners",
    dependencies=[Depends(require_permissions("progress:read_all"))],
)
def programme_learners(programme_id: uuid.UUID, db: DbSession) -> list[dict[str, Any]]:
    return identity_service.programme_learners(db, programme_id)
