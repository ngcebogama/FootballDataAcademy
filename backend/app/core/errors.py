"""Domain error types and the standard HTTP error envelope."""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base error translated into the JSON error envelope by the API layer."""

    code = "app_error"
    status_code = 400

    def __init__(self, message: str, *, details: Any = None, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class BadRequest(AppError):
    code = "bad_request"
    status_code = 400


class InvalidState(AppError):
    code = "invalid_state"
    status_code = 400


class NotAuthenticated(AppError):
    code = "not_authenticated"
    status_code = 401


class InvalidCredentials(AppError):
    code = "invalid_credentials"
    status_code = 401


class TokenExpired(AppError):
    code = "token_expired"
    status_code = 401


class PermissionDenied(AppError):
    code = "permission_denied"
    status_code = 403


class NotEnrolled(AppError):
    code = "not_enrolled"
    status_code = 403


class NotFound(AppError):
    code = "not_found"
    status_code = 404


class Conflict(AppError):
    code = "conflict"
    status_code = 409


class PayloadTooLarge(AppError):
    code = "payload_too_large"
    status_code = 413


class RateLimited(AppError):
    code = "rate_limited"
    status_code = 429


class BudgetExceeded(AppError):
    code = "ai_budget_exceeded"
    status_code = 429


class ProviderError(AppError):
    code = "ai_provider_error"
    status_code = 502


def error_envelope(
    code: str, message: str, *, details: Any = None, request_id: str | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        payload["details"] = details
    if request_id:
        payload["request_id"] = request_id
    return {"error": payload}
