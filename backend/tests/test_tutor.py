"""AI tutor: context assembly, persistence, usage accounting and guardrails."""
from __future__ import annotations

import uuid

from app.core.config import get_settings
from app.services import tutor_service


def _lesson_id(client, headers) -> str:
    programmes = client.get("/api/v1/curriculum/programmes", headers=headers).json()
    detail = client.get(
        f"/api/v1/curriculum/programmes/{programmes[0]['slug']}", headers=headers
    ).json()
    return detail["modules"][0]["lessons"][0]["id"]


def test_tutor_info_reports_offline_provider(client, learner_headers):
    info = client.get("/api/v1/tutor/info", headers=learner_headers).json()
    assert info["provider"] == "offline"
    assert info["online"] is False
    assert info["monthly_budget_usd"] == 25.0


def test_conversation_persists_messages_and_usage(client, fresh_learner, admin_headers):
    headers, _ = fresh_learner()
    lesson_id = _lesson_id(client, headers)
    created = client.post(
        "/api/v1/tutor/conversations",
        headers=headers,
        json={"lesson_id": lesson_id, "title": "", "mode": "tutor"},
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["id"]

    reply = client.post(
        f"/api/v1/tutor/conversations/{conversation_id}/messages",
        headers=headers,
        json={"message": "Explain JSON objects using a football example."},
    )
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["message"]["role"] == "assistant"
    assert "Lesson focus" in body["message"]["content"]
    assert body["usage"]["provider"] == "offline"
    assert body["usage"]["total_tokens"] > 0
    assert body["usage"]["cost_usd"] >= 0

    detail = client.get(
        f"/api/v1/tutor/conversations/{conversation_id}", headers=headers
    ).json()
    assert len(detail["messages"]) == 2
    assert detail["title"].startswith("Explain JSON")

    usage = client.get("/api/v1/tutor/usage", headers=admin_headers)
    assert usage.status_code == 200
    assert usage.json()["requests"] >= 1
    assert any(row["purpose"] == "tutor" for row in usage.json()["by_purpose"])


def test_conversations_are_private(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()
    created = client.post(
        "/api/v1/tutor/conversations", headers=owner_headers, json={"mode": "tutor"}
    ).json()
    response = client.get(
        f"/api/v1/tutor/conversations/{created['id']}", headers=other_headers
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


def test_learner_cannot_read_global_usage(client, learner_headers):
    response = client.get("/api/v1/tutor/usage", headers=learner_headers)
    assert response.status_code == 403


def test_monthly_budget_guard_blocks_requests(client, fresh_learner, monkeypatch):
    headers, _ = fresh_learner()
    created = client.post(
        "/api/v1/tutor/conversations", headers=headers, json={"mode": "tutor"}
    ).json()
    exhausted = get_settings().model_copy(update={"ai_monthly_budget_usd": 0.0})
    monkeypatch.setattr(tutor_service, "get_settings", lambda: exhausted)
    response = client.post(
        f"/api/v1/tutor/conversations/{created['id']}/messages",
        headers=headers,
        json={"message": "Should this be blocked?"},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "ai_budget_exceeded"


def test_unknown_conversation_returns_404(client, learner_headers):
    response = client.get(f"/api/v1/tutor/conversations/{uuid.uuid4()}", headers=learner_headers)
    assert response.status_code == 404
