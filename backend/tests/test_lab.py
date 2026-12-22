"""Coding laboratory: sandbox isolation, statuses, rate limits and AI code review."""
from __future__ import annotations

from app.core.config import get_settings
from app.services import lab_service


def _run(client, headers, code: str):
    return client.post("/api/v1/labs/runs", headers=headers, json={"code": code})


def test_successful_run_returns_stdout(client, fresh_learner):
    headers, _ = fresh_learner()
    response = _run(client, headers, 'completed, attempted = 57, 65\nprint(round(completed/attempted*100, 1))')
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stdout"].strip() == "87.7"
    assert body["exit_code"] == 0
    assert body["timed_out"] is False


def test_syntax_error_is_reported(client, fresh_learner):
    headers, _ = fresh_learner()
    body = _run(client, headers, "def broken(:\n    pass").json()
    assert body["status"] == "syntax_error"
    assert "SyntaxError" in body["stderr"]


def test_runtime_error_is_reported(client, fresh_learner):
    headers, _ = fresh_learner()
    body = _run(client, headers, "minutes = 0\nprint(90 / minutes)").json()
    assert body["status"] == "runtime_error"
    assert "ZeroDivisionError" in body["stderr"]


def test_allow_listed_import_works(client, fresh_learner):
    headers, _ = fresh_learner()
    body = _run(client, headers, "import math\nprint(round(math.pi, 2))").json()
    assert body["status"] == "succeeded"
    assert body["stdout"].strip() == "3.14"


def test_blocked_import_is_rejected(client, fresh_learner):
    headers, _ = fresh_learner()
    body = _run(client, headers, "import os\nprint(os.getcwd())").json()
    assert body["status"] == "rejected"
    assert "not available" in body["stderr"]


def test_timeout_is_enforced_by_the_parent(client, fresh_learner, monkeypatch):
    headers, _ = fresh_learner()
    short = get_settings().model_copy(
        update={"sandbox_timeout_seconds": 0.5, "sandbox_runs_per_minute": 100}
    )
    monkeypatch.setattr(lab_service, "get_settings", lambda: short)
    body = _run(client, headers, "import time\ntime.sleep(30)\nprint('never')").json()
    assert body["status"] == "timeout"
    assert body["timed_out"] is True
    assert "time limit" in body["stderr"]


def test_run_rate_limit_is_enforced(client, fresh_learner, monkeypatch):
    headers, _ = fresh_learner()
    limited = get_settings().model_copy(update={"sandbox_runs_per_minute": 1})
    monkeypatch.setattr(lab_service, "get_settings", lambda: limited)
    assert _run(client, headers, "print(1)").status_code == 201
    second = _run(client, headers, "print(2)")
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"


def test_ai_code_review_is_recorded(client, fresh_learner):
    headers, _ = fresh_learner()
    run = _run(client, headers, "print('passing accuracy')").json()
    review = client.post(f"/api/v1/labs/runs/{run['id']}/review", headers=headers)
    assert review.status_code == 200, review.text
    body = review.json()
    assert body["review"]
    assert body["provider"] == "offline"
    detail = client.get(f"/api/v1/labs/runs/{run['id']}", headers=headers).json()
    assert detail["ai_review"] == body["review"]


def test_other_learners_cannot_read_a_run(client, fresh_learner):
    owner_headers, _ = fresh_learner()
    other_headers, _ = fresh_learner()
    run = _run(client, owner_headers, "print('mine')").json()
    response = client.get(f"/api/v1/labs/runs/{run['id']}", headers=other_headers)
    assert response.status_code == 403
