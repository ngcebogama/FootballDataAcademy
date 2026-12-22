"""Registration, login, token rotation and throttling."""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    BadRequest,
    Conflict,
    InvalidCredentials,
    NotAuthenticated,
    NotFound,
    RateLimited,
)
from app.core.security import (
    create_access_token,
    ensure_utc,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    utcnow,
    validate_password_strength,
    verify_password,
)
from app.models.identity import RefreshToken, Role, User
from app.schemas.auth import UserDetail, UserSummary

# --- login throttling (in-process; see TD-5 in docs/05-implementation-phases.md) ----
_FAILURES: dict[str, list[datetime]] = {}
_FAILURES_LOCK = threading.Lock()
_MAX_FAILURES = 10
_FAILURE_WINDOW = timedelta(minutes=15)


def _prune(key: str, now: datetime) -> list[datetime]:
    entries = [ts for ts in _FAILURES.get(key, []) if now - ts < _FAILURE_WINDOW]
    if entries:
        _FAILURES[key] = entries
    else:
        _FAILURES.pop(key, None)
    return entries


def reset_throttle() -> None:
    """Test hook."""
    with _FAILURES_LOCK:
        _FAILURES.clear()


def _check_throttle(email: str) -> None:
    now = utcnow()
    with _FAILURES_LOCK:
        entries = _prune(email.lower(), now)
        if len(entries) >= _MAX_FAILURES:
            raise RateLimited(
                "Too many failed sign-in attempts. Try again later.",
                details={"retry_after_seconds": int(_FAILURE_WINDOW.total_seconds())},
            )


def _record_failure(email: str) -> None:
    now = utcnow()
    with _FAILURES_LOCK:
        entries = _prune(email.lower(), now)
        entries.append(now)
        _FAILURES[email.lower()] = entries


def user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        roles=user.role_names,
        is_active=user.is_active,
    )


def user_detail(user: User) -> UserDetail:
    return UserDetail(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        roles=user.role_names,
        is_active=user.is_active,
        permissions=sorted(user.permission_codes),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def get_roles_by_names(db: Session, names: list[str]) -> list[Role]:
    if not names:
        return []
    roles = list(db.scalars(select(Role).where(Role.name.in_(names))))
    found = {role.name for role in roles}
    missing = [name for name in names if name not in found]
    if missing:
        raise NotFound(f"Unknown role(s): {', '.join(missing)}")
    return roles


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str = "",
    roles: list[str] | None = None,
) -> User:
    normalized = email.strip().lower()
    try:
        validate_password_strength(password)
    except ValueError as exc:
        raise BadRequest(str(exc), code="weak_password") from exc
    existing = db.scalar(select(User).where(User.email == normalized))
    if existing:
        raise Conflict("An account with this email already exists.")
    role_names = roles or ["learner"]
    assigned = get_roles_by_names(db, role_names)
    user = User(
        email=normalized,
        hashed_password=hash_password(password),
        full_name=full_name.strip(),
        roles=assigned,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def authenticate(db: Session, *, email: str, password: str) -> User:
    normalized = email.strip().lower()
    _check_throttle(normalized)
    user = db.scalar(select(User).where(User.email == normalized))
    if not user or not verify_password(password, user.hashed_password):
        _record_failure(normalized)
        raise InvalidCredentials("Incorrect email or password.")
    if not user.is_active:
        _record_failure(normalized)
        raise InvalidCredentials("This account has been deactivated.")
    user.last_login_at = utcnow()
    db.flush()
    return user


def issue_tokens(
    db: Session,
    user: User,
    *,
    user_agent: str = "",
    ip_address: str = "",
    settings: Settings | None = None,
) -> tuple[str, str, int]:
    settings = settings or get_settings()
    access_token = create_access_token(str(user.id), settings)
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
            user_agent=user_agent[:255],
            ip_address=ip_address[:64],
        )
    )
    db.flush()
    return access_token, raw_refresh, settings.access_token_ttl_minutes * 60


def _get_token_row(db: Session, raw_token: str) -> RefreshToken | None:
    return db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token))
    )


def revoke_family(db: Session, user_id: uuid.UUID) -> None:
    now = utcnow()
    rows = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
    )
    for row in rows:
        row.revoked_at = now
    db.flush()


def rotate_refresh_token(
    db: Session,
    raw_token: str,
    *,
    user_agent: str = "",
    ip_address: str = "",
    settings: Settings | None = None,
) -> tuple[User, str]:
    settings = settings or get_settings()
    row = _get_token_row(db, raw_token)
    if row is None:
        raise NotAuthenticated("Refresh token is not recognised.")
    if row.revoked_at is not None:
        # Re-use of a rotated token: revoke the whole family (theft detection).
        revoke_family(db, row.user_id)
        raise NotAuthenticated("Refresh token has already been used.")
    if ensure_utc(row.expires_at) <= utcnow():
        row.revoked_at = utcnow()
        db.flush()
        raise NotAuthenticated("Refresh token has expired.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise NotAuthenticated("Account is not available.")

    new_raw = generate_refresh_token()
    replacement = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(new_raw),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=user_agent[:255],
        ip_address=ip_address[:64],
    )
    db.add(replacement)
    db.flush()
    row.revoked_at = utcnow()
    row.replaced_by_id = replacement.id
    db.flush()
    return user, new_raw


def revoke_refresh_token(db: Session, raw_token: str) -> None:
    row = _get_token_row(db, raw_token)
    if row is not None and row.revoked_at is None:
        row.revoked_at = utcnow()
        db.flush()

