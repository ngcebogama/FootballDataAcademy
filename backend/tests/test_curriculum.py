"""Curriculum browsing, authoring, permissions and plug-and-play import/export."""
from __future__ import annotations

import uuid

PROGRAMME_SLUG = "sfd-football-data-bootcamp-4-week"


def test_seeded_programme_has_four_modules_and_seventeen_lessons(client, learner_headers):
    response = client.get("/api/v1/curriculum/programmes", headers=learner_headers)
    assert response.status_code == 200
    programmes = response.json()
    assert len(programmes) == 1
    assert programmes[0]["slug"] == PROGRAMME_SLUG
    assert programmes[0]["module_count"] == 4
    assert programmes[0]["lesson_count"] == 17


def test_programme_detail_contains_ordered_lessons(client, learner_headers):
    response = client.get(
        f"/api/v1/curriculum/programmes/{PROGRAMME_SLUG}", headers=learner_headers
    )
    assert response.status_code == 200
    detail = response.json()
    assert len(detail["modules"]) == 4
    week_one = detail["modules"][0]
    assert week_one["slug"] == "week-1"
    assert len(week_one["lessons"]) == 4
    assert week_one["lessons"][0]["title"] == "Data literacy for football"


def test_lesson_detail_has_blocks_and_competencies(client, learner_headers):
    programme = client.get(
        f"/api/v1/curriculum/programmes/{PROGRAMME_SLUG}", headers=learner_headers
    ).json()
    lesson_id = programme["modules"][1]["lessons"][1]["id"]
    response = client.get(f"/api/v1/curriculum/lessons/{lesson_id}", headers=learner_headers)
    assert response.status_code == 200
    lesson = response.json()
    kinds = [block["kind"] for block in lesson["blocks"]]
    assert kinds == [
        "concept",
        "football_application",
        "code_example",
        "exercise",
        "deliverable",
    ]
    code_block = next(b for b in lesson["blocks"] if b["kind"] == "code_example")
    assert "\n" in code_block["code"]
    assert lesson["competencies"], "lesson should declare competencies"
    assert lesson["programme_slug"] == PROGRAMME_SLUG


def test_learner_cannot_author_curriculum(client, learner_headers):
    response = client.post(
        "/api/v1/curriculum/programmes",
        headers=learner_headers,
        json={"slug": "hacked", "title": "Hacked"},
    )
    assert response.status_code == 403


def test_instructor_can_author_and_export_curriculum(client, instructor_headers):
    slug = f"test-curriculum-{uuid.uuid4().hex[:6]}"
    created = client.post(
        "/api/v1/curriculum/programmes",
        headers=instructor_headers,
        json={"slug": slug, "title": "Test intensive", "duration_weeks": 1},
    )
    assert created.status_code == 201, created.text
    programme_id = created.json()["id"]

    module = client.post(
        f"/api/v1/curriculum/programmes/{programme_id}/modules",
        headers=instructor_headers,
        json={"slug": "week-1", "title": "Week 1 — Foundations"},
    )
    assert module.status_code == 201, module.text
    module_id = module.json()["id"]

    lesson = client.post(
        f"/api/v1/curriculum/modules/{module_id}/lessons",
        headers=instructor_headers,
        json={
            "slug": "first-steps",
            "title": "First steps",
            "topic": "Records",
            "objective": "Describe a football record",
            "competency_codes": ["DATA.LITERACY"],
        },
    )
    assert lesson.status_code == 201, lesson.text
    lesson_id = lesson.json()["id"]

    blocks = client.put(
        f"/api/v1/curriculum/lessons/{lesson_id}/blocks",
        headers=instructor_headers,
        json={"blocks": [{"kind": "concept", "title": "Core", "body": "A record has fields."}]},
    )
    assert blocks.status_code == 200, blocks.text
    assert len(blocks.json()["blocks"]) == 1

    exported = client.get(f"/api/v1/curriculum/export/{slug}", headers=instructor_headers)
    assert exported.status_code == 200
    outline = exported.json()
    assert outline["programme"]["slug"] == slug
    assert len(outline["modules"]) == 1
    assert outline["modules"][0]["lessons"][0]["slug"] == "first-steps"


def test_import_is_idempotent_and_bumps_version(client, instructor_headers):
    slug = f"import-test-{uuid.uuid4().hex[:6]}"
    outline = {
        "programme": {"slug": slug, "title": "Imported programme", "duration_weeks": 2},
        "competencies": [{"code": "TEST.ONE", "name": "Test competency", "domain": "general"}],
        "modules": [
            {
                "slug": "week-1",
                "title": "Week 1 — Imported",
                "lessons": [
                    {
                        "slug": "imported-lesson",
                        "title": "Imported lesson",
                        "topic": "Import",
                        "objective": "Verify plug-and-play import",
                        "competency_codes": ["TEST.ONE"],
                        "blocks": [
                            {"kind": "concept", "title": "Core", "body": "Imported content body"}
                        ],
                    }
                ],
            }
        ],
        "quizzes": [
            {
                "slug": f"quiz-{slug}",
                "title": "Imported quiz",
                "questions": [
                    {
                        "prompt": "Is JSON text based?",
                        "options": ["Yes", "No"],
                        "correct_index": 0,
                        "explanation": "JSON is a text format.",
                        "competency_code": "TEST.ONE",
                    }
                ],
            }
        ],
        "projects": [{"slug": f"project-{slug}", "title": "Imported project", "checklist": ["a"]}],
    }
    first = client.post(
        "/api/v1/curriculum/import",
        headers=instructor_headers,
        json={"payload": outline, "replace_existing": True},
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["lessons"] == 1 and first_body["quizzes"] == 1

    second = client.post(
        "/api/v1/curriculum/import",
        headers=instructor_headers,
        json={"payload": outline, "replace_existing": True},
    )
    assert second.status_code == 200
    assert second.json()["version"] == first_body["version"] + 1
    assert second.json()["lessons"] == 1


def test_import_rejects_invalid_document(client, instructor_headers):
    response = client.post(
        "/api/v1/curriculum/import",
        headers=instructor_headers,
        json={"payload": {"modules": []}},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


def test_invalid_slug_is_a_validation_error(client, instructor_headers):
    response = client.post(
        "/api/v1/curriculum/programmes",
        headers=instructor_headers,
        json={"slug": "Not A Slug!", "title": "Bad"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

