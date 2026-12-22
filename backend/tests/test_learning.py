"""Enrolment, derived progress, lesson completion and the notebook."""
from __future__ import annotations

import uuid

PROGRAMME_SLUG = "sfd-football-data-bootcamp-4-week"


def _lessons(client, headers) -> list[dict]:
    detail = client.get(
        f"/api/v1/curriculum/programmes/{PROGRAMME_SLUG}", headers=headers
    ).json()
    return [lesson for module in detail["modules"] for lesson in module["lessons"]]


def test_dashboard_starts_empty_for_new_learner(client, fresh_learner):
    headers, _ = fresh_learner()
    response = client.get("/api/v1/learning/dashboard", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["enrollments"] == []
    assert body["lessons_total"] == 0
    assert body["progress_percent"] == 0


def test_enrol_and_complete_a_lesson_updates_progress(client, fresh_learner):
    headers, _ = fresh_learner()
    enrolled = client.post(
        "/api/v1/learning/enroll", headers=headers, json={"programme_slug": PROGRAMME_SLUG}
    )
    assert enrolled.status_code == 201
    assert enrolled.json()["lessons_total"] == 17
    assert enrolled.json()["progress_percent"] == 0

    lesson = _lessons(client, headers)[0]
    progress = client.put(
        f"/api/v1/learning/lessons/{lesson['id']}/progress",
        headers=headers,
        json={"status": "completed", "time_spent_seconds": 300},
    )
    assert progress.status_code == 200
    assert progress.json()["status"] == "completed"

    dashboard = client.get("/api/v1/learning/dashboard", headers=headers).json()
    assert dashboard["lessons_completed"] == 1
    assert dashboard["enrollments"][0]["progress_percent"] == round(1 / 17 * 100)


def test_progress_requires_a_real_lesson(client, fresh_learner):
    headers, _ = fresh_learner()
    response = client.put(
        f"/api/v1/learning/lessons/{uuid.uuid4()}/progress",
        headers=headers,
        json={"status": "in_progress"},
    )
    assert response.status_code == 404


def test_completing_every_lesson_completes_the_enrollment(client, fresh_learner, instructor_headers):
    slug = f"mini-{uuid.uuid4().hex[:6]}"
    created = client.post(
        "/api/v1/curriculum/programmes",
        headers=instructor_headers,
        json={"slug": slug, "title": "Mini programme", "duration_weeks": 1},
    ).json()
    module = client.post(
        f"/api/v1/curriculum/programmes/{created['id']}/modules",
        headers=instructor_headers,
        json={"slug": "week-1", "title": "Week 1 — Mini"},
    ).json()
    lesson = client.post(
        f"/api/v1/curriculum/modules/{module['id']}/lessons",
        headers=instructor_headers,
        json={"slug": "only-lesson", "title": "Only lesson"},
    ).json()

    headers, _ = fresh_learner()
    client.put(
        f"/api/v1/learning/lessons/{lesson['id']}/progress",
        headers=headers,
        json={"status": "completed"},
    )
    dashboard = client.get("/api/v1/learning/dashboard", headers=headers).json()
    assert dashboard["enrollments"][0]["status"] == "completed"
    assert dashboard["enrollments"][0]["completed_at"] is not None


def test_notebook_crud_and_ownership(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()

    created = client.post(
        "/api/v1/learning/notes",
        headers=owner_headers,
        json={"title": "Passing accuracy", "content": "completed / attempted * 100"},
    )
    assert created.status_code == 201
    note_id = created.json()["id"]

    listed = client.get("/api/v1/learning/notes", headers=owner_headers).json()
    assert len(listed) == 1

    updated = client.patch(
        f"/api/v1/learning/notes/{note_id}",
        headers=owner_headers,
        json={"content": "Guard against zero attempts."},
    )
    assert updated.status_code == 200
    assert updated.json()["content"] == "Guard against zero attempts."

    forbidden = client.patch(
        f"/api/v1/learning/notes/{note_id}",
        headers=other_headers,
        json={"content": "tampering"},
    )
    assert forbidden.status_code == 403

    deleted = client.delete(f"/api/v1/learning/notes/{note_id}", headers=owner_headers)
    assert deleted.status_code == 200
