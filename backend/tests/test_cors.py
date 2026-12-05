"""Tests for CORS preflight handling on /runs and /runs/{run_id}/events."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_cors_preflight_allows_local_frontend_for_create_run(client: TestClient) -> None:
    response = client.options(
        "/runs",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "POST" in response.headers["access-control-allow-methods"]
    allow_headers = response.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "content-type", "last-event-id", "x-moki-dev-user", "cache-control"):
        assert header in allow_headers


def test_cors_preflight_allows_local_frontend_for_stream_events(client: TestClient) -> None:
    response = client.options(
        "/runs/run-123/events",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization, cache-control, last-event-id, x-moki-dev-user",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers.get("access-control-allow-private-network") == "true"
    assert "GET" in response.headers["access-control-allow-methods"]
    allow_headers = response.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "cache-control", "content-type", "last-event-id", "x-moki-dev-user"):
        assert header in allow_headers


def test_cors_preflight_rejects_disallowed_origin(client: TestClient) -> None:
    response = client.options(
        "/runs",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_create_app_includes_cors_preflight_for_local_origin(
    test_settings: Settings,
) -> None:
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        create_preflight = test_client.options(
            "/runs",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization, content-type",
            },
        )
        assert create_preflight.status_code == 200
        assert create_preflight.headers["access-control-allow-origin"] == "http://localhost:3000"

        events_preflight = test_client.options(
            "/runs/run-123/events",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization, cache-control, last-event-id",
            },
        )
        assert events_preflight.status_code == 200
        assert events_preflight.headers["access-control-allow-origin"] == "http://localhost:3000"
