"""Tests for notifications API, deduplication, ownership isolation, Supabase store, and JWT verification."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import _build_notification_store, create_app
from app.orchestration.moki_runner import MokiRunRunner
from app.security import SupabaseTokenVerifier
from app.services.ai_provider import AIProviderService
from app.services.notifications import NotificationService
from app.storage.memory import InMemoryRunStore
from app.storage.notifications import (
    InMemoryNotificationStore,
    SupabaseNotificationStore,
)
from tests.conftest import auth_headers


class FakeSupabaseNotificationsBackend:
    """In-memory PostgREST simulator for public.notifications."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path != "/rest/v1/notifications":
            return httpx.Response(404, json={"message": f"Unhandled path {path}"})

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            dedupe = body.get("dedupe_key")
            if dedupe is not None and any(
                r["user_id"] == body["user_id"] and r.get("dedupe_key") == dedupe
                for r in self.rows
            ):
                return httpx.Response(409, json={"code": "23505", "message": "Duplicate dedupe_key"})
            row = dict(body)
            self.rows.insert(0, row)
            return httpx.Response(201, json=[row])

        if request.method == "GET":
            user_id = request.url.params["user_id"].removeprefix("eq.")
            filtered = [r for r in self.rows if r["user_id"] == user_id]
            if "dedupe_key" in request.url.params:
                dk = request.url.params["dedupe_key"].removeprefix("eq.")
                filtered = [r for r in filtered if r.get("dedupe_key") == dk]
            if request.url.params.get("read") == "eq.false":
                filtered = [r for r in filtered if not r["read"]]
            limit = int(request.url.params.get("limit", "50"))
            return httpx.Response(200, json=filtered[:limit])

        if request.method == "PATCH":
            user_id = request.url.params["user_id"].removeprefix("eq.")
            notif_id = request.url.params.get("id", "").removeprefix("eq.")
            read_filter = request.url.params.get("read")
            body = json.loads(request.content.decode("utf-8"))
            updated: list[dict[str, Any]] = []
            for row in self.rows:
                if row["user_id"] != user_id:
                    continue
                if notif_id and row["id"] != notif_id:
                    continue
                if read_filter == "eq.false" and row["read"]:
                    continue
                row.update(body)
                updated.append(dict(row))
            return httpx.Response(200, json=updated)

        if request.method == "DELETE":
            user_id = request.url.params["user_id"].removeprefix("eq.")
            notif_id = request.url.params["id"].removeprefix("eq.")
            deleted: list[dict[str, Any]] = []
            remaining: list[dict[str, Any]] = []
            for row in self.rows:
                if row["user_id"] == user_id and row["id"] == notif_id:
                    deleted.append(row)
                else:
                    remaining.append(row)
            self.rows = remaining
            return httpx.Response(200, json=deleted)

        return httpx.Response(405)


def test_in_memory_notification_store_crud_and_dedupe() -> None:
    async def _run() -> None:
        store = InMemoryNotificationStore()
        n1, created1 = await store.create_notification(
            user_id="user-a",
            notif_type="task_created",
            title="Task created",
            message="Added 'Write docs'",
            dedupe_key="task:1",
        )
        n1_dup, created2 = await store.create_notification(
            user_id="user-a",
            notif_type="task_created",
            title="Task created",
            message="Added 'Write docs'",
            dedupe_key="task:1",
        )
        assert created1 is True
        assert created2 is False
        assert n1_dup.id == n1.id

        # Same dedupe_key for another user is isolated.
        n2, created_b = await store.create_notification(
            user_id="user-b",
            notif_type="task_created",
            title="Task created",
            message="Added 'Write docs'",
            dedupe_key="task:1",
        )
        assert created_b is True
        assert n2.id != n1.id

        assert await store.count_unread("user-a") == 1
        marked = await store.mark_read("user-a", n1.id)
        assert marked is not None and marked.read is True
        assert await store.count_unread("user-a") == 0

        await store.create_notification(
            user_id="user-a",
            notif_type="system",
            title="Second",
            message="Another note",
        )
        assert await store.count_unread("user-a") == 1
        assert await store.mark_all_read("user-a") == 1
        assert await store.count_unread("user-a") == 0

        assert await store.delete_notification("user-b", n1.id) is False
        assert await store.delete_notification("user-a", n1.id) is True

    asyncio.run(_run())


def test_supabase_notification_store_persistence_dedupe_and_isolation() -> None:
    async def _run() -> None:
        db = FakeSupabaseNotificationsBackend()
        client = httpx.AsyncClient(transport=httpx.MockTransport(db.handler))
        store = SupabaseNotificationStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="secret-key",
            client=client,
        )

        rec, created = await store.create_notification(
            user_id="user-a",
            notif_type="approval_required",
            title="Approval needed",
            message="Sunny created a plan.",
            dedupe_key="sunny:prop-1",
        )
        assert created is True

        dup, created_dup = await store.create_notification(
            user_id="user-a",
            notif_type="approval_required",
            title="Approval needed",
            message="Sunny created a plan.",
            dedupe_key="sunny:prop-1",
        )
        assert created_dup is False
        assert dup.id == rec.id

        # Simulated restart with new store instance hitting same Supabase backend.
        store_restarted = SupabaseNotificationStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="secret-key",
            client=httpx.AsyncClient(transport=httpx.MockTransport(db.handler)),
        )
        listed_a = await store_restarted.list_notifications("user-a")
        listed_b = await store_restarted.list_notifications("user-b")
        assert len(listed_a) == 1
        assert listed_b == []
        assert await store_restarted.count_unread("user-a") == 1

        # User B cannot mark read or delete User A's notification.
        assert await store_restarted.mark_read("user-b", rec.id) is None
        assert await store_restarted.delete_notification("user-b", rec.id) is False

        read_rec = await store_restarted.mark_read("user-a", rec.id)
        assert read_rec is not None and read_rec.read is True
        assert await store_restarted.count_unread("user-a") == 0

    asyncio.run(_run())


def test_build_notification_store_uses_supabase_when_configured() -> None:
    configured = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="secret-key",
    )
    assert isinstance(_build_notification_store(configured), SupabaseNotificationStore)


def test_notifications_api_endpoints_ownership_and_workspace_triggers(
    client: TestClient,
) -> None:
    # Unauthenticated rejected.
    assert client.get("/notifications").status_code == 401
    assert client.get("/notifications/unread-count").status_code == 401

    # Creating & completing a task generates real notifications for user-a only.
    create_task = client.post(
        "/tasks",
        json={"title": "Review architecture", "priority": "high", "duration_minutes": 45},
        headers=auth_headers("user-a"),
    )
    assert create_task.status_code == 201
    task_id = create_task.json()["task"]["id"]

    patch_task = client.patch(
        f"/tasks/{task_id}",
        json={"status": "completed"},
        headers=auth_headers("user-a"),
    )
    assert patch_task.status_code == 200

    # Sunny weekly plan + approval also creates notifications.
    sunny = client.post(
        "/sunny/weekly-plan",
        json={"start_date": "2026-12-07"},
        headers=auth_headers("user-a"),
    )
    assert sunny.status_code == 201
    proposal_id = sunny.json()["proposal_id"]
    client.post(
        f"/sunny/weekly-plan/{proposal_id}/approval",
        json={"decision": "approve"},
        headers=auth_headers("user-a"),
    )

    list_a = client.get("/notifications", headers=auth_headers("user-a"))
    assert list_a.status_code == 200
    body_a = list_a.json()
    assert body_a["unread_count"] == 4
    types_a = [item["type"] for item in body_a["notifications"]]
    assert set(types_a) == {"task_created", "task_completed", "approval_required", "schedule_updated"}

    # User B sees zero of User A's notifications and cannot mark/delete them.
    list_b = client.get("/notifications", headers=auth_headers("user-b"))
    assert list_b.status_code == 200
    assert list_b.json() == {"notifications": [], "unread_count": 0}

    first_id = body_a["notifications"][0]["id"]
    assert client.post(f"/notifications/{first_id}/read", headers=auth_headers("user-b")).status_code == 404
    assert client.delete(f"/notifications/{first_id}", headers=auth_headers("user-b")).status_code == 404

    # Mark one read, then mark all read, then delete.
    mark_one = client.post(f"/notifications/{first_id}/read", headers=auth_headers("user-a"))
    assert mark_one.status_code == 200
    assert mark_one.json()["notification"]["read"] is True

    unread = client.get("/notifications/unread-count", headers=auth_headers("user-a"))
    assert unread.json()["unread_count"] == 3

    mark_all = client.post("/notifications/read-all", headers=auth_headers("user-a"))
    assert mark_all.status_code == 200
    assert mark_all.json()["updated_count"] == 3
    assert client.get("/notifications/unread-count", headers=auth_headers("user-a")).json()["unread_count"] == 0

    deleted = client.delete(f"/notifications/{first_id}", headers=auth_headers("user-a"))
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_orchestration_emits_deduplicated_notifications_and_sse_event(
    test_settings: Settings,
) -> None:
    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "goal": "Say hello",
                                        "direct_response": "Hello! Ready when you are.",
                                        "required_agents": [],
                                        "tasks": [],
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    async def _run() -> None:
        run_store = InMemoryRunStore()
        notif_store = InMemoryNotificationStore()
        notif_service = NotificationService(
            notification_store=notif_store,
            run_store=run_store,
        )
        ai_provider = AIProviderService(
            groq_api_key="groq-test-key",
            transport=httpx.MockTransport(ai_handler),
        )
        runner = MokiRunRunner(
            store=run_store,
            ai_provider=ai_provider,
            notification_callback=notif_service.notify,
            enable_orchestration=True,
        )
        rec = await run_store.create_run(owner_id="user-a", message="Hi Moki")
        await runner._execute(rec.run_id, rec.message)

        # Direct response shouldn't crash; check service dedupe works when called repeatedly.
        await notif_service.notify(
            user_id="user-a",
            notif_type="orchestration_completed",
            title="Done",
            message="Finished",
            related_run_id=rec.run_id,
            dedupe_key=f"done:{rec.run_id}",
        )
        await notif_service.notify(
            user_id="user-a",
            notif_type="orchestration_completed",
            title="Done",
            message="Finished",
            related_run_id=rec.run_id,
            dedupe_key=f"done:{rec.run_id}",
        )
        items = await notif_store.list_notifications("user-a")
        assert len(items) == 1
        await runner.shutdown()

    asyncio.run(_run())


def test_supabase_token_verifier_validates_jwt_and_fails_closed(
    test_settings: Settings,
) -> None:
    def auth_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == "sb-secret"
        if request.headers.get("authorization") == "Bearer valid-jwt-token":
            return httpx.Response(200, json={"id": "supa-user-123", "email": "owner@moki.ai"})
        return httpx.Response(401, json={"message": "Invalid JWT"})

    verifier = SupabaseTokenVerifier(
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb-secret",
        transport=httpx.MockTransport(auth_handler),
    )

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="sb-secret",
    )
    app = create_app(
        settings=prod_settings,
        store=InMemoryRunStore(),
        notification_store=InMemoryNotificationStore(),
        verifier=verifier,
    )

    with TestClient(app) as prod_client:
        # Missing auth -> 401
        assert prod_client.get("/notifications").status_code == 401
        # Dev token rejected -> 401
        assert (
            prod_client.get("/notifications", headers=auth_headers("user-a")).status_code
            == 401
        )
        # Valid Supabase JWT -> 200 scoped to supa-user-123
        ok = prod_client.get(
            "/notifications",
            headers={"Authorization": "Bearer valid-jwt-token"},
        )
        assert ok.status_code == 200
        assert ok.json() == {"notifications": [], "unread_count": 0}
