"""Practical projects, instructor review and the learner portfolio."""
from __future__ import annotations

import uuid


def _projects(client, headers) -> list[dict]:
    """Projects of the seeded bootcamp programme (other tests may import more)."""
    programmes = client.get("/api/v1/curriculum/programmes", headers=headers).json()
    bootcamp = next(p for p in programmes if p["slug"] == "sfd-football-data-bootcamp-4-week")
    response = client.get(
        "/api/v1/projects", headers=headers, params={"programme_id": bootcamp["id"]}
    )
    assert response.status_code == 200
    return response.json()


def test_seeded_projects_have_checklists(client, learner_headers):
    projects = _projects(client, learner_headers)
    assert len(projects) == 4
    assert all(len(project["checklist"]) == 5 for project in projects)
    assert projects[0]["title"].startswith("Week 1")


def test_submission_lifecycle_with_instructor_review(client, fresh_learner, instructor_headers):
    headers, _ = fresh_learner()
    project = _projects(client, headers)[0]

    created = client.post(
        "/api/v1/projects/submissions",
        headers=headers,
        json={
            "project_id": project["id"],
            "title": "SFD data dictionary",
            "content": "Player, team, match and event entities documented.",
            "submit": False,
        },
    )
    assert created.status_code == 201, created.text
    submission_id = created.json()["id"]
    assert created.json()["status"] == "draft"

    submitted = client.patch(
        f"/api/v1/projects/submissions/{submission_id}",
        headers=headers,
        json={"submit": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"
    assert submitted.json()["submitted_at"] is not None

    forbidden = client.post(
        f"/api/v1/projects/submissions/{submission_id}/review",
        headers=headers,
        json={"status": "graded", "score": 100, "max_score": 100, "feedback": "self marked"},
    )
    assert forbidden.status_code == 403

    reviewed = client.post(
        f"/api/v1/projects/submissions/{submission_id}/review",
        headers=instructor_headers,
        json={"status": "graded", "score": 85, "max_score": 100, "feedback": "Solid dictionary."},
    )
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["status"] == "graded"
    assert body["score"] == 85.0
    assert body["feedback"] == "Solid dictionary."
    assert body["reviewed_by_id"]

    locked = client.patch(
        f"/api/v1/projects/submissions/{submission_id}",
        headers=headers,
        json={"content": "trying to edit after grading"},
    )
    assert locked.status_code == 400
    assert locked.json()["error"]["code"] == "invalid_state"


def test_submissions_are_private(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()
    project = _projects(client, owner_headers)[0]
    created = client.post(
        "/api/v1/projects/submissions",
        headers=owner_headers,
        json={"project_id": project["id"], "title": "Private draft", "content": "draft"},
    ).json()
    response = client.get(
        f"/api/v1/projects/submissions/{created['id']}", headers=other_headers
    )
    assert response.status_code == 404


def test_portfolio_add_list_delete(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()

    created = client.post(
        "/api/v1/portfolio",
        headers=owner_headers,
        json={
            "title": "Recruitment shortlist for CM role",
            "summary": "Percentile screening on progressive passes and tackles.",
            "kind": "project_submission",
            "is_public": True,
        },
    )
    assert created.status_code == 201
    item_id = created.json()["id"]

    listed = client.get("/api/v1/portfolio", headers=owner_headers).json()
    assert [item["id"] for item in listed] == [item_id]

    forbidden = client.delete(f"/api/v1/portfolio/{item_id}", headers=other_headers)
    assert forbidden.status_code == 403

    deleted = client.delete(f"/api/v1/portfolio/{item_id}", headers=owner_headers)
    assert deleted.status_code == 200


def test_unknown_project_returns_404(client, learner_headers):
    response = client.post(
        "/api/v1/projects/submissions",
        headers=learner_headers,
        json={"project_id": str(uuid.uuid4()), "title": "Ghost"},
    )
    assert response.status_code == 404
