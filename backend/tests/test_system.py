"""System endpoints: liveness, readiness, meta and the error envelope."""
from __future__ import annotations


def test_liveness(client):
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"]


def test_readiness_reports_database_and_ai_provider(client):
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["database"] == "ok"
    assert body["ai_provider"] == "offline"
    assert body["status"] == "ok"


def test_meta(client):
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    assert response.json()["environment"] == "test"


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"]


def test_validation_error_envelope(client):
    response = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": ""})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert isinstance(error["details"], list)


def test_openapi_contract_is_served(client):
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"].startswith("SFD Football Data Academy")
    assert "/api/v1/auth/login" in schema["paths"]
    assert "/api/v1/tutor/conversations" in schema["paths"]


def test_legacy_dashboard_is_still_served(client):
    response = client.get("/legacy")
    assert response.status_code == 200
    assert "FOOTBALL DATA ACADEMY" in response.text
