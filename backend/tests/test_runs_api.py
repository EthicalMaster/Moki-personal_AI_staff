"""Focused tests for POST /runs creation, input validation, and error envelopes."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import auth_headers


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "env": "test", "storage": "memory"}
    assert response.headers["x-content-type-options"] == "nosniff"


def test_create_run_success(client: TestClient) -> None:
    response = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["run_id"].startswith("run-")
    assert payload["status"] in ("queued", "running", "awaiting_approval")
    assert "created_at" in payload


def test_create_run_rejects_blank_and_extra_fields(client: TestClient) -> None:
    blank = client.post(
        "/runs",
        json={"message": "   "},
        headers=auth_headers("user-a"),
    )
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "validation_error"

    extra = client.post(
        "/runs",
        json={"message": "Move review", "unexpected": True},
        headers=auth_headers("user-a"),
    )
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "validation_error"


def test_create_run_enforces_configured_max_message_length(
    test_settings: Settings,
) -> None:
    app = create_app(settings=test_settings)
    with TestClient(app) as client:
        too_long = client.post(
            "/runs",
            json={"message": "x" * (test_settings.max_message_length + 1)},
            headers=auth_headers("user-a"),
        )
        assert too_long.status_code == 422
        body = too_long.json()
        assert body["error"]["code"] == "validation_error"
