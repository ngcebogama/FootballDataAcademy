"""Authentication endpoints: register, login, refresh, logout, me."""
from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.api.deps import CurrentUser, DbSession, client_ip, user_agent
from app.core.config import get_settings
from app.core.security import create_access_token
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserDetail,
)
from app.schemas.common import StatusResponse
from app.services import audit_service, auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: DbSession) -> TokenPair:
    user = auth_service.register_user(
        db, email=payload.email, password=payload.password, full_name=payload.full_name
    )
    access, refresh, expires_in = auth_service.issue_tokens(
        db, user, user_agent=user_agent(request), ip_address=client_ip(request)
    )
    audit_service.record(
        db,
        action="auth.registered",
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        metadata={"email": user.email},
        request=request,
    )
    db.commit()
    return TokenPair(
        access_token=access,
        refresh_token=refresh,
        expires_in=expires_in,
        user=auth_service.user_detail(user),
    )


@router.post("/login", response_model=TokenPair)
def login(payload: LoginRequest, request: Request, db: DbSession) -> TokenPair:
    user = auth_service.authenticate(db, email=payload.email, password=payload.password)
    access, refresh, expires_in = auth_service.issue_tokens(
        db, user, user_agent=user_agent(request), ip_address=client_ip(request)
    )
    audit_service.record(
        db,
        action="auth.login",
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    db.commit()
    return TokenPair(
        access_token=access,
        refresh_token=refresh,
        expires_in=expires_in,
        user=auth_service.user_detail(user),
    )


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, request: Request, db: DbSession) -> TokenPair:
    settings = get_settings()
    user, new_refresh = auth_service.rotate_refresh_token(
        db,
        payload.refresh_token,
        user_agent=user_agent(request),
        ip_address=client_ip(request),
    )
    access = create_access_token(str(user.id), settings)
    db.commit()
    return TokenPair(
        access_token=access,
        refresh_token=new_refresh,
        expires_in=settings.access_token_ttl_minutes * 60,
        user=auth_service.user_detail(user),
    )


@router.post("/logout", response_model=StatusResponse)
def logout(payload: LogoutRequest, request: Request, db: DbSession, user: CurrentUser) -> StatusResponse:
    auth_service.revoke_refresh_token(db, payload.refresh_token)
    audit_service.record(
        db,
        action="auth.logout",
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    db.commit()
    return StatusResponse(status="ok", detail="Refresh token revoked.")


@router.get("/me", response_model=UserDetail)
def me(user: CurrentUser) -> UserDetail:
    return auth_service.user_detail(user)
