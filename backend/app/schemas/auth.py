"""Authentication and user contracts."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ORMModel


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=512)


class UserSummary(ORMModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    roles: list[str]
    is_active: bool


class UserDetail(UserSummary):
    permissions: list[str]
    created_at: datetime
    last_login_at: datetime | None = None


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserDetail


class UserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(default="", max_length=200)
    roles: list[str] = Field(default_factory=lambda: ["learner"])


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    roles: list[str] | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)


class RoleOut(ORMModel):
    name: str
    description: str
    permissions: list[str]
