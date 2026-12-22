"""Shared pytest fixtures: in-memory SQLite, seeded RBAC/curriculum, authenticated clients."""
from __future__ import annotations

import os
import tempfile
import uuid

os.environ["SFD_ENVIRONMENT"] = "test"
os.environ["SFD_SECRET_KEY"] = "test-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz"
os.environ["SFD_AI_API_KEY"] = ""
os.environ["SFD_AI_MONTHLY_BUDGET_USD"] = "25.0"
os.environ["SFD_AI_USER_REQUESTS_PER_HOUR"] = "500"
os.environ["SFD_SEED_DEMO_DATA"] = "false"
os.environ["SFD_SANDBOX_RUNS_PER_MINUTE"] = "200"
os.environ["SFD_SANDBOX_TIMEOUT_SECONDS"] = "3"
os.environ["SFD_LOG_LEVEL"] = "WARNING"
os.environ["SFD_STORAGE_LOCAL_ROOT"] = tempfile.mkdtemp(prefix="sfd_test_storage_")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401
from app.db import seed as seeder  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = ("admin@sfd.academy", "AdminPass!2026")
INSTRUCTOR = ("instructor@sfd.academy", "Instructor!2026")
LEARNER = ("learner@sfd.academy", "Learner!2026")

engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(engine)


@pytest.fixture(scope="session", autouse=True)
def seeded_database():
    db = TestingSessionLocal()
    try:
        seeder.seed_rbac(db)
        seeder.ensure_user(
            db, email=ADMIN[0], password=ADMIN[1], full_name="SFD Admin", role_names=["admin"]
        )
        seeder.ensure_user(
            db, email=INSTRUCTOR[0], password=INSTRUCTOR[1], full_name="SFD Instructor",
            role_names=["instructor"],
        )
        seeder.ensure_user(
            db, email=LEARNER[0], password=LEARNER[1], full_name="SFD Learner",
            role_names=["learner"],
        )
        seeder.seed_curriculum(db)
        seeder.seed_datasets(db)
        db.commit()
    finally:
        db.close()
    yield


@pytest.fixture()
def db_session():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _override_db(db_session):
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    yield
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def client(seeded_database):
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def admin_headers(client) -> dict[str, str]:
    return login(client, *ADMIN)


@pytest.fixture()
def instructor_headers(client) -> dict[str, str]:
    return login(client, *INSTRUCTOR)


@pytest.fixture()
def learner_headers(client) -> dict[str, str]:
    return login(client, *LEARNER)


@pytest.fixture()
def fresh_learner(client):
    """Factory that registers a brand-new learner and returns (headers, user)."""
    created: list[str] = []

    def _factory() -> tuple[dict[str, str], dict]:
        email = f"student-{uuid.uuid4().hex[:10]}@students.sfd.academy"
        response = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "FootballData!2026", "full_name": "Test Learner"},
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        created.append(email)
        return {"Authorization": f"Bearer {payload['access_token']}"}, payload["user"]

    return _factory
