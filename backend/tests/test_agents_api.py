"""Tests for Scout, Echo, /agents/execute, slash compatibility, and approval route uniqueness."""

import json

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.agents.echo import EchoAgent
from app.agents.scout import ScoutAgent
from app.api.runs import router as runs_router
from app.config import Settings
from app.main import create_app
from app.services.ai_provider import AIProviderService
from tests.conftest import auth_headers


def _make_app_with_transports(
    base_settings: Settings,
    *,
    tavily_api_key: str | None = "tvly-test-key",
    groq_api_key: str | None = "groq-test-key",
    google_api_key: str | None = None,
    tavily_transport: httpx.AsyncBaseTransport | None = None,
    ai_transport: httpx.AsyncBaseTransport | None = None,
):
    settings = base_settings.model_copy(
        update={
            "tavily_api_key": SecretStr(tavily_api_key) if tavily_api_key else None,
            "groq_api_key": SecretStr(groq_api_key) if groq_api_key else None,
            "google_api_key": SecretStr(google_api_key) if google_api_key else None,
        }
    )
    app = create_app(settings=settings)
    ai_provider = AIProviderService(
        groq_api_key=groq_api_key,
        google_api_key=google_api_key,
        groq_model=settings.groq_model,
        gemini_model=settings.gemini_model,
        timeout_seconds=settings.ai_timeout_seconds,
        transport=ai_transport,
    )
    app.state.ai_provider = ai_provider
    app.state.scout_agent = ScoutAgent(
        tavily_api_key=tavily_api_key,
        ai_provider=ai_provider,
        max_results=settings.tavily_max_results,
        timeout_seconds=settings.tavily_timeout_seconds,
        transport=tavily_transport,
    )
    app.state.echo_agent = EchoAgent(ai_provider=ai_provider)
    return app


def test_scout_search_result_handling(test_settings: Settings) -> None:
    captured_payloads: list[dict] = []

    def tavily_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["authorization"] == "Bearer tvly-test-key"
        payload = json.loads(request.content.decode())
        captured_payloads.append(payload)
        return httpx.Response(
            200,
            json={
                "query": payload["query"],
                "answer": "Python 3.13 introduces an experimental free-threaded mode and JIT.",
                "results": [
                    {
                        "title": "What's New In Python 3.13",
                        "url": "https://docs.python.org/3.13/whatsnew/3.13.html",
                        "content": "Python 3.13 adds experimental free-threaded CPython and a basic JIT compiler.",
                    },
                    {
                        "title": "Python 3.13 Release Notes",
                        "url": "https://www.python.org/downloads/release/python-3130/",
                        "content": "Official release highlights for Python 3.13.",
                    },
                ],
            },
        )

    def ai_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "Summary\n"
                                "Python 3.13 adds experimental free-threaded support and a JIT compiler.\n\n"
                                "Key findings\n"
                                "- What's New In Python 3.13 documents free-threaded CPython and a basic JIT.\n"
                                "- Python 3.13 Release Notes confirm the official 3.13 release highlights.\n\n"
                                "Sources\n"
                                "- What's New In Python 3.13 (https://docs.python.org/3.13/whatsnew/3.13.html): "
                                "Experimental free-threaded CPython and basic JIT compiler."
                            )
                        }
                    }
                ]
            },
        )

    app = _make_app_with_transports(
        test_settings,
        tavily_transport=httpx.MockTransport(tavily_handler),
        ai_transport=httpx.MockTransport(ai_handler),
    )

    with TestClient(app) as client:
        resp = client.post(
            "/agents/execute",
            json={"agent": "scout", "message": "What is new in Python 3.13?"},
            headers=auth_headers("user-a"),
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["agent"] == "scout"
    assert "Summary" in body["answer"]
    assert "Key findings" in body["answer"]
    assert len(body["sources"]) == 2
    assert body["sources"][0] == {
        "title": "What's New In Python 3.13",
        "url": "https://docs.python.org/3.13/whatsnew/3.13.html",
        "content": "Python 3.13 adds experimental free-threaded CPython and a basic JIT compiler.",
    }
    assert captured_payloads[0]["query"] == "What is new in Python 3.13?"
    assert captured_payloads[0]["max_results"] == test_settings.tavily_max_results


def test_scout_missing_api_key_returns_clear_error(test_settings: Settings) -> None:
    app = _make_app_with_transports(
        test_settings,
        tavily_api_key=None,
        groq_api_key=None,
        google_api_key=None,
    )

    with TestClient(app) as client:
        resp = client.post(
            "/agents/execute",
            json={"agent": "scout", "message": "Compare project management tools"},
            headers=auth_headers("user-a"),
        )

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "service_unavailable"
    assert "TAVILY_API_KEY" in body["error"]["message"]


def test_echo_execution_returns_generated_text(test_settings: Settings) -> None:
    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert any("Write a concise email to Priya" in m["content"] for m in body["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "Hi Priya,\n\nThanks for reviewing the proposal. Could we sync tomorrow at 3 PM?\n\nBest,\nAanya"
                        }
                    }
                ]
            },
        )

    app = _make_app_with_transports(
        test_settings,
        ai_transport=httpx.MockTransport(ai_handler),
    )

    with TestClient(app) as client:
        resp = client.post(
            "/agents/execute",
            json={"agent": "echo", "message": "Write a concise email to Priya about tomorrow's sync"},
            headers=auth_headers("user-a"),
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["agent"] == "echo"
    assert "Hi Priya" in body["answer"]
    assert body["sources"] == []


def test_agent_execute_requires_auth(client: TestClient) -> None:
    resp = client.post(
        "/agents/execute",
        json={"agent": "echo", "message": "Draft a short thank-you note"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"

    bad_bearer = client.post(
        "/agents/execute",
        json={"agent": "echo", "message": "Draft a short thank-you note"},
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert bad_bearer.status_code == 401


def test_agent_execute_rejects_invalid_agent_and_oversized_message(
    test_settings: Settings,
) -> None:
    app = _make_app_with_transports(test_settings)
    with TestClient(app) as client:
        invalid_agent = client.post(
            "/agents/execute",
            json={"agent": "pip", "message": "Schedule a call"},
            headers=auth_headers("user-a"),
        )
        assert invalid_agent.status_code == 422
        assert invalid_agent.json()["error"]["code"] == "validation_error"

        blank_msg = client.post(
            "/agents/execute",
            json={"agent": "echo", "message": "   "},
            headers=auth_headers("user-a"),
        )
        assert blank_msg.status_code == 422
        assert blank_msg.json()["error"]["code"] == "validation_error"

        oversized = client.post(
            "/agents/execute",
            json={"agent": "echo", "message": "x" * (test_settings.max_message_length + 1)},
            headers=auth_headers("user-a"),
        )
        assert oversized.status_code == 422
        assert oversized.json()["error"]["code"] == "validation_error"


def test_existing_pip_and_sunny_workflows_remain_compatible(client: TestClient) -> None:
    # Pip workflow (/runs)
    run_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    assert run_resp.status_code == 201
    assert run_resp.json()["run_id"].startswith("run-")

    # Sunny weekly-plan workflow (/sunny/weekly-plan + approval)
    sunny_resp = client.post(
        "/sunny/weekly-plan",
        json={"start_date": "2026-12-07"},
        headers=auth_headers("user-a"),
    )
    assert sunny_resp.status_code == 201
    sunny_body = sunny_resp.json()
    assert sunny_body["proposal_id"].startswith("sunny-")
    assert sunny_body["requires_approval"] is True
    assert sunny_body["applied"] is False

    approve_sunny = client.post(
        f"/sunny/weekly-plan/{sunny_body['proposal_id']}/approval",
        json={"decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert approve_sunny.status_code == 200
    assert approve_sunny.json()["status"] == "approved"


def test_approval_route_has_no_duplicate_definition_and_works(client: TestClient) -> None:
    approval_routes = [
        route
        for route in runs_router.routes
        if getattr(route, "path", None) == "/runs/{run_id}/approval"
        and "POST" in getattr(route, "methods", set())
    ]
    assert len(approval_routes) == 1

    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["run_id"]

    # Consume SSE until proposal_ready
    proposal_id = None
    with client.stream("GET", f"/runs/{run_id}/events", headers=auth_headers("user-a")) as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                evt = json.loads(line.removeprefix("data: "))
                if evt["type"] == "proposal_ready":
                    proposal_id = evt["data"]["proposal_id"]
                    break
    assert proposal_id == "prop-01"

    approve_resp = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json() == {
        "run_id": run_id,
        "proposal_id": proposal_id,
        "decision": "approve",
        "status": "completed",
        "idempotent_replay": False,
    }
