"""Administration: user management, roles, audit trail and instructor oversight."""
from __future__ import annotations

import uuid

PROGRAMME_SLUG = "sfd-football-data-bootcamp-4-week"


def test_admin_can_list_users_roles_and_audit(client, admin_headers):
    users = client.get("/api/v1/admin/users", headers=admin_headers)
    assert users.status_code == 200
    emails = {user["email"] for user in users.json()}
    assert {"admin@sfd.academy", "instructor@sfd.academy", "learner@sfd.academy"} <= emails

    roles = client.get("/api/v1/admin/roles", headers=admin_headers)
    assert roles.status_code == 200
    by_name = {role["name"]: role for role in roles.json()}
    assert set(by_name) == {"learner", "instructor", "admin"}
    assert "curriculum:write" in by_name["instructor"]["permissions"]
    assert "curriculum:write" not in by_name["learner"]["permissions"]
    assert "audit:read" in by_name["admin"]["permissions"]

    audit = client.get("/api/v1/admin/audit-logs", headers=admin_headers, params={"limit": 20})
    assert audit.status_code == 200
    actions = {entry["action"] for entry in audit.json()}
    assert "auth.login" in actions


def test_instructor_cannot_manage_users(client, instructor_headers):
    response = client.get("/api/v1/admin/users", headers=instructor_headers)
    assert response.status_code == 403


def test_instructor_can_see_programme_learners(client, instructor_headers, fresh_learner):
    headers, _ = fresh_learner()
    programme = client.get("/api/v1/curriculum/programmes", headers=headers).json()[0]
    client.post(
        "/api/v1/learning/enroll", headers=headers, json={"programme_slug": PROGRAMME_SLUG}
    )
    response = client.get(
        f"/api/v1/admin/programmes/{programme['id']}/learners", headers=instructor_headers
    )
    assert response.status_code == 200
    rows = response.json()
    assert any(row["lessons_total"] == 17 for row in rows)


def test_admin_user_lifecycle(client, admin_headers):
    email = f"new-instructor-{uuid.uuid4().hex[:8]}@sfd.academy"
    created = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "email": email,
            "password": "StrongPass!2026",
            "full_name": "New Instructor",
            "roles": ["instructor"],
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]
    assert created.json()["roles"] == ["instructor"]

    login = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPass!2026"})
    assert login.status_code == 200

    deactivated = client.patch(
        f"/api/v1/admin/users/{user_id}", headers=admin_headers, json={"is_active": False}
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    blocked = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass!2026"}
    )
    assert blocked.status_code == 401


def test_admin_cannot_deactivate_self(client, admin_headers):
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    response = client.patch(
        f"/api/v1/admin/users/{me['id']}", headers=admin_headers, json={"is_active": False}
    )
    assert response.status_code == 409
