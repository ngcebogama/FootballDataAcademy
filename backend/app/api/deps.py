"""Shared FastAPI dependencies: database session, authentication, permissions."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import NotAuthenticated, PermissionDenied
from app.core.logging import user_id_var
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.identity import User

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> User:
    if credentials is None or not credentials.credentials:
        raise NotAuthenticated("Authentication required.")
    payload = decode_access_token(credentials.credentials, get_settings())
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError) as exc:
        raise NotAuthenticated("Access token subject is invalid.") from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise NotAuthenticated("Account is not available.")
    user_id_var.set(str(user.id))
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permissions(*codes: str):
    """Dependency factory: the caller must hold every listed permission."""

    def _dependency(user: CurrentUser) -> User:
        granted = user.permission_codes
        missing = [code for code in codes if code not in granted]
        if missing:
            raise PermissionDenied(
                "You do not have permission to perform this action.",
                details={"missing_permissions": missing},
            )
        return user

    return _dependency


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")[:255]
