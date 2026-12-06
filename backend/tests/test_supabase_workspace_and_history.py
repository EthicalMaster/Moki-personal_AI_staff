"""Tests for Track A: SupabaseTaskRepository, Sunny proposal persistence across restarts, and /runs history endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr
import pytest

from app.config import Settings
from app.main import _build_task_repository
from app.orchestration.sunny_runner import SunnyRunner
from app.storage.supabase import SupabaseRunStore
from app.storage.workspace_supabase import SupabaseTaskRepository
from tests.conftest import auth_headers


class FakeSupabaseWorkspaceBackend:
    """In-memory PostgREST simulator for workspace_tasks, routines, memories, activities, and sunny_proposals."""

    def __init__(self) -> None:
        self.tables: dict[str, dict[str, dict[str, Any]]] = {
            "workspace_tasks": {},
            "workspace_routines": {},
            "workspace_memories": {},
            "workspace_activities": {},
            "sunny_proposals": {},
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        table = request.url.path.removeprefix("/rest/v1/")
        if table not in self.tables:
            return httpx.Response(404)

        pk_field = "proposal_id" if table == "sunny_proposals" else "id"
        store = self.tables[table]

        if request.method == "GET":
            rows = list(store.values())
            for param_key in ("user_id", "owner_id", "id", "proposal_id"):
                if param_key in request.url.params:
                    expected = request.url.params[param_key].removeprefix("eq.")
                    rows = [r for r in rows if r.get(param_key) == expected]
            return httpx.Response(200, json=rows)

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            pk = body[pk_field]
            store[pk] = dict(body)
            return httpx.Response(201, json=[store[pk]])

        if request.method == "PATCH":
            body = json.loads(request.content.decode("utf-8"))
            id_filter = (
                request.url.params.get("id")
                or request.url.params.get("proposal_id")
                or ""
            ).removeprefix("eq.")
            user_filter = request.url.params.get("user_id", "").removeprefix("eq.")
            updated: list[dict[str, Any]] = []
            for row in store.values():
                if id_filter and row.get(pk_field) != id_filter:
                    continue
                if user_filter and row.get("user_id") != user_filter:
                    continue
                row.update(body)
                updated.append(dict(row))
            return httpx.Response(200, json=updated)

        if request.method == "DELETE":
            id_filter = request.url.params.get("id", "").removeprefix("eq.")
            user_filter = request.url.params.get("user_id", "").removeprefix("eq.")
            deleted: list[dict[str, Any]] = []
            for pk, row in list(store.items()):
                if id_filter and row.get(pk_field) != id_filter:
                    continue
                if user_filter and row.get("user_id") != user_filter:
                    continue
                deleted.append(dict(row))
                del store[pk]
            return httpx.Response(200, json=deleted)

        return httpx.Response(405)


def test_build_task_repository_selects_supabase_when_configured() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
        allow_local_dev_auth=False,
        supabase_url="https://example.supabase.co",
        supabase_secret_key=SecretStr("sb_secret_test"),
    )
    repo = _build_task_repository(settings)
    assert isinstance(repo, SupabaseTaskRepository)
    asyncio.run(repo.aclose())


def test_supabase_task_repository_persists_entities_and_sunny_proposals_across_restart() -> None:
    backend = FakeSupabaseWorkspaceBackend()

    async def _run() -> None:
        client1 = httpx.AsyncClient(
            transport=httpx.MockTransport(backend.handler),
            headers={"apikey": "sb_secret", "Content-Type": "application/json"},
        )
        repo1 = SupabaseTaskRepository(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret",
            client=client1,
        )

        # User A adds task, routine, memory, activity
        await repo1.add_for_user(
            "user-a",
            {
                "id": "t-1",
                "title": "Finish quarterly report",
                "priority": "P0",
                "duration_minutes": 60,
                "task_type": "flexible",
                "status": "pending",
            },
        )
        await repo1.add_routine_for_user(
            "user-a",
            {
                "id": "r-1",
                "title": "Morning Gym",
                "days": ["Monday"],
                "start_time": "07:00",
                "end_time": "08:00",
            },
        )
        await repo1.add_memory_for_user(
            "user-a",
            {"category": "Goals", "text": "Finish report before Friday"},
        )
        await repo1.add_activity_for_user("user-a", agent="task", text="Added quarterly report")

        # User B must stay strictly isolated
        await repo1.add_for_user(
            "user-b",
            {
                "id": "t-b",
                "title": "Private B task",
                "priority": "P2",
                "task_type": "flexible",
                "status": "pending",
            },
        )

        # Sunny creates weekly plan via SunnyRunner #1
        runner1 = SunnyRunner(task_repository=repo1)
        proposal = await runner1.create_weekly_plan("user-a")
        proposal_id = proposal["proposal_id"]

        # Simulate complete backend restart with fresh repo + fresh SunnyRunner #2
        client2 = httpx.AsyncClient(
            transport=httpx.MockTransport(backend.handler),
            headers={"apikey": "sb_secret", "Content-Type": "application/json"},
        )
        repo2 = SupabaseTaskRepository(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret",
            client=client2,
        )
        runner2 = SunnyRunner(task_repository=repo2)

        # Cross-user approval fails
        with pytest.raises(PermissionError):
            await runner2.handle_approval("user-b", proposal_id, "approve")

        # Owner approves after restart and schedules task
        approval_res = await runner2.handle_approval("user-a", proposal_id, "approve")
        assert approval_res["applied"] is True
        assert approval_res["status"] == "approved"

        # Complete task and verify completed_at + user isolation after restart
        await repo2.update_tasks_for_user(
            "user-a",
            [{"id": "t-1", "status": "completed", "completed_at": "2026-12-06T12:00:00Z"}],
        )
        tasks_a = await repo2.list_for_user("user-a")
        tasks_b = await repo2.list_for_user("user-b")
        assert len(tasks_a) == 1
        assert tasks_a[0]["status"] == "completed"
        assert tasks_a[0]["completed_at"] == "2026-12-06T12:00:00Z"
        assert tasks_a[0]["start"] is not None
        assert len(tasks_b) == 1
        assert tasks_b[0]["id"] == "t-b"
        assert len(await repo2.list_routines_for_user("user-a")) == 1
        assert len(await repo2.list_memories_for_user("user-a")) == 1
        assert len(await repo2.list_activities_for_user("user-a")) >= 2

        await client1.aclose()
        await client2.aclose()

    asyncio.run(_run())


def test_runs_list_and_detail_endpoints_enforce_ownership(client: TestClient) -> None:
    create_a = client.post(
        "/runs",
        json={"message": "Plan my deep work for tomorrow"},
        headers=auth_headers("owner-a"),
    )
    assert create_a.status_code == 201
    run_id_a = create_a.json()["run_id"]

    create_b = client.post(
        "/runs",
        json={"message": "Research quantum encryption"},
        headers=auth_headers("owner-b"),
    )
    assert create_b.status_code == 201
    run_id_b = create_b.json()["run_id"]

    # Owner A sees only Owner A's run with events
    list_a = client.get(
        "/runs?include_events=true&limit=10",
        headers=auth_headers("owner-a"),
    )
    assert list_a.status_code == 200
    runs_a = list_a.json()["runs"]
    assert [r["run_id"] for r in runs_a] == [run_id_a]
    assert len(runs_a[0]["events"]) >= 1

    # Owner A cannot fetch Owner B's run detail
    forbidden = client.get(
        f"/runs/{run_id_b}",
        headers=auth_headers("owner-a"),
    )
    assert forbidden.status_code == 403

    # Owner B fetches their own detail
    detail_b = client.get(
        f"/runs/{run_id_b}",
        headers=auth_headers("owner-b"),
    )
    assert detail_b.status_code == 200
    assert detail_b.json()["run"]["run_id"] == run_id_b


def test_supabase_run_store_list_runs_queries_owner_scope() -> None:
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append(dict(request.url.params))
        return httpx.Response(
            200,
            json=[
                {
                    "run_id": "run-abc",
                    "owner_id": "owner-x",
                    "message": "Summarize notes",
                    "status": "completed",
                    "created_at": "2026-12-06T10:00:00Z",
                    "updated_at": "2026-12-06T10:01:00Z",
                    "last_seq": 3,
                }
            ],
        )

    async def _run() -> None:
        http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"apikey": "sb_secret"},
        )
        store = SupabaseRunStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret",
            client=http_client,
        )
        listed = await store.list_runs("owner-x", limit=10)
        assert len(listed) == 1
        assert listed[0].run_id == "run-abc"
        assert seen_params[0]["owner_id"] == "eq.owner-x"
        assert seen_params[0]["order"] == "created_at.desc"
        await http_client.aclose()

    asyncio.run(_run())


def test_settings_rejects_publishable_key_in_supabase_secret_key() -> None:
    with pytest.raises(ValueError, match="sb_publishable"):
        Settings(
            _env_file=None,
            app_env="local",
            storage_backend="supabase",
            supabase_url="https://example.supabase.co",
            supabase_secret_key=SecretStr("sb_publishable_wrong_key"),
        )


def test_unhandled_500_preserves_cors_allow_origin_for_allowed_origin() -> None:
    from app.main import create_app
    from app.security import Principal

    class BrokenVerifier:
        def verify_request(self, request: Any) -> Principal:
            return Principal(user_id="u-cors")

    def failing_pg(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "permission denied"})

    repo = SupabaseTaskRepository(
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb_secret_test",
        client=httpx.AsyncClient(transport=httpx.MockTransport(failing_pg)),
    )
    app = create_app(
        settings=Settings(
            _env_file=None,
            app_env="test",
            storage_backend="memory",
            allow_local_dev_auth=False,
            cors_origins=["http://localhost:3000"],
        ),
        verifier=BrokenVerifier(),
        task_repository=repo,
    )
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/workspace/state", headers={"Origin": "http://localhost:3000"})
    assert resp.status_code == 500
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
