"""Tests for Moki orchestration planning, DAG validation, review loops, specialists, and cancellation."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr
import pytest

from app.agents.echo import EchoAgent
from app.agents.scout import ScoutAgent
from app.config import Settings
from app.main import create_app
from app.orchestration.contracts import (
    PlanValidationError,
    ReviewDecision,
    validate_execution_plan,
)
from app.orchestration.moki_runner import MokiRunRunner
from app.orchestration.sunny_runner import SunnyRunner
from app.services.ai_provider import AIProviderService
from app.storage.memory import InMemoryRunStore
from app.storage.tasks import InMemoryTaskRepository
from tests.conftest import auth_headers


def _groq_json_response(payload: dict | str) -> httpx.Response:
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
    )


def _read_sse_events(
    client: TestClient,
    url: str,
    *,
    headers: dict[str, str],
) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    with client.stream("GET", url, headers=headers) as response:
        assert response.status_code == 200
        current: dict[str, str] = {}
        for line in response.iter_lines():
            if line == "":
                if "data" in current:
                    events.append(
                        {
                            "id": current.get("id"),
                            "event": current.get("event"),
                            "payload": json.loads(current["data"]),
                        }
                    )
                    current = {}
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            current[field] = value.lstrip(" ")
    return events


def test_plan_validation_rejects_unknown_agents_cycles_and_bad_dependencies() -> None:
    valid = validate_execution_plan(
        {
            "goal": "Research and draft an email",
            "required_agents": ["scout", "echo"],
            "tasks": [
                {
                    "task_id": "t1",
                    "assigned_agent": "scout",
                    "instruction": "Research AI frameworks",
                    "depends_on": [],
                    "expected_output": "Cited research brief",
                },
                {
                    "task_id": "t2",
                    "assigned_agent": "echo",
                    "instruction": "Draft summary email",
                    "depends_on": ["t1"],
                    "expected_output": "Email draft",
                },
            ],
        }
    )
    assert [t.task_id for t in valid.tasks] == ["t1", "t2"]

    with pytest.raises(PlanValidationError, match="(?i)unknown specialist"):
        validate_execution_plan(
            {
                "goal": "Use fake agent",
                "required_agents": ["hacker"],
                "tasks": [
                    {
                        "task_id": "t1",
                        "assigned_agent": "hacker",
                        "instruction": "Do something",
                        "depends_on": [],
                        "expected_output": "x",
                    }
                ],
            }
        )

    with pytest.raises(PlanValidationError, match="(?i)unknown specialist"):
        validate_execution_plan(
            {
                "goal": "Task uses unknown specialist",
                "tasks": [
                    {
                        "task_id": "t1",
                        "assigned_agent": "rogue",
                        "instruction": "Do something",
                        "depends_on": [],
                        "expected_output": "x",
                    }
                ],
            }
        )

    with pytest.raises(PlanValidationError, match="unknown task_id"):
        validate_execution_plan(
            {
                "goal": "Missing dep",
                "tasks": [
                    {
                        "task_id": "t1",
                        "assigned_agent": "echo",
                        "instruction": "Draft",
                        "depends_on": ["missing"],
                        "expected_output": "x",
                    }
                ],
            }
        )

    with pytest.raises(PlanValidationError, match="cannot depend on itself"):
        validate_execution_plan(
            {
                "goal": "Self cycle",
                "tasks": [
                    {
                        "task_id": "t1",
                        "assigned_agent": "echo",
                        "instruction": "Draft",
                        "depends_on": ["t1"],
                        "expected_output": "x",
                    }
                ],
            }
        )

    with pytest.raises(PlanValidationError, match="dependency cycle"):
        validate_execution_plan(
            {
                "goal": "Cycle",
                "tasks": [
                    {
                        "task_id": "t1",
                        "assigned_agent": "scout",
                        "instruction": "A",
                        "depends_on": ["t2"],
                        "expected_output": "x",
                    },
                    {
                        "task_id": "t2",
                        "assigned_agent": "echo",
                        "instruction": "B",
                        "depends_on": ["t1"],
                        "expected_output": "x",
                    },
                ],
            }
        )


def test_review_decision_does_not_reject_on_low_score_alone() -> None:
    decision = ReviewDecision(
        approved=False,
        quality_score=4.0,
        issues=[],
        revision_instructions=[],
        user_attention_required=False,
        review_summary="Score is low but no concrete issue was found.",
    )
    assert decision.approved is True


def test_sequential_delegation_scout_to_echo_with_review_and_revision(
    test_settings: Settings,
) -> None:
    echo_prompts: list[str] = []
    echo_calls = 0
    tavily_calls = 0

    def tavily_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal tavily_calls
        tavily_calls += 1
        return httpx.Response(
            200,
            json={
                "answer": "LangGraph and CrewAI are popular multi-agent orchestration frameworks.",
                "results": [
                    {
                        "title": "Agent Frameworks Guide",
                        "url": "https://example.com/agent-frameworks",
                        "content": "LangGraph models stateful graphs; CrewAI coordinates role-based agents.",
                    }
                ],
            },
        )

    def ai_handler(request: httpx.Request) -> httpx.Response:
        nonlocal echo_calls
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        user_prompt = body["messages"][1]["content"]

        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            return _groq_json_response(
                {
                    "goal": "Research AI agent frameworks and draft a team email",
                    "required_agents": ["scout", "echo"],
                    "tasks": [
                        {
                            "task_id": "research_1",
                            "assigned_agent": "scout",
                            "instruction": "Research top AI agent frameworks",
                            "depends_on": [],
                            "expected_output": "Research brief with sources",
                        },
                        {
                            "task_id": "draft_1",
                            "assigned_agent": "echo",
                            "instruction": "Draft a concise team email summarizing Scout's findings",
                            "depends_on": ["research_1"],
                            "expected_output": "Team update email",
                        },
                    ],
                }
            )

        if "You are Scout" in system_prompt:
            return _groq_json_response(
                "Summary\nLangGraph and CrewAI lead stateful and role-based orchestration.\n\n"
                "Key findings\n- Agent Frameworks Guide highlights LangGraph and CrewAI.\n\n"
                "Sources\n- Agent Frameworks Guide (https://example.com/agent-frameworks): Stateful graphs vs role-based crews."
            )

        if "You are Echo" in system_prompt:
            echo_calls += 1
            echo_prompts.append(user_prompt)
            if echo_calls == 1:
                return _groq_json_response("Hi team,\n\nHere is a quick draft about AI frameworks.\n\nBest,\nMoki")
            return _groq_json_response(
                "Subject: AI Agent Frameworks Overview\n\nHi team,\n\n"
                "Based on our research (Agent Frameworks Guide), LangGraph excels at stateful graphs while CrewAI focuses on role-based collaboration.\n\nBest,\nAlex"
            )

        if "Moki's quality reviewer" in system_prompt:
            payload = json.loads(user_prompt)
            agent = payload["task"]["assigned_agent"]
            if agent == "echo" and echo_calls == 1:
                return _groq_json_response(
                    {
                        "approved": False,
                        "quality_score": 5.0,
                        "issues": ["Missing specific framework names from Scout's findings and missing Subject line."],
                        "revision_instructions": [
                            "Include LangGraph and CrewAI from Scout's findings.",
                            "Add a clear Subject line.",
                        ],
                        "user_attention_required": False,
                        "review_summary": "Needs specific framework names and a Subject line.",
                    }
                )
            return _groq_json_response(
                {
                    "approved": True,
                    "quality_score": 9.0,
                    "issues": [],
                    "revision_instructions": [],
                    "user_attention_required": False,
                    "review_summary": "Accurate, complete, and grounded in evidence.",
                }
            )

        # Final synthesizer
        return _groq_json_response(
            "### Team Email Draft\n\nSubject: AI Agent Frameworks Overview\n\n"
            "Hi team,\n\nBased on Agent Frameworks Guide, LangGraph excels at stateful graphs while CrewAI focuses on role-based collaboration.\n\nBest,\nAlex"
        )

    store = InMemoryRunStore()
    task_repo = InMemoryTaskRepository()
    ai_provider = AIProviderService(
        groq_api_key="groq-test-key",
        transport=httpx.MockTransport(ai_handler),
    )
    scout = ScoutAgent(
        tavily_api_key="tvly-test-key",
        ai_provider=ai_provider,
        transport=httpx.MockTransport(tavily_handler),
    )
    echo = EchoAgent(ai_provider=ai_provider)
    runner = MokiRunRunner(
        store=store,
        task_repository=task_repo,
        ai_provider=ai_provider,
        scout_agent=scout,
        echo_agent=echo,
        sunny_runner=SunnyRunner(task_repository=task_repo),
        max_specialist_retries=2,
        enable_orchestration=True,
    )

    app = create_app(
        settings=test_settings.model_copy(update={"app_env": "local"}),
        store=store,
        runner=runner,
    )

    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Research AI agent frameworks and email my team"},
            headers=auth_headers("user-a"),
        )
        assert create_resp.status_code == 201
        run_id = create_resp.json()["run_id"]

        events = _read_sse_events(client, f"/runs/{run_id}/events", headers=auth_headers("user-a"))

    event_types = [e["event"] for e in events]
    assert event_types == [
        "request_understood",
        "execution_plan_created",
        "delegation_started",
        "specialist_started",
        "review_started",
        "review_passed",
        "specialist_completed",
        "delegation_started",
        "specialist_started",
        "review_started",
        "revision_requested",
        "specialist_started",
        "review_started",
        "review_passed",
        "specialist_completed",
        "final_response_ready",
    ]
    assert tavily_calls == 1
    assert echo_calls == 2
    assert "Include LangGraph and CrewAI" in echo_prompts[1]
    assert "Agent Frameworks Guide" in echo_prompts[1]
    final_payload = events[-1]["payload"]
    assert isinstance(final_payload, dict)
    final_data = final_payload["data"]
    assert final_data["passed_review"] is True
    assert len(final_data["sources"]) == 1
    assert final_data["sources"][0]["url"] == "https://example.com/agent-frameworks"


def test_parallel_delegation_runs_independent_specialists_concurrently(
    test_settings: Settings,
) -> None:
    active_count = 0
    max_concurrent = 0

    async def tracked_tavily(request: httpx.Request) -> httpx.Response:
        nonlocal active_count, max_concurrent
        active_count += 1
        max_concurrent = max(max_concurrent, active_count)
        await asyncio.sleep(0.05)
        active_count -= 1
        return httpx.Response(
            200,
            json={
                "answer": "Best practices include time blocking.",
                "results": [
                    {
                        "title": "Time Blocking Guide",
                        "url": "https://example.com/time-blocking",
                        "content": "Protect deep work blocks.",
                    }
                ],
            },
        )

    async def tracked_ai(request: httpx.Request) -> httpx.Response:
        nonlocal active_count, max_concurrent
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        user_prompt = body["messages"][1]["content"]

        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            return _groq_json_response(
                {
                    "goal": "Research time blocking and draft an intro note in parallel",
                    "required_agents": ["scout", "echo"],
                    "tasks": [
                        {
                            "task_id": "t_scout",
                            "assigned_agent": "scout",
                            "instruction": "Research time blocking",
                            "depends_on": [],
                            "expected_output": "Research brief",
                        },
                        {
                            "task_id": "t_echo",
                            "assigned_agent": "echo",
                            "instruction": "Draft a short motivational note for deep work",
                            "depends_on": [],
                            "expected_output": "Motivational note",
                        },
                    ],
                }
            )

        if "You are Echo" in system_prompt:
            active_count += 1
            max_concurrent = max(max_concurrent, active_count)
            await asyncio.sleep(0.05)
            active_count -= 1
            return _groq_json_response("Stay focused on deep work blocks today!")

        if "Moki's quality reviewer" in system_prompt:
            return _groq_json_response(
                {
                    "approved": True,
                    "quality_score": 9.0,
                    "issues": [],
                    "revision_instructions": [],
                    "user_attention_required": False,
                    "review_summary": "Accepted.",
                }
            )

        return _groq_json_response("Combined research and motivational note ready.")

    async def _run() -> None:
        store = InMemoryRunStore()
        ai_provider = AIProviderService(
            groq_api_key="groq-test-key",
            transport=httpx.MockTransport(tracked_ai),
        )
        scout = ScoutAgent(
            tavily_api_key="tvly-test-key",
            ai_provider=ai_provider,
            transport=httpx.MockTransport(tracked_tavily),
        )
        echo = EchoAgent(ai_provider=ai_provider)
        runner = MokiRunRunner(
            store=store,
            ai_provider=ai_provider,
            scout_agent=scout,
            echo_agent=echo,
            enable_orchestration=True,
        )
        rec = await store.create_run(owner_id="user-a", message="Research time blocking and write a note")
        await runner._execute(rec.run_id, rec.message)
        events = await store.list_events(rec.run_id)
        delegation_events = [e for e in events if e.type == "delegation_started"]
        assert len(delegation_events) == 1
        assert delegation_events[0].data["execution_mode"] == "parallel"
        assert max_concurrent >= 2
        assert events[-1].type == "final_response_ready"
        await runner.shutdown()

    asyncio.run(_run())


def test_retry_limit_enforced_and_best_partial_result_preserved() -> None:
    echo_attempts = 0

    def ai_handler(request: httpx.Request) -> httpx.Response:
        nonlocal echo_attempts
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        user_prompt = body["messages"][1]["content"]

        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            return _groq_json_response(
                {
                    "goal": "Draft a detailed executive update",
                    "required_agents": ["echo"],
                    "tasks": [
                        {
                            "task_id": "draft_1",
                            "assigned_agent": "echo",
                            "instruction": "Draft executive update",
                            "depends_on": [],
                            "expected_output": "Executive update email",
                        }
                    ],
                }
            )
        if "You are Echo" in system_prompt:
            echo_attempts += 1
            return _groq_json_response(f"Draft attempt {echo_attempts}: Quarterly update summary.")
        if "Moki's quality reviewer" in system_prompt:
            return _groq_json_response(
                {
                    "approved": False,
                    "quality_score": 6.0 if echo_attempts == 1 else 4.0,
                    "issues": ["Missing concrete Q3 metrics."],
                    "revision_instructions": ["Add exact Q3 metrics."],
                    "user_attention_required": True,
                    "review_summary": "Metrics still missing.",
                }
            )
        return _groq_json_response("Summary")

    async def _run() -> None:
        store = InMemoryRunStore()
        ai_provider = AIProviderService(
            groq_api_key="groq-test-key",
            transport=httpx.MockTransport(ai_handler),
        )
        runner = MokiRunRunner(
            store=store,
            ai_provider=ai_provider,
            echo_agent=EchoAgent(ai_provider=ai_provider),
            max_specialist_retries=1,
            enable_orchestration=True,
        )
        rec = await store.create_run(owner_id="user-a", message="Draft an executive update")
        await runner._execute(rec.run_id, rec.message)
        events = await store.list_events(rec.run_id)
        final_evt = events[-1]
        assert final_evt.type == "final_response_ready"
        assert echo_attempts == 2  # initial attempt + 1 retry
        assert final_evt.data["passed_review"] is False
        assert "Missing concrete Q3 metrics" in final_evt.data["incomplete_warnings"][0]
        # Preserved highest-scoring attempt (attempt 1 scored 6.0 vs attempt 2 scored 4.0).
        assert "Draft attempt 1" in final_evt.data["answer"]
        await runner.shutdown()

    asyncio.run(_run())


def test_direct_moki_response_skips_unnecessary_specialists() -> None:
    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        assert "ONLY to produce a structured JSON execution plan" in system_prompt
        return _groq_json_response(
            {
                "goal": "Greet user and explain Moki's capabilities",
                "needs_clarification": False,
                "clarification_question": None,
                "direct_response": "Hi! I'm Moki. I can coordinate Scout, Echo, Pip, and Sunny whenever you need research, writing, tasks, or weekly plans.",
                "required_agents": [],
                "tasks": [],
            }
        )

    async def _run() -> None:
        store = InMemoryRunStore()
        ai_provider = AIProviderService(
            groq_api_key="groq-test-key",
            transport=httpx.MockTransport(ai_handler),
        )
        runner = MokiRunRunner(
            store=store,
            ai_provider=ai_provider,
            enable_orchestration=True,
        )
        rec = await store.create_run(owner_id="user-a", message="Hello Moki, what can you do?")
        await runner._execute(rec.run_id, rec.message)
        events = await store.list_events(rec.run_id)
        assert [e.type for e in events] == [
            "request_understood",
            "execution_plan_created",
            "final_response_ready",
        ]
        assert events[-1].data["required_agents"] == []
        await runner.shutdown()

    asyncio.run(_run())


def test_orchestrated_sunny_weekly_plan_preserves_approval_flow(
    test_settings: Settings,
) -> None:
    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]
        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            return _groq_json_response(
                {
                    "goal": "Organise user's assignments for the week",
                    "required_agents": ["sunny"],
                    "tasks": [
                        {
                            "task_id": "plan_week",
                            "assigned_agent": "sunny",
                            "instruction": "Generate a weekly plan for pending flexible tasks",
                            "depends_on": [],
                            "expected_output": "Weekly plan proposal awaiting approval",
                        }
                    ],
                }
            )
        if "Moki's quality reviewer" in system_prompt:
            return _groq_json_response(
                {
                    "approved": True,
                    "quality_score": 9.0,
                    "issues": [],
                    "revision_instructions": [],
                    "user_attention_required": True,
                    "review_summary": "Weekly plan proposal is complete and awaits approval.",
                }
            )
        return _groq_json_response("Sunny prepared your weekly plan. Approve below to apply it.")

    store = InMemoryRunStore()
    task_repo = InMemoryTaskRepository()
    sunny = SunnyRunner(task_repository=task_repo)
    ai_provider = AIProviderService(
        groq_api_key="groq-test-key",
        transport=httpx.MockTransport(ai_handler),
    )
    runner = MokiRunRunner(
        store=store,
        task_repository=task_repo,
        ai_provider=ai_provider,
        sunny_runner=sunny,
        enable_orchestration=True,
    )
    app = create_app(
        settings=test_settings.model_copy(update={"app_env": "local"}),
        store=store,
        runner=runner,
    )
    app.state.task_repository = task_repo
    app.state.sunny_runner = sunny

    with TestClient(app) as client:
        client.post(
            "/tasks",
            json={
                "title": "Finish ML assignment",
                "priority": "high",
                "duration_minutes": 90,
            },
            headers=auth_headers("user-a"),
        )
        run_resp = client.post(
            "/runs",
            json={"message": "Help me organise my assignments this week"},
            headers=auth_headers("user-a"),
        )
        assert run_resp.status_code == 201
        run_id = run_resp.json()["run_id"]

        events = _read_sse_events(client, f"/runs/{run_id}/events", headers=auth_headers("user-a"))
        assert events[-1]["event"] == "proposal_ready"
        proposal_payload = events[-1]["payload"]
        assert isinstance(proposal_payload, dict)
        proposal_id = proposal_payload["data"]["proposal_id"]
        assert proposal_id.startswith("sunny-")

        # Before approval, task still has no start/end scheduled.
        state_before = client.get("/workspace/state", headers=auth_headers("user-a")).json()
        assert state_before["tasks"][0]["start"] is None

        approve_resp = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": proposal_id, "decision": "approve"},
            headers=auth_headers("user-a"),
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["status"] == "completed"

        state_after = client.get("/workspace/state", headers=auth_headers("user-a")).json()
        assert state_after["tasks"][0]["start"] is not None


def test_orchestrated_clarification_and_reply_flow(test_settings: Settings) -> None:
    call_idx = 0

    def ai_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        body = json.loads(request.content.decode())
        system_prompt = body["messages"][0]["content"]

        if "ONLY to produce a structured JSON execution plan" in system_prompt:
            if "Friday" not in body["messages"][1]["content"]:
                return _groq_json_response(
                    {
                        "goal": "Draft team update",
                        "needs_clarification": True,
                        "clarification_question": "What deadline should I mention in the update?",
                        "required_agents": [],
                        "tasks": [],
                    }
                )
            return _groq_json_response(
                {
                    "goal": "Draft team update with Friday deadline",
                    "required_agents": ["echo"],
                    "tasks": [
                        {
                            "task_id": "draft_1",
                            "assigned_agent": "echo",
                            "instruction": "Draft team update mentioning Friday deadline",
                            "depends_on": [],
                            "expected_output": "Email update",
                        }
                    ],
                }
            )
        if "You are Echo" in system_prompt:
            return _groq_json_response("Hi team, reminder that our milestone is due Friday.")
        return _groq_json_response(
            {
                "approved": True,
                "quality_score": 9.0,
                "issues": [],
                "revision_instructions": [],
                "user_attention_required": False,
                "review_summary": "Clear and accurate.",
            }
        )

    store = InMemoryRunStore()
    ai_provider = AIProviderService(
        groq_api_key="groq-test-key",
        transport=httpx.MockTransport(ai_handler),
    )
    runner = MokiRunRunner(
        store=store,
        ai_provider=ai_provider,
        echo_agent=EchoAgent(ai_provider=ai_provider),
        enable_orchestration=True,
    )
    app = create_app(
        settings=test_settings.model_copy(update={"app_env": "local"}),
        store=store,
        runner=runner,
    )

    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Send a deadline update to my team"},
            headers=auth_headers("user-a"),
        )
        run_id = create_resp.json()["run_id"]
        first_events = _read_sse_events(client, f"/runs/{run_id}/events", headers=auth_headers("user-a"))
        assert first_events[-1]["event"] == "needs_clarification"
        last_seq = first_events[-1]["payload"]["seq"]  # type: ignore[index]

        reply_resp = client.post(
            f"/runs/{run_id}/reply",
            json={"message": "Friday 5 PM"},
            headers=auth_headers("user-a"),
        )
        assert reply_resp.status_code == 202

        resumed_events = _read_sse_events(
            client,
            f"/runs/{run_id}/events",
            headers={**auth_headers("user-a"), "Last-Event-ID": str(last_seq)},
        )
        assert resumed_events[-1]["event"] == "final_response_ready"
        assert "Friday" in resumed_events[-1]["payload"]["data"]["answer"]  # type: ignore[index]


def test_missing_provider_fails_cleanly_without_faking_or_leaking_secrets() -> None:
    async def _run() -> None:
        store = InMemoryRunStore()
        ai_provider = AIProviderService(groq_api_key=None, google_api_key=None)
        runner = MokiRunRunner(
            store=store,
            ai_provider=ai_provider,
            enable_orchestration=True,
        )
        rec = await store.create_run(owner_id="user-a", message="Research AI frameworks")
        await runner._execute(rec.run_id, rec.message)
        updated = await store.get_run(rec.run_id)
        events = await store.list_events(rec.run_id)
        assert updated is not None
        assert updated.status == "failed"
        assert events[-1].type == "run_failed"
        assert "No AI provider is configured" in events[-1].data["reason"]
        await runner.shutdown()

    asyncio.run(_run())


def test_cancel_run_endpoint_stops_run_and_enforces_ownership(
    test_settings: Settings,
) -> None:
    async def slow_ai(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(2.0)
        return _groq_json_response(
            {
                "goal": "Slow",
                "direct_response": "Done",
                "required_agents": [],
                "tasks": [],
            }
        )

    store = InMemoryRunStore()
    ai_provider = AIProviderService(
        groq_api_key="groq-test-key",
        transport=httpx.MockTransport(slow_ai),
    )
    runner = MokiRunRunner(
        store=store,
        ai_provider=ai_provider,
        enable_orchestration=True,
    )
    app = create_app(
        settings=test_settings.model_copy(update={"app_env": "local"}),
        store=store,
        runner=runner,
    )

    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Take your time"},
            headers=auth_headers("user-a"),
        )
        run_id = create_resp.json()["run_id"]

        forbidden = client.post(
            f"/runs/{run_id}/cancel",
            headers=auth_headers("user-b"),
        )
        assert forbidden.status_code == 403

        cancelled = client.post(
            f"/runs/{run_id}/cancel",
            headers=auth_headers("user-a"),
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["cancelled"] is True
