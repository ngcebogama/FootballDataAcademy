"""End-to-end smoke test.

Boots the real API (uvicorn) on a throwaway SQLite database, seeds it, then drives the
main learner/instructor journeys over HTTP. Exits non-zero on the first failure.

Usage:  backend/.venv/Scripts/python.exe scripts/smoke_test.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv" / "Scripts" / "python.exe"
if not PYTHON.exists():
    PYTHON = Path(sys.executable)
DB_FILE = BACKEND / "var" / "smoke.db"
STORAGE = BACKEND / "var" / "smoke_storage"
PORT = 8010
BASE = f"http://127.0.0.1:{PORT}/api/v1"

ENV = {
    **os.environ,
    "SFD_ENVIRONMENT": "local",
    "SFD_DATABASE_URL": f"sqlite:///{DB_FILE.as_posix()}",
    "SFD_STORAGE_LOCAL_ROOT": str(STORAGE),
    "SFD_AI_API_KEY": "",
    "SFD_SEED_DEMO_DATA": "true",
    "SFD_LOG_LEVEL": "WARNING",
}


def run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, cwd=BACKEND, env=ENV, check=False, text=True, capture_output=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        raise SystemExit(f"command failed: {' '.join(cmd)}")


def step(label: str) -> None:
    print(f"  ok  {label}")


def main() -> int:
    if DB_FILE.exists():
        DB_FILE.unlink()
    if STORAGE.exists():
        shutil.rmtree(STORAGE)
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)

    print("Preparing database (alembic upgrade head + seed)")
    run([str(PYTHON), "-m", "alembic", "upgrade", "head"])
    run([str(PYTHON), "-m", "app.db.seed"])

    print(f"Starting uvicorn on port {PORT}")
    server = subprocess.Popen(
        [str(PYTHON), "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"],
        cwd=BACKEND,
        env=ENV,
    )
    try:
        client = httpx.Client(base_url=BASE, timeout=30.0)
        deadline = time.time() + 90
        ready = None
        while time.time() < deadline:
            try:
                response = client.get("/health/ready")
                if response.status_code == 200:
                    ready = response
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1.5)
        if ready is None:
            raise SystemExit("API did not become ready in time")
        step(
            f"health/ready -> {ready.json()['status']} "
            f"(db={ready.json()['database']}, ai={ready.json()['ai_provider']})"
        )

        def login(email: str, password: str) -> dict[str, str]:
            response = client.post("/auth/login", json={"email": email, "password": password})
            assert response.status_code == 200, response.text
            return {"Authorization": f"Bearer {response.json()['access_token']}"}

        learner = login("learner@sfd.academy", "Learner!2026")
        instructor = login("instructor@sfd.academy", "Instructor!2026")
        admin = login("admin@sfd.academy", "ChangeMe!2026")
        step("login as learner, instructor and admin")

        programmes = client.get("/curriculum/programmes", headers=learner).json()
        assert programmes and programmes[0]["lesson_count"] == 17, programmes
        detail = client.get(f"/curriculum/programmes/{programmes[0]['slug']}", headers=learner).json()
        first_lesson = detail["modules"][0]["lessons"][0]
        lesson = client.get(f"/curriculum/lessons/{first_lesson['id']}", headers=learner).json()
        assert len(lesson["blocks"]) == 5, lesson["blocks"]
        step(
            f"curriculum: {programmes[0]['module_count']} modules / {programmes[0]['lesson_count']} lessons, "
            f"lesson has {len(lesson['blocks'])} blocks"
        )

        enrolled = client.post(
            "/learning/enroll", headers=learner, json={"programme_slug": programmes[0]["slug"]}
        )
        assert enrolled.status_code == 201, enrolled.text
        progress = client.put(
            f"/learning/lessons/{first_lesson['id']}/progress",
            headers=learner,
            json={"status": "completed", "time_spent_seconds": 120},
        )
        assert progress.status_code == 200, progress.text
        dashboard = client.get("/learning/dashboard", headers=learner).json()
        assert dashboard["lessons_completed"] == 1, dashboard
        step(f"learning: enrolment progress {dashboard['progress_percent']}% after 1 lesson")

        run_code = client.post(
            "/labs/runs",
            headers=learner,
            json={
                "code": "completed, attempted = 57, 65\nprint(round(completed / attempted * 100, 1))",
                "lesson_id": first_lesson["id"],
            },
        )
        assert run_code.status_code == 201, run_code.text
        assert run_code.json()["status"] == "succeeded", run_code.json()
        assert run_code.json()["stdout"].strip() == "87.7", run_code.json()
        review = client.post(f"/labs/runs/{run_code.json()['id']}/review", headers=learner)
        assert review.status_code == 200 and review.json()["review"], review.text
        step("coding lab: sandbox run produced 87.7 and an AI code review")

        conversation = client.post(
            "/tutor/conversations",
            headers=learner,
            json={"lesson_id": first_lesson["id"], "mode": "tutor"},
        )
        assert conversation.status_code == 201, conversation.text
        chat = client.post(
            f"/tutor/conversations/{conversation.json()['id']}/messages",
            headers=learner,
            json={"message": "Explain JSON objects with a football example."},
        )
        assert chat.status_code == 200, chat.text
        assert chat.json()["usage"]["total_tokens"] > 0
        step(
            f"tutor: {chat.json()['usage']['provider']} provider replied "
            f"({chat.json()['usage']['total_tokens']} tokens)"
        )

        quizzes = client.get("/assessments/quizzes", headers=learner).json()
        attempt = client.post(f"/assessments/quizzes/{quizzes[0]['id']}/attempts", headers=learner)
        assert attempt.status_code == 201, attempt.text
        questions = attempt.json()["quiz"]["questions"]
        assert all("correct_index" not in q for q in questions)
        submitted = client.post(
            f"/assessments/attempts/{attempt.json()['attempt_id']}/submit",
            headers=learner,
            json={
                "answers": [
                    {"question_id": q["id"], "response": {"selected_index": 0}} for q in questions
                ]
            },
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["status"] == "graded", submitted.json()
        step(
            f"assessment: graded {submitted.json()['score']}/{submitted.json()['max_score']} "
            f"({submitted.json()['percentage']}%)"
        )

        datasets = client.get("/datasets", headers=learner).json()
        assert len(datasets) == 3, datasets
        preview = client.get(f"/datasets/{datasets[0]['id']}/preview?limit=5", headers=learner).json()
        assert preview["rows"], preview
        projects = client.get("/projects", headers=learner).json()
        assert projects, projects
        step(
            f"datasets: {len(datasets)} registered, preview returned {len(preview['rows'])} rows; "
            f"{len(projects)} projects listed"
        )

        note = client.post(
            "/learning/notes",
            headers=learner,
            json={"title": "First note", "content": "Passing accuracy = completed / attempted * 100"},
        )
        assert note.status_code == 201, note.text
        step("notebook: note persisted server-side")

        submission = client.post(
            "/projects/submissions",
            headers=learner,
            json={
                "project_id": projects[0]["id"],
                "title": "SFD data dictionary",
                "content": "Player, team, match and event entities documented.",
                "submit": True,
            },
        )
        assert submission.status_code == 201, submission.text
        graded = client.post(
            f"/projects/submissions/{submission.json()['id']}/review",
            headers=instructor,
            json={"status": "graded", "score": 90, "max_score": 100, "feedback": "Strong work."},
        )
        assert graded.status_code == 200 and graded.json()["status"] == "graded", graded.text
        step("projects: submission graded by the instructor")

        outline = client.get(f"/curriculum/export/{programmes[0]['slug']}", headers=instructor)
        assert outline.status_code == 200, outline.text
        reimport = client.post(
            "/curriculum/import",
            headers=instructor,
            json={"payload": outline.json(), "replace_existing": True},
        )
        assert reimport.status_code == 200 and reimport.json()["lessons"] == 17, reimport.text
        step(f"curriculum round-trip: exported and re-imported (now version {reimport.json()['version']})")

        usage = client.get("/tutor/usage", headers=admin)
        assert usage.status_code == 200 and usage.json()["requests"] >= 1, usage.text
        audit = client.get("/admin/audit-logs?limit=5", headers=admin)
        assert audit.status_code == 200 and audit.json(), audit.text
        forbidden = client.get("/admin/users", headers=learner)
        assert forbidden.status_code == 403, forbidden.text
        step(
            f"admin: AI requests={usage.json()['requests']}, audit entries returned, "
            "learner blocked from /admin/users with 403"
        )

        print("\nSMOKE TEST PASSED")
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())


