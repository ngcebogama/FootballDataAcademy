"""Dataset registry: catalogue, previews, profiling, uploads and access control."""
from __future__ import annotations

SAMPLE_CSV = b"player_id,minutes,goals\nSFD-001,90,2\nSFD-002,45,0\nSFD-003,90,1\n"


def _datasets(client, headers) -> list[dict]:
    response = client.get("/api/v1/datasets", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_seeded_datasets_are_listed(client, learner_headers):
    slugs = {dataset["slug"] for dataset in _datasets(client, learner_headers)}
    assert {"sfd-player-registry", "sfd-player-match-stats", "sfd-match-events"} <= slugs


def test_preview_and_profile(client, learner_headers):
    datasets = _datasets(client, learner_headers)
    stats = next(d for d in datasets if d["slug"] == "sfd-player-match-stats")

    preview = client.get(
        f"/api/v1/datasets/{stats['id']}/preview", headers=learner_headers, params={"limit": 5}
    )
    assert preview.status_code == 200
    body = preview.json()
    assert "player_id" in body["columns"]
    assert len(body["rows"]) == 5
    assert body["total_rows"] == stats["row_count"]

    profile = client.get(f"/api/v1/datasets/{stats['id']}/profile", headers=learner_headers)
    assert profile.status_code == 200
    profile_body = profile.json()
    assert "minutes" in profile_body["numeric_summary"]
    assert profile_body["duplicate_rows"] == 0

    download = client.get(f"/api/v1/datasets/{stats['id']}/download", headers=learner_headers)
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")


def test_learner_cannot_upload_datasets(client, learner_headers):
    response = client.post(
        "/api/v1/datasets",
        headers=learner_headers,
        files={"file": ("squad.csv", SAMPLE_CSV, "text/csv")},
        data={"name": "Learner upload"},
    )
    assert response.status_code == 403


def test_instructor_upload_preview_delete(client, instructor_headers):
    created = client.post(
        "/api/v1/datasets",
        headers=instructor_headers,
        files={"file": ("squad_stats.csv", SAMPLE_CSV, "text/csv")},
        data={"name": "Squad stats upload", "description": "Upload test", "tags": "squad,test"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    dataset_id = body["id"]
    assert body["format"] == "csv"
    assert body["row_count"] == 3
    assert body["column_count"] == 3
    assert body["columns"][1]["name"] == "minutes"
    assert body["size_bytes"] == len(SAMPLE_CSV)

    preview = client.get(
        f"/api/v1/datasets/{dataset_id}/preview", headers=instructor_headers
    ).json()
    assert preview["rows"][0]["player_id"] == "SFD-001"

    deleted = client.delete(f"/api/v1/datasets/{dataset_id}", headers=instructor_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/datasets/{dataset_id}", headers=instructor_headers).status_code == 404


def test_unsupported_file_type_is_rejected(client, instructor_headers):
    response = client.post(
        "/api/v1/datasets",
        headers=instructor_headers,
        files={"file": ("stats.xlsx", b"binary", "application/octet-stream")},
        data={"name": "Excel upload"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


def test_json_dataset_is_supported(client, instructor_headers):
    payload = b'[{"player_id": "SFD-001", "minutes": 90}, {"player_id": "SFD-002", "minutes": 60}]'
    created = client.post(
        "/api/v1/datasets",
        headers=instructor_headers,
        files={"file": ("players.json", payload, "application/json")},
        data={"name": "JSON players upload"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["format"] == "json"
    assert body["row_count"] == 2
    client.delete(f"/api/v1/datasets/{body['id']}", headers=instructor_headers)
