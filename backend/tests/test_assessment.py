"""Assessment engine: server-side grading, attempts, competency evidence, AI limits."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.assessment import Quiz, QuizQuestion

QUIZ_SLUG = "bootcamp-knowledge-check"


def _quiz(client, headers) -> dict:
    quizzes = client.get("/api/v1/assessments/quizzes", headers=headers).json()
    return next(q for q in quizzes if q["slug"] == QUIZ_SLUG)


def _question_keys(db_session, quiz_id: str) -> list[tuple[str, int]]:
    rows = db_session.scalars(
        select(QuizQuestion)
        .where(QuizQuestion.quiz_id == uuid.UUID(quiz_id))
        .order_by(QuizQuestion.position)
    )
    return [(str(row.id), row.correct_index) for row in rows]


def _start(client, headers, quiz_id: str) -> dict:
    response = client.post(
        f"/api/v1/assessments/quizzes/{quiz_id}/attempts", headers=headers, json={}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_quiz_list_and_detail_hide_correct_answers(client, learner_headers):
    quiz = _quiz(client, learner_headers)
    assert quiz["question_count"] == 10
    detail = client.get(f"/api/v1/assessments/quizzes/{quiz['id']}", headers=learner_headers).json()
    assert len(detail["questions"]) == 10
    for question in detail["questions"]:
        assert "correct_index" not in question
        assert "explanation" not in question


def test_perfect_attempt_is_graded_on_the_server(client, learner_headers, db_session):
    quiz = _quiz(client, learner_headers)
    attempt = _start(client, learner_headers, quiz["id"])
    keys = _question_keys(db_session, quiz["id"])
    answers = [
        {"question_id": question_id, "response": {"selected_index": correct}}
        for question_id, correct in keys
    ]
    submitted = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        headers=learner_headers,
        json={"answers": answers},
    )
    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["status"] == "graded"
    assert body["percentage"] == 100.0
    assert body["passed"] is True
    assert all(answer["is_correct"] for answer in body["answers"])
    assert all(answer["correct_index"] is not None for answer in body["answers"])
    assert all(answer["feedback"] for answer in body["answers"])

    resubmit = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        headers=learner_headers,
        json={"answers": answers},
    )
    assert resubmit.status_code == 400
    assert resubmit.json()["error"]["code"] == "invalid_state"


def test_wrong_answers_score_zero_with_explanations(client, fresh_learner, db_session):
    headers, _ = fresh_learner()
    quiz = _quiz(client, headers)
    attempt = _start(client, headers, quiz["id"])
    keys = _question_keys(db_session, quiz["id"])
    answers = [
        {"question_id": question_id, "response": {"selected_index": (correct + 1) % 4}}
        for question_id, correct in keys
    ]
    body = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        headers=headers,
        json={"answers": answers},
    ).json()
    assert body["percentage"] == 0.0
    assert body["passed"] is False
    assert all(answer["is_correct"] is False for answer in body["answers"])
    assert body["answers"][0]["feedback"].startswith("Not quite.")


def test_attempt_limit_is_enforced(client, fresh_learner, db_session):
    headers, _ = fresh_learner()
    quiz = _quiz(client, headers)
    for _ in range(3):
        attempt = _start(client, headers, quiz["id"])
        client.post(
            f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
            headers=headers,
            json={"answers": []},
        )
    blocked = client.post(
        f"/api/v1/assessments/quizzes/{quiz['id']}/attempts", headers=headers, json={}
    )
    assert blocked.status_code == 400
    assert blocked.json()["error"]["code"] == "invalid_state"


def test_graded_attempt_records_competency_evidence(client, fresh_learner, db_session):
    headers, _ = fresh_learner()
    quiz = _quiz(client, headers)
    attempt = _start(client, headers, quiz["id"])
    keys = _question_keys(db_session, quiz["id"])
    client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        headers=headers,
        json={
            "answers": [
                {"question_id": question_id, "response": {"selected_index": correct}}
                for question_id, correct in keys
            ]
        },
    )
    competencies = client.get("/api/v1/assessments/competencies", headers=headers).json()
    assert competencies, "graded evidence must create competency records"
    assert all(row["score"] == 100.0 for row in competencies)
    assert all(row["evidence_count"] >= 1 for row in competencies)


def test_attempts_are_private_to_the_learner(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()
    quiz = _quiz(client, owner_headers)
    attempt = _start(client, owner_headers, quiz["id"])
    response = client.get(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}", headers=other_headers
    )
    assert response.status_code == 404


def _manual_quiz(db_session) -> tuple[str, str]:
    quiz = Quiz(
        slug=f"manual-{uuid.uuid4().hex[:8]}",
        title="Manual grading quiz",
        kind="lesson_check",
        passing_percentage=50,
        max_attempts=2,
        is_published=True,
    )
    db_session.add(quiz)
    db_session.flush()
    question = QuizQuestion(
        quiz_id=quiz.id,
        kind="short_answer",
        prompt="Explain what per-90 normalisation is.",
        options=[],
        expected_answer=None,
        explanation="Per-90 scales a count to a 90-minute reference.",
        points=4.0,
        position=1,
    )
    db_session.add(question)
    db_session.commit()
    return str(quiz.id), str(question.id)


def test_ai_proposal_cannot_change_a_grade_until_instructor_accepts(
    client, fresh_learner, instructor_headers, db_session
):
    quiz_id, question_id = _manual_quiz(db_session)
    headers, _ = fresh_learner()
    attempt = _start(client, headers, quiz_id)
    attempt_id = attempt["attempt_id"]

    submitted = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        headers=headers,
        json={
            "answers": [
                {"question_id": question_id, "response": {"text": "Scaling a count to 90 minutes."}}
            ]
        },
    ).json()
    assert submitted["status"] == "submitted"
    assert submitted["pending_review"] == 1
    assert submitted["percentage"] == 0.0

    # The learner cannot grade their own work.
    forbidden = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/grade",
        headers=headers,
        json={"question_id": question_id, "awarded_points": 4.0},
    )
    assert forbidden.status_code == 403

    # An AI proposal is recorded but changes nothing authoritative.
    proposed = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/questions/{question_id}/ai-proposal",
        headers=instructor_headers,
        json={},
    )
    assert proposed.status_code == 200, proposed.text
    proposal_body = proposed.json()
    answer = proposal_body["answers"][0]
    assert answer["ai_proposed_points"] == 2.0
    assert answer["awarded_points"] == 0.0
    assert answer["ai_feedback"]
    assert proposal_body["status"] == "submitted"
    assert proposal_body["percentage"] == 0.0

    # Only the instructor decision commits the grade.
    graded = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/grade",
        headers=instructor_headers,
        json={
            "question_id": question_id,
            "awarded_points": 0.0,
            "accept_ai_proposal": True,
            "feedback": "",
        },
    )
    assert graded.status_code == 200, graded.text
    graded_body = graded.json()
    assert graded_body["status"] == "graded"
    assert graded_body["answers"][0]["awarded_points"] == 2.0
    assert graded_body["answers"][0]["graded_by"] == "instructor"
    assert graded_body["percentage"] == 50.0
    assert graded_body["passed"] is True

