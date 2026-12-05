"""Tests for workspace APIs and Pip AIProviderService task extraction."""

import json

from fastapi.testclient import TestClient
import httpx

from app.orchestration.moki_runner import GeminiTaskRequestExtractor
from app.services.ai_provider import AIProviderService
from tests.conftest import auth_headers


def test_workspace_state_starts_empty_and_persists_crud(client: TestClient) -> None:
    initial = client.get("/workspace/state", headers=auth_headers("user-a"))
    assert initial.status_code == 200
    assert initial.json() == {
        "user_id": "user-a",
        "tasks": [],
        "routines": [],
        "memories": [],
        "activities": [],
    }

    # Create task -> toggle -> delete
    created_task = client.post(
        "/tasks",
        json={"title": "Prepare sprint demo", "priority": "high", "duration_minutes": 45},
        headers=auth_headers("user-a"),
    )
    assert created_task.status_code == 201
    task_id = created_task.json()["task"]["id"]

    toggled = client.patch(
        f"/tasks/{task_id}",
        json={"status": "completed"},
        headers=auth_headers("user-a"),
    )
    assert toggled.status_code == 200
    assert toggled.json()["task"]["status"] == "completed"

    # Create routine and memory
    routine = client.post(
        "/routines",
        json={
            "title": "Deep Work",
            "days": ["Monday", "Wednesday"],
            "start_time": "09:00",
            "end_time": "11:00",
        },
        headers=auth_headers("user-a"),
    )
    assert routine.status_code == 201
    routine_id = routine.json()["routine"]["id"]

    memory = client.post(
        "/memories",
        json={"category": "Preferences", "text": "Keep status emails concise."},
        headers=auth_headers("user-a"),
    )
    assert memory.status_code == 201
    memory_id = memory.json()["memory"]["id"]

    state = client.get("/workspace/state", headers=auth_headers("user-a")).json()
    assert len(state["tasks"]) == 1
    assert len(state["routines"]) == 1
    assert len(state["memories"]) == 1
    assert len(state["activities"]) >= 3

    # Owner isolation: user-b sees empty workspace
    other_state = client.get("/workspace/state", headers=auth_headers("user-b")).json()
    assert other_state["tasks"] == []

    # Delete operations
    assert client.delete(f"/tasks/{task_id}", headers=auth_headers("user-a")).status_code == 200
    assert client.delete(f"/routines/{routine_id}", headers=auth_headers("user-a")).status_code == 200
    assert client.delete(f"/memories/{memory_id}", headers=auth_headers("user-a")).status_code == 200


def test_workspace_requires_auth(client: TestClient) -> None:
    assert client.get("/workspace/state").status_code == 401
    assert client.post("/tasks", json={"title": "Test"}).status_code == 401
    assert client.post("/memories", json={"category": "Goals", "text": "Test"}).status_code == 401


def test_pip_extractor_uses_shared_ai_provider_with_groq_and_gemini_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "api.groq.com" in str(request.url):
            return httpx.Response(503, json={"error": "Groq down"})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "title": "Project review",
                                            "start": "2030-01-03T10:00:00+05:30",
                                            "end": "2030-01-03T11:00:00+05:30",
                                            "duration_minutes": 60,
                                            "deadline": None,
                                            "task_type": "fixed",
                                            "missing_fields": [],
                                            "question": None,
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    provider = AIProviderService(
        groq_api_key="groq-test",
        google_api_key="google-test",
        sync_transport=httpx.MockTransport(handler),
    )
    extractor = GeminiTaskRequestExtractor(ai_provider=provider)
    extracted = extractor.extract("Schedule project review tomorrow at 10 AM for 1 hour")
    assert extracted["title"] == "Project review"
    assert extracted["task_type"] == "fixed"
    assert extracted["missing_fields"] == []
