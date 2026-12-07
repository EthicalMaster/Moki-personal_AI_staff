"""Tests for adaptive onboarding branching, profile persistence, ownership isolation, and specialist personalisation."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.agents.echo import EchoAgent
from app.agents.scout import ScoutAgent
from app.config import Settings
from app.main import _build_profile_store, create_app
from app.services.ai_provider import AIProviderService
from app.storage.profiles import SupabaseProfileStore
from tests.conftest import auth_headers


class FakeSupabaseProfilesBackend:
    """In-memory PostgREST simulator for public.user_profiles."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != "/rest/v1/user_profiles":
            return httpx.Response(404)

        if request.method == "GET":
            user_id = request.url.params["user_id"].removeprefix("eq.")
            row = self.rows.get(user_id)
            return httpx.Response(200, json=[row] if row else [])

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            uid = body["user_id"]
            self.rows[uid] = dict(body)
            return httpx.Response(201, json=[self.rows[uid]])

        return httpx.Response(405)


def test_onboarding_branches_differently_for_studies_vs_professional(
    client: TestClient,
) -> None:
    # User A: Studies branch
    s0 = client.get("/onboarding/state", headers=auth_headers("student-a"))
    assert s0.status_code == 200
    assert s0.json()["current_question"]["question_id"] == "focus"

    s1 = client.post(
        "/onboarding/answer",
        json={"question_id": "focus", "answer": "studies"},
        headers=auth_headers("student-a"),
    )
    assert s1.status_code == 200
    assert s1.json()["current_question"]["question_id"] == "study_context"
    assert s1.json()["profile"]["primary_focus"] == "studies"
    assert "Assignments" in s1.json()["profile"]["agent_preferences"]["pip"]["task_categories"]

    s2 = client.post(
        "/onboarding/answer",
        json={"question_id": "study_context", "answer": "Computer Science & AI"},
        headers=auth_headers("student-a"),
    )
    assert s2.status_code == 200
    assert s2.json()["current_question"]["question_id"] == "study_planning"

    s3 = client.post(
        "/onboarding/answer",
        json={"question_id": "study_planning", "answer": "deep_work_blocks"},
        headers=auth_headers("student-a"),
    )
    assert s3.status_code == 200
    assert s3.json()["current_question"]["question_id"] == "communication_style"
    assert s3.json()["profile"]["agent_preferences"]["sunny"]["schedule_style"] == "deep_work_blocks"

    # User B: Professional branch skips study_context & study_planning completely
    p1 = client.post(
        "/onboarding/answer",
        json={"question_id": "focus", "answer": "professional"},
        headers=auth_headers("pro-b"),
    )
    assert p1.status_code == 200
    assert p1.json()["current_question"]["question_id"] == "work_role"

    p2 = client.post(
        "/onboarding/answer",
        json={"question_id": "work_role", "answer": "Engineering Lead"},
        headers=auth_headers("pro-b"),
    )
    assert p2.status_code == 200
    assert p2.json()["current_question"]["question_id"] == "communication_style"


def test_onboarding_multiple_areas_back_edit_skip_and_resume(
    client: TestClient,
) -> None:
    # Free-text interpretation on Q1 -> studies, then go back and change to multiple
    r1 = client.post(
        "/onboarding/answer",
        json={"answer": "I am a university student preparing for exams"},
        headers=auth_headers("user-c"),
    )
    assert r1.status_code == 200
    assert r1.json()["profile"]["primary_focus"] == "studies"
    assert r1.json()["current_question"]["question_id"] == "study_context"

    back = client.post("/onboarding/back", headers=auth_headers("user-c"))
    assert back.status_code == 200
    assert back.json()["current_question"]["question_id"] == "focus"

    # Switch to multiple -> routes to multi_areas
    r1b = client.post(
        "/onboarding/answer",
        json={"question_id": "focus", "answer": "multiple"},
        headers=auth_headers("user-c"),
    )
    assert r1b.json()["current_question"]["question_id"] == "multi_areas"

    # Pick only professional + personal -> skips studies!
    r2 = client.post(
        "/onboarding/answer",
        json={"question_id": "multi_areas", "answer": ["professional", "personal"]},
        headers=auth_headers("user-c"),
    )
    assert r2.json()["current_question"]["question_id"] == "work_role"

    # Skip optional work_role
    skip_q = client.post(
        "/onboarding/skip",
        json={"skip_all": False},
        headers=auth_headers("user-c"),
    )
    assert skip_q.status_code == 200
    assert skip_q.json()["current_question"]["question_id"] == "personal_goals"

    # Skip remaining setup -> enters workspace cleanly, then resume picks up at personal_goals
    skip_all = client.post(
        "/onboarding/skip",
        json={"skip_all": True},
        headers=auth_headers("user-c"),
    )
    assert skip_all.status_code == 200
    assert skip_all.json()["profile"]["onboarding_status"] == "skipped"
    assert skip_all.json()["current_question"] is None

    resumed = client.post("/onboarding/resume", headers=auth_headers("user-c"))
    assert resumed.status_code == 200
    assert resumed.json()["profile"]["onboarding_status"] == "in_progress"
    assert resumed.json()["current_question"]["question_id"] == "personal_goals"


def test_onboarding_completion_configures_agents_without_activating_oauth(
    client: TestClient,
) -> None:
    uid = "complete-user"
    client.post("/onboarding/answer", json={"answer": "professional"}, headers=auth_headers(uid))
    client.post("/onboarding/answer", json={"answer": "Product Manager"}, headers=auth_headers(uid))
    client.post("/onboarding/answer", json={"answer": "concise_professional"}, headers=auth_headers(uid))
    client.post("/onboarding/answer", json={"answer": "08:30-17:30"}, headers=auth_headers(uid))
    final = client.post(
        "/onboarding/answer",
        json={"answer": ["proactive_suggestions", "gmail_interest", "calendar_interest"]},
        headers=auth_headers(uid),
    )
    assert final.status_code == 200
    body = final.json()
    assert body["current_question"] is None
    profile = body["profile"]
    assert profile["onboarding_status"] == "completed"
    assert profile["agent_preferences"]["echo"]["tone"] == "professional"
    assert profile["agent_preferences"]["echo"]["response_length"] == "concise"
    assert profile["agent_preferences"]["sunny"]["work_start"] == "08:30"
    assert profile["agent_preferences"]["sunny"]["work_end"] == "17:30"
    assert profile["agent_preferences"]["moki"]["proactive_suggestions"] is True
    assert profile["integration_permissions"]["gmail_notifications_interest"] is True
    assert profile["integration_permissions"]["google_calendar_interest"] is True
    # Must never silently activate external OAuth data access!
    assert profile["integration_permissions"]["external_data_access_active"] is False


def test_profile_ownership_isolation_and_supabase_persistence() -> None:
    async def _run() -> None:
        db = FakeSupabaseProfilesBackend()
        store1 = SupabaseProfileStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb-secret",
            client=httpx.AsyncClient(transport=httpx.MockTransport(db.handler)),
        )
        p_a = await store1.get_or_create_profile("user-a")
        p_a.display_name = "Alice"
        p_a.agent_preferences.echo.tone = "executive"
        await store1.save_profile(p_a)

        # Simulate server restart with new store instance
        store2 = SupabaseProfileStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb-secret",
            client=httpx.AsyncClient(transport=httpx.MockTransport(db.handler)),
        )
        loaded_a = await store2.get_profile("user-a")
        loaded_b = await store2.get_profile("user-b")
        assert loaded_a is not None
        assert loaded_a.display_name == "Alice"
        assert loaded_a.agent_preferences.echo.tone == "executive"
        assert loaded_b is None

    asyncio.run(_run())

    configured = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="secret-key",
    )
    assert isinstance(_build_profile_store(configured), SupabaseProfileStore)


def test_profile_preferences_reach_echo_scout_and_sunny_and_task_completed_at(
    test_settings: Settings,
) -> None:
    captured_echo_system_prompts: list[str] = []

    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        captured_echo_system_prompts.append(body["messages"][0]["content"])
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Concise executive update ready."}}]},
        )

    settings = test_settings.model_copy(
        update={"groq_api_key": SecretStr("groq-test-key")}
    )
    app = create_app(settings=settings)
    ai_provider = AIProviderService(
        groq_api_key="groq-test-key",
        transport=httpx.MockTransport(ai_handler),
    )
    app.state.ai_provider = ai_provider
    app.state.echo_agent = EchoAgent(ai_provider=ai_provider)
    app.state.scout_agent = ScoutAgent(ai_provider=ai_provider, tavily_api_key=None)

    with TestClient(app) as client:
        # User A updates Echo & Sunny preferences
        patch_resp = client.patch(
            "/profile",
            json={
                "display_name": "Saif",
                "agent_preferences": {
                    "echo": {"tone": "executive", "response_length": "concise", "formality": "formal"},
                    "sunny": {"work_start": "08:00", "work_end": "16:00", "schedule_style": "deep_work_blocks"},
                },
            },
            headers=auth_headers("user-a"),
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["profile"]["display_name"] == "Saif"

        # User B still sees their own clean default profile
        b_profile = client.get("/profile", headers=auth_headers("user-b")).json()["profile"]
        assert b_profile["display_name"] is None
        assert b_profile["agent_preferences"]["echo"]["tone"] == "warm"

        # Echo receives User A's executive/concise preference
        echo_resp = client.post(
            "/agents/execute",
            json={"agent": "echo", "message": "Draft a project update"},
            headers=auth_headers("user-a"),
        )
        assert echo_resp.status_code == 200
        assert "Preferred tone: executive" in captured_echo_system_prompts[-1]
        assert "Preferred length: concise" in captured_echo_system_prompts[-1]

        # Sunny uses User A's 08:00-16:00 planning window & deep_work_blocks style
        client.post(
            "/tasks",
            json={"title": "Deep design work", "duration_minutes": 60, "priority": "high"},
            headers=auth_headers("user-a"),
        )
        sunny_resp = client.post(
            "/sunny/weekly-plan",
            json={"start_date": "2026-12-07"},
            headers=auth_headers("user-a"),
        )
        assert sunny_resp.status_code == 201
        plan = sunny_resp.json()["plan"]
        assert plan["schedule_style"] == "deep_work_blocks"
        assert "T08:00:00" in plan["scheduled_tasks"][0]["start"]

        # Completing a task records completed_at for Activity analytics
        task_id = client.get("/workspace/state", headers=auth_headers("user-a")).json()["tasks"][0]["id"]
        done_resp = client.patch(
            f"/tasks/{task_id}",
            json={"status": "completed"},
            headers=auth_headers("user-a"),
        )
        assert done_resp.status_code == 200
        assert done_resp.json()["task"]["completed_at"] is not None


def test_supabase_token_verifier_seeds_google_profile_and_auth_me() -> None:
    from app.security import SupabaseTokenVerifier
    from app.storage.memory import InMemoryRunStore

    def auth_transport(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/user"
        return httpx.Response(
            200,
            json={
                "id": "google-user-uuid-123",
                "email": "alex@gmail.com",
                "user_metadata": {"full_name": "Alex Rivera"},
                "app_metadata": {"provider": "google"},
            },
        )

    verifier = SupabaseTokenVerifier(
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb_secret_test",
        transport=httpx.MockTransport(auth_transport),
    )

    app = create_app(
        settings=Settings(_env_file=None, app_env="test", storage_backend="memory", allow_local_dev_auth=False),
        store=InMemoryRunStore(),
        verifier=verifier,
    )

    with TestClient(app) as client:
        headers = {"Authorization": "Bearer real-supabase-google-jwt"}
        me = client.get("/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["user_id"] == "google-user-uuid-123"
        assert me.json()["email"] == "alex@gmail.com"
        assert me.json()["display_name"] == "Alex Rivera"
        assert me.json()["provider"] == "google"

        step = client.get("/onboarding/state", headers=headers)
        assert step.status_code == 200
        assert step.json()["profile"]["display_name"] == "Alex Rivera"

        # Custom edited display_name must not be overwritten later
        patched = client.patch("/profile", json={"display_name": "Alex R."}, headers=headers)
        assert patched.status_code == 200
        assert client.get("/profile", headers=headers).json()["profile"]["display_name"] == "Alex R."


def test_patch_profile_preserves_connected_work_email_and_keeps_oauth_inactive(
    test_settings: Settings,
) -> None:
    app = create_app(settings=test_settings)
    uid = "work-email-preserve-user"
    with TestClient(app) as client:
        connected = client.post(
            "/sunny/org-email/connect",
            json={"email": "26f2001933@ds.study.iitm.ac.in"},
            headers=auth_headers(uid),
        )
        assert connected.status_code == 200
        assert connected.json()["work_email"] == "26f2001933@ds.study.iitm.ac.in"

        patched = client.patch(
            "/profile",
            json={
                "integration_permissions": {
                    "proactive_suggestions_approved": True,
                    "academic_calendar_interest": True,
                    "gmail_notifications_interest": True,
                    "google_calendar_interest": True,
                    "external_data_access_active": True,
                }
            },
            headers=auth_headers(uid),
        )
        assert patched.status_code == 200
        perms = patched.json()["profile"]["integration_permissions"]
        assert perms["work_email"] == "26f2001933@ds.study.iitm.ac.in"
        assert perms["work_email_kind"] == "student"
        assert perms["work_email_verified_at"] is not None
        assert perms["external_data_access_active"] is False
