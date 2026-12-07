"""Regression tests for multi-user task ID uniqueness, Pip normalization, and error sanitization."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from app.agents.scheduling import TaskScheduler
from app.orchestration.coordinator import MokiCoordinator
from app.orchestration.contracts import SpecialistResult
from app.orchestration.moki_runner import MokiRunRunner
from app.services.ai_provider import AIProviderService
from app.services.reliability import classify_error, sanitize_user_facing_error
from app.storage.memory import InMemoryRunStore
from app.storage.tasks import InMemoryTaskRepository
from app.storage.workspace_supabase import SupabaseTaskRepository


class StrictPkSupabaseWorkspaceSimulator:
    """PostgREST simulator enforcing global primary-key uniqueness like real PostgreSQL."""

    def __init__(self) -> None:
        self.workspace_tasks: dict[str, dict[str, Any]] = {}
        self.workspace_activities: dict[str, dict[str, Any]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        table = request.url.path.removeprefix("/rest/v1/")
        if table not in ("workspace_tasks", "workspace_activities"):
            return httpx.Response(404)
        store = self.workspace_tasks if table == "workspace_tasks" else self.workspace_activities

        if request.method == "GET":
            rows = list(store.values())
            if "user_id" in request.url.params:
                uid = request.url.params["user_id"].removeprefix("eq.")
                rows = [r for r in rows if r.get("user_id") == uid]
            return httpx.Response(200, json=rows)

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            pk = body["id"]
            if pk in store:
                return httpx.Response(
                    409,
                    json={
                        "code": "23505",
                        "message": f'duplicate key value violates unique constraint "{table}_pkey"',
                    },
                )
            store[pk] = dict(body)
            return httpx.Response(201, json=[store[pk]])

        return httpx.Response(405)


def test_multi_user_fixed_tasks_never_collide_on_global_pk() -> None:
    sim = StrictPkSupabaseWorkspaceSimulator()

    async def _run() -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(sim.handler),
            headers={"apikey": "sb_secret", "Content-Type": "application/json"},
        )
        repo = SupabaseTaskRepository(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret",
            client=client,
        )

        class FixedMeetingExtractor:
            def extract(self, message: str, **_kwargs: Any) -> dict[str, Any]:
                return {
                    "action": "add",
                    "title": "Project Review",
                    "start": "2030-03-10T10:00:00+05:30",
                    "end": "2030-03-10T11:00:00+05:30",
                    "duration_minutes": 60,
                    "deadline": None,
                    "task_type": "fixed",
                    "missing_fields": [],
                    "question": None,
                }

        store = InMemoryRunStore()
        runner = MokiRunRunner(
            store=store,
            extractor=FixedMeetingExtractor(),
            task_repository=repo,
            enable_orchestration=False,
        )

        run_a = await store.create_run(owner_id="user-friend-1", message="Schedule project review tomorrow 10am")
        run_b = await store.create_run(owner_id="user-friend-2", message="Schedule project review tomorrow 10am")
        run_c = await store.create_run(owner_id="user-friend-3", message="Schedule project review tomorrow 10am")

        await runner._execute(run_a.run_id, run_a.message)
        await runner._execute(run_b.run_id, run_b.message)
        await runner._execute(run_c.run_id, run_c.message)

        tasks_a = await repo.list_for_user("user-friend-1")
        tasks_b = await repo.list_for_user("user-friend-2")
        tasks_c = await repo.list_for_user("user-friend-3")

        assert len(tasks_a) == 1
        assert len(tasks_b) == 1
        assert len(tasks_c) == 1
        all_ids = {tasks_a[0]["id"], tasks_b[0]["id"], tasks_c[0]["id"]}
        assert len(all_ids) == 3
        assert all(tid.startswith("task-") for tid in all_ids)

        # Even if a caller explicitly passes legacy "T001" twice across users, SupabaseTaskRepository prevents 409
        await repo.add_for_user("user-friend-1", {"id": "T001", "title": "Legacy A"})
        await repo.add_for_user("user-friend-2", {"id": "T001", "title": "Legacy B"})
        assert len(await repo.list_for_user("user-friend-1")) == 2
        assert len(await repo.list_for_user("user-friend-2")) == 2

        await runner.shutdown()
        await client.aclose()

    asyncio.run(_run())


def test_pip_normalizes_nonstandard_task_type_and_computes_end_from_duration() -> None:
    async def _run() -> None:
        store = InMemoryRunStore()
        repo = InMemoryTaskRepository()

        class VagueMeetingExtractor:
            def extract(self, message: str, **_kwargs: Any) -> dict[str, Any]:
                return {
                    "action": "add",
                    "title": "Meeting",
                    "start": None,
                    "end": None,
                    "duration_minutes": None,
                    "deadline": None,
                    "task_type": "meeting",  # Non-standard LLM output that used to crash!
                    "missing_fields": ["start", "end"],
                    "question": "What date and time should I schedule the meeting for?",
                }

        runner = MokiRunRunner(
            store=store,
            extractor=VagueMeetingExtractor(),
            task_repository=repo,
            enable_orchestration=False,
        )
        run1 = await store.create_run(owner_id="user-1", message="schedule a meeting for me")
        await runner._execute(run1.run_id, run1.message)
        events1 = await store.list_events(run1.run_id)
        assert events1[-1].type == "needs_clarification"

        class StartPlusDurationExtractor:
            def extract(self, message: str, **_kwargs: Any) -> dict[str, Any]:
                return {
                    "action": "add",
                    "title": "Project Overview",
                    "start": "2030-03-11T09:00:00+05:30",
                    "end": None,
                    "duration_minutes": "45",
                    "deadline": None,
                    "task_type": "Fixed",
                    "missing_fields": ["end"],
                    "question": None,
                }

        runner2 = MokiRunRunner(
            store=store,
            extractor=StartPlusDurationExtractor(),
            task_repository=repo,
            enable_orchestration=False,
        )
        run2 = await store.create_run(owner_id="user-1", message="project overview tomorrow 45 mins 9 am")
        await runner2._execute(run2.run_id, run2.message)
        events2 = await store.list_events(run2.run_id)
        assert events2[-1].type == "plan_saved"
        saved = (await repo.list_for_user("user-1"))[0]
        assert saved["end"].startswith("2030-03-11T09:45:00")
        assert saved["duration_minutes"] == 45

        await runner.shutdown()
        await runner2.shutdown()

    asyncio.run(_run())


def test_task_scheduler_handles_mixed_naive_and_aware_datetimes() -> None:
    scheduler = TaskScheduler(
        [
            {
                "id": "task-existing",
                "title": "Existing naive task",
                "start": "2030-03-10T10:00:00",
                "end": "2030-03-10T11:00:00",
                "priority": "P1",
            }
        ]
    )
    clashes = scheduler.find_clashes(
        "2030-03-10T10:30:00+05:30",
        "2030-03-10T11:30:00+05:30",
    )
    assert len(clashes) == 1
    assert clashes[0]["task_id"] == "task-existing"


def test_error_sanitization_never_leaks_supabase_urls_and_skips_nonretryable_retries() -> None:
    req = httpx.Request("POST", "https://wbtufhowvxcjlzhcugor.supabase.co/rest/v1/workspace_tasks")
    resp = httpx.Response(409, request=req)
    exc = httpx.HTTPStatusError(
        "Client error '409 Conflict' for url 'https://wbtufhowvxcjlzhcugor.supabase.co/rest/v1/workspace_tasks'\n"
        "For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/409",
        request=req,
        response=resp,
    )

    classified = classify_error(exc)
    assert classified.retryable is False
    assert "supabase.co" not in classified.user_message
    assert "mozilla.org" not in classified.user_message
    assert "supabase.co" not in sanitize_user_facing_error(exc)

    async def _run() -> None:
        store = InMemoryRunStore()
        calls = 0

        def ai_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "goal": "Schedule meeting",
                                        "needs_clarification": False,
                                        "clarification_question": None,
                                        "direct_response": None,
                                        "required_agents": ["pip"],
                                        "tasks": [
                                            {
                                                "task_id": "t1",
                                                "assigned_agent": "pip",
                                                "instruction": "Schedule meeting",
                                                "depends_on": [],
                                                "expected_output": "Scheduled task",
                                            }
                                        ],
                                    }
                                )
                            }
                        }
                    ]
                },
            )

        ai_svc = AIProviderService(groq_api_key="g-key", transport=httpx.MockTransport(ai_handler))

        async def failing_pip(*_args: Any) -> SpecialistResult:
            nonlocal calls
            calls += 1
            raise exc

        coordinator = MokiCoordinator(
            store=store,
            ai_provider=ai_svc,
            pip_executor=failing_pip,
            max_retries=2,
        )
        run = await store.create_run(owner_id="user-1", message="Schedule meeting")
        outcome = await coordinator.execute_run(run_id=run.run_id, owner_id="user-1", message=run.message)
        assert outcome["outcome"] == "failed"
        assert calls == 1  # Non-retryable 409 should NOT burn 3 attempts

        events = await store.list_events(run.run_id)
        failed_evts = [e for e in events if e.type in ("specialist_failed", "run_failed")]
        assert len(failed_evts) >= 1
        for ev in failed_evts:
            reason = str(ev.data.get("reason") or "")
            assert "supabase.co" not in reason
            assert "mozilla.org" not in reason

    asyncio.run(_run())
