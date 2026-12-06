"""Tests for owner isolation, fail-closed auth, and production safety guards."""

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.config import Settings
from app.main import create_app
from app.storage.memory import InMemoryRunStore
from tests.conftest import auth_headers


def test_unauthenticated_requests_are_rejected(client: TestClient) -> None:
    create_resp = client.post("/runs", json={"message": "Move review"})
    assert create_resp.status_code == 401
    assert create_resp.json()["error"]["code"] == "unauthorized"

    events_resp = client.get("/runs/run-123/events")
    assert events_resp.status_code == 401
    assert events_resp.json()["error"]["code"] == "unauthorized"


def test_credentials_in_url_query_params_are_not_accepted(client: TestClient) -> None:
    resp = client.post(
        "/runs?token=dev:user-a&user=user-a",
        json={"message": "Move review"},
    )
    assert resp.status_code == 401


def test_local_dev_header_and_invalid_bearer_handling(client: TestClient) -> None:
    bad_bearer = client.post(
        "/runs",
        json={"message": "Move review"},
        headers={"Authorization": "Bearer not-a-dev-token"},
    )
    assert bad_bearer.status_code == 401

    dev_header = client.post(
        "/runs",
        json={"message": "Move review"},
        headers={"X-Moki-Dev-User": "alice-local"},
    )
    assert dev_header.status_code == 201


def test_other_owner_cannot_stream_run_events(client: TestClient) -> None:
    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("owner-alice"),
    )
    run_id = create_resp.json()["run_id"]

    forbidden = client.get(
        f"/runs/{run_id}/events",
        headers=auth_headers("intruder-bob"),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"


def test_production_rejects_local_dev_auth_and_memory_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in ("APP_ENV", "STORAGE_BACKEND", "ALLOW_LOCAL_DEV_AUTH", "CORS_ORIGINS"):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            storage_backend="supabase",
            allow_local_dev_auth=True,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            storage_backend="memory",
            allow_local_dev_auth=False,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="local",
            storage_backend="memory",
            cors_origins=["*"],
        )


def test_production_fails_closed_when_auth_provider_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in ("APP_ENV", "STORAGE_BACKEND", "ALLOW_LOCAL_DEV_AUTH", "CORS_ORIGINS"):
        monkeypatch.delenv(var, raising=False)

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
    )
    app = create_app(settings=prod_settings, store=InMemoryRunStore())
    with TestClient(app) as prod_client:
        no_auth = prod_client.post("/runs", json={"message": "Move review"})
        assert no_auth.status_code == 401

        dev_token = prod_client.post(
            "/runs",
            json={"message": "Move review"},
            headers=auth_headers("user-a"),
        )
        assert dev_token.status_code == 503
        assert dev_token.json()["error"]["code"] == "service_unavailable"


def test_security_headers_and_production_docs_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in ("APP_ENV", "STORAGE_BACKEND", "ALLOW_LOCAL_DEV_AUTH", "CORS_ORIGINS"):
        monkeypatch.delenv(var, raising=False)

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
    )
    app = create_app(settings=prod_settings, store=InMemoryRunStore())
    with TestClient(app) as prod_client:
        health = prod_client.get("/health")
        assert health.status_code == 200
        assert health.headers["x-content-type-options"] == "nosniff"
        assert health.headers["x-frame-options"] == "DENY"
        assert health.headers["referrer-policy"] == "no-referrer"
        assert "camera=()" in health.headers["permissions-policy"]
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404


def test_rate_limiting_and_payload_size_cap() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        storage_backend="memory",
        allow_local_dev_auth=True,
        rate_limit_enabled=True,
        rate_limit_requests_per_minute=5,
        rate_limit_ai_requests_per_minute=2,
        max_request_body_bytes=1024,
    )
    app = create_app(settings=settings)
    with TestClient(app) as limited_client:
        headers = auth_headers("rate-user")

        # AI route enforces tighter limit (2/min)
        assert limited_client.post("/runs", json={"message": "One"}, headers=headers).status_code == 201
        assert limited_client.post("/runs", json={"message": "Two"}, headers=headers).status_code == 201
        third_ai = limited_client.post("/runs", json={"message": "Three"}, headers=headers)
        assert third_ai.status_code == 429
        assert third_ai.json()["error"]["code"] == "rate_limited"
        assert int(third_ai.headers["retry-after"]) >= 1

        # /health stays exempt from rate limiting
        for _ in range(8):
            assert limited_client.get("/health").status_code == 200

        # Oversized body (> 1024 bytes) returns HTTP 413
        huge = limited_client.post(
            "/tasks",
            json={"title": "x" * 1500, "priority": "low"},
            headers=headers,
        )
        assert huge.status_code == 413
        assert huge.json()["error"]["code"] == "payload_too_large"
