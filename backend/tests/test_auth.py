"""Authentication, token rotation and authorisation boundaries."""
from __future__ import annotations

import uuid

from tests.conftest import LEARNER


def _register(client, email: str | None = None, password: str = "FootballData!2026"):
    email = email or f"user-{uuid.uuid4().hex[:8]}@students.sfd.academy"
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "New Learner"},
    )


def test_register_returns_tokens_and_learner_role(client):
    response = _register(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["roles"] == ["learner"]
    assert "ai:use" in body["user"]["permissions"]
    assert "users:manage" not in body["user"]["permissions"]


def test_register_rejects_duplicate_email(client):
    email = f"dupe-{uuid.uuid4().hex[:8]}@students.sfd.academy"
    assert _register(client, email).status_code == 201
    duplicate = _register(client, email)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


def test_register_rejects_weak_password(client):
    too_short = _register(client, password="short")
    assert too_short.status_code == 422
    assert too_short.json()["error"]["code"] == "validation_error"

    # Long enough for the schema but fails the password policy (no digit).
    weak = _register(client, password="abcdefghijkl")
    assert weak.status_code == 400
    assert weak.json()["error"]["code"] == "weak_password"


def test_login_with_wrong_password_is_rejected(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": LEARNER[0], "password": "WrongPassword!1"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_me_requires_authentication(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_me_returns_permissions(client, learner_headers):
    response = client.get("/api/v1/auth/me", headers=learner_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == LEARNER[0]
    assert body["roles"] == ["learner"]


def test_refresh_rotates_and_blocks_token_reuse(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": LEARNER[0], "password": LEARNER[1]}
    )
    first_refresh = response.json()["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rotated.status_code == 200, rotated.text
    second_refresh = rotated.json()["refresh_token"]
    assert second_refresh != first_refresh

    # Re-using the old token is detected and revokes the whole family.
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reused.status_code == 401

    after_theft = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert after_theft.status_code == 401


def test_logout_revokes_refresh_token(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": LEARNER[0], "password": LEARNER[1]}
    )
    payload = response.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    logout = client.post(
        "/api/v1/auth/logout", json={"refresh_token": payload["refresh_token"]}, headers=headers
    )
    assert logout.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": payload["refresh_token"]}).status_code == 401


def test_invalid_access_token_is_rejected(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401


def test_learner_cannot_reach_admin_endpoints(client, learner_headers):
    response = client.get("/api/v1/admin/users", headers=learner_headers)
    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "permission_denied"
    assert "users:manage" in error["details"]["missing_permissions"]


def test_login_throttle_after_repeated_failures(client):
    email = f"throttle-{uuid.uuid4().hex[:8]}@students.sfd.academy"
    assert _register(client, email).status_code == 201
    for _ in range(10):
        client.post("/api/v1/auth/login", json={"email": email, "password": "WrongPass!1"})
    blocked = client.post("/api/v1/auth/login", json={"email": email, "password": "WrongPass!1"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
