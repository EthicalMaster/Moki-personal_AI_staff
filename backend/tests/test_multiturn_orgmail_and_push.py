"""Tests for multi-turn task rescheduling, org/student email policy for Sunny, and Web Push endpoints."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.orchestration.moki_runner import GeminiTaskRequestExtractor, MokiRunRunner
from app.services.ai_provider import AIProviderService
from app.services.org_mail import filter_organizational_messages, validate_organizational_email
from app.storage.memory import InMemoryRunStore
from app.storage.tasks import InMemoryTaskRepository
from tests.conftest import auth_headers


def _groq_json(payload: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": json.dumps(payload)}}]},
    )


def test_multiturn_reschedule_updates_existing_task_inplace_and_preserves_history() -> None:
    now = datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
    tomorrow = now + timedelta(days=1)
    day_after = now + timedelta(days=2)
    t_start = tomorrow.replace(hour=10).isoformat()
    t_end = tomorrow.replace(hour=11).isoformat()
    d_start = day_after.replace(hour=10).isoformat()
    d_end = day_after.replace(hour=11).isoformat()

    observed_planner_contexts: list[str] = []
    extractor_calls: list[dict[str, Any]] = []

    class MultiTurnFakeExtractor:
        def extract(
            self,
            message: str,
            *,
            existing_tasks: list[dict[str, Any]] | None = None,
            recent_conversation: list[dict[str, Any]] | None = None,
        ) -> dict[str, Any]:
            extractor_calls.append(
                {
                    "message": message,
                    "existing_tasks": existing_tasks or [],
                    "recent_conversation": recent_conversation or [],
                }
            )
            if len(extractor_calls) == 1:
                return {
                    "action": "add",
                    "title": "Math Exam",
                    "start": t_start,
                    "end": t_end,
                    "task_type": "fixed",
                    "missing_fields": [],
                    "question": None,
                }
            target_id = existing_tasks[0]["id"] if existing_tasks else None
            return {
                "action": "reschedule",
                "target_task_id": target_id,
                "target_title": "Math Exam",
                "title": "Math Exam",
                "start": d_start,
                "end": d_end,
                "task_type": "fixed",
                "missing_fields": [],
                "question": None,
            }

    def ai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        messages = body["messages"]
        sys_prompt = messages[0]["content"]
        user_prompt = messages[1]["content"]
        if "produce a structured JSON execution plan" in sys_prompt:
            observed_planner_contexts.append(user_prompt)
            return _groq_json(
                {
                    "goal": "Schedule or update task",
                    "needs_clarification": False,
                    "clarification_question": None,
                    "direct_response": None,
                    "required_agents": ["pip"],
                    "tasks": [
                        {
                            "task_id": "t1",
                            "assigned_agent": "pip",
                            "instruction": user_prompt.splitlines()[1],
                            "depends_on": [],
                            "expected_output": "Task scheduled or shifted",
                        }
                    ],
                }
            )
        if "quality reviewer" in sys_prompt:
            return _groq_json(
                {
                    "approved": True,
                    "quality_score": 9.0,
                    "issues": [],
                    "revision_instructions": [],
                    "user_attention_required": False,
                    "review_summary": "Looks accurate.",
                }
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": "Updated your schedule."}}]})

    ai_provider = AIProviderService(
        groq_api_key="test-key",
        sync_transport=httpx.MockTransport(ai_handler),
        transport=httpx.MockTransport(ai_handler),
    )
    store = InMemoryRunStore()
    tasks = InMemoryTaskRepository()
    runner = MokiRunRunner(
        store=store,
        extractor=MultiTurnFakeExtractor(),
        task_repository=tasks,
        ai_provider=ai_provider,
        enable_orchestration=True,
    )

    async def _run() -> None:
        r1 = await store.create_run(owner_id="u-multi", message="Schedule Math Exam tomorrow 10 AM to 11 AM")
        await runner.start(r1.run_id, r1.message)
        await asyncio.sleep(0.15)
        saved_after_1 = await tasks.list_for_user("u-multi")
        assert len(saved_after_1) == 1
        assert saved_after_1[0]["start"] == t_start

        # Turn 2 references prior turn implicitly ("the task is shifted...")
        r2 = await store.create_run(
            owner_id="u-multi",
            message="Oh the task is shifted to day after tomorrow instead of tomorrow at the same time",
        )
        await runner.start(r2.run_id, r2.message)
        await asyncio.sleep(0.15)
        saved_after_2 = await tasks.list_for_user("u-multi")

        # Must update the same task in-place without duplicating!
        assert len(saved_after_2) == 1
        assert saved_after_2[0]["id"] == saved_after_1[0]["id"]
        assert saved_after_2[0]["start"] == d_start
        assert saved_after_2[0]["end"] == d_end

        # Verify planner & extractor received both prior conversation & existing task list!
        assert len(observed_planner_contexts) >= 2
        assert "Schedule Math Exam tomorrow" in observed_planner_contexts[1]
        assert len(extractor_calls[1]["existing_tasks"]) == 1
        assert len(extractor_calls[1]["recent_conversation"]) >= 1

    asyncio.run(_run())


def test_org_email_strictly_rejects_personal_and_filters_messages() -> None:
    for bad in ("alice@gmail.com", "bob@yahoo.co.in", "carol@outlook.com", "dave@proton.me"):
        try:
            validate_organizational_email(bad)
            raise AssertionError(f"Expected {bad} to be rejected")
        except ValueError as exc:
            assert "Personal email domain" in str(exc)

    student_addr, student_kind = validate_organizational_email("Alex.Kim@Stanford.EDU")
    assert student_addr == "alex.kim@stanford.edu"
    assert student_kind == "student"

    org_addr, org_kind = validate_organizational_email("lead@acme-robotics.com")
    assert org_addr == "lead@acme-robotics.com"
    assert org_kind == "organizational"

    approved, blocked = filter_organizational_messages(
        [
            {"sender": "friend@gmail.com", "subject": "Dinner tonight?", "body": "At 8pm"},
            {"sender": "alerts@amazon.com", "subject": "Your order shipped", "body": "Tracking #123"},
            {"sender": "cs-dept@stanford.edu", "subject": "CS229 Midsem Shift", "body": "Shifted to Friday 10 AM"},
        ]
    )
    assert blocked == 2
    assert len(approved) == 1
    assert approved[0]["sender"] == "cs-dept@stanford.edu"


def test_sunny_org_email_api_blocks_personal_and_proposes_ics_on_approval(client: TestClient) -> None:
    headers = auth_headers("student-org")

    # Proposing before connecting fails
    no_conn = client.post(
        "/sunny/org-email/propose",
        headers=headers,
        json={"ics_or_notice_text": "BEGIN:VEVENT\nSUMMARY:Quiz\nDTSTART:20261208T100000\nEND:20261208T110000\nEND:VEVENT"},
    )
    assert no_conn.status_code == 400

    # Personal email rejected on connect
    bad_conn = client.post(
        "/sunny/org-email/connect",
        headers=headers,
        json={"email": "student@gmail.com"},
    )
    assert bad_conn.status_code == 400

    # Connect verified .edu student email
    ok_conn = client.post(
        "/sunny/org-email/connect",
        headers=headers,
        json={"email": "alex@mit.edu"},
    )
    assert ok_conn.status_code == 200
    assert ok_conn.json()["work_email"] == "alex@mit.edu"
    assert ok_conn.json()["work_email_kind"] == "student"

    # Generate Sunny proposal mixing 1 personal sender (dropped) + 1 valid ICS event
    propose = client.post(
        "/sunny/org-email/propose",
        headers=headers,
        json={
            "messages": [
                {"sender": "buddy@gmail.com", "subject": "Movie plan", "body": "7pm?"},
            ],
            "ics_or_notice_text": (
                "BEGIN:VCALENDAR\nBEGIN:VEVENT\n"
                "SUMMARY:6.824 Distributed Systems Lab\n"
                "DTSTART:20261208T140000\nDTEND:20261208T153000\n"
                "END:VEVENT\nEND:VCALENDAR"
            ),
            "start_date": "2026-12-07",
        },
    )
    assert propose.status_code == 201
    proposal_body = propose.json()
    assert proposal_body["filtered_personal_count"] == 1
    assert proposal_body["applied"] is False
    assert any(t["title"] == "6.824 Distributed Systems Lab" for t in proposal_body["plan"]["scheduled_tasks"])

    # Task is NOT saved until user explicitly approves!
    before_ws = client.get("/workspace/state", headers=headers).json()
    assert len(before_ws["tasks"]) == 0

    approve = client.post(
        f"/sunny/weekly-plan/{proposal_body['proposal_id']}/approval",
        headers=headers,
        json={"decision": "approve"},
    )
    assert approve.status_code == 200
    assert approve.json()["applied"] is True
    assert approve.json()["updated_tasks"] >= 1

    after_ws = client.get("/workspace/state", headers=headers).json()
    assert any(t["title"] == "6.824 Distributed Systems Lab" for t in after_ws["tasks"])


def test_web_push_subscription_lifecycle(client: TestClient) -> None:
    headers = auth_headers("push-user")
    cfg = client.get("/notifications/push-config", headers=headers)
    assert cfg.status_code == 200
    assert cfg.json()["subscribed_devices"] == 0

    bad = client.post(
        "/notifications/push-subscribe",
        headers=headers,
        json={"endpoint": "http://insecure.example/sub", "keys": {}},
    )
    assert bad.status_code == 400

    good = client.post(
        "/notifications/push-subscribe",
        headers=headers,
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": "k1", "auth": "k2"}},
    )
    assert good.status_code == 201
    assert good.json()["subscribed_devices"] == 1

    removed = client.delete("/notifications/push-subscribe", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["subscribed_devices"] == 0


def test_sunny_polite_empty_reply_rolling_horizon_and_notification_reading(
    client: TestClient,
) -> None:
    headers = auth_headers("sunny-smart")

    # 1. Empty workspace with allow_polite_empty=True returns polite message without empty proposal
    polite = client.post(
        "/sunny/weekly-plan",
        headers=headers,
        json={"start_date": "2026-12-03", "horizon_days": 14, "rolling": True, "allow_polite_empty": True},
    )
    assert polite.status_code == 201
    polite_body = polite.json()
    assert polite_body["nothing_to_schedule"] is True
    assert polite_body["requires_approval"] is False
    assert polite_body["proposal_id"] is None
    assert "no unscheduled deadlines" in polite_body["polite_message"].lower()
    assert polite_body["plan"]["week_start"] == "2026-12-03"
    assert polite_body["plan"]["week_end"] == "2026-12-16"

    # 2. Informational org email notice with no deadline -> polite reply, no empty proposal
    assert (
        client.post(
            "/sunny/org-email/connect",
            headers=headers,
            json={"email": "student@ds.study.iitm.ac.in"},
        ).status_code
        == 200
    )
    info_notice = client.post(
        "/sunny/org-email/propose",
        headers=headers,
        json={
            "messages": [
                {
                    "sender": "dean@study.iitm.ac.in",
                    "subject": "Welcome to the new semester",
                    "body": "Wishing everyone a wonderful learning term ahead!",
                }
            ]
        },
    )
    assert info_notice.status_code == 201
    info_body = info_notice.json()
    assert info_body["nothing_to_schedule"] is True
    assert info_body["requires_approval"] is False
    assert info_body["proposal_id"] is None
    assert "informational" in info_body["polite_message"].lower()

    # 3. Recent 7-day notification with a deadline is extracted and proposed into rolling 14d schedule
    def _mock_notif_ai(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "items": [
                                        {
                                            "title": "Submit Deep Learning Assignment 3",
                                            "start": None,
                                            "end": None,
                                            "deadline": "2026-12-12T23:59:00+05:30",
                                            "duration_minutes": 90,
                                            "priority": "P1",
                                            "source_subject": "Recent Notification",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    client.app.state.sunny_runner._ai_provider = AIProviderService(
        groq_api_key="test-key",
        transport=httpx.MockTransport(_mock_notif_ai),
    )
    asyncio.run(
        client.app.state.notification_store.create_notification(
            user_id="sunny-smart",
            notif_type="system",
            title="Upcoming IITM Deadline Alert",
            message="Submit Deep Learning Assignment 3 by Dec 12 at 11:59 PM.",
        )
    )

    planned = client.post(
        "/sunny/weekly-plan",
        headers=headers,
        json={"start_date": "2026-12-03", "horizon_days": 14, "rolling": True, "allow_polite_empty": True},
    )
    assert planned.status_code == 201
    planned_body = planned.json()
    assert planned_body["nothing_to_schedule"] is False
    assert planned_body["requires_approval"] is True
    assert planned_body["notification_deadlines_found"] == 1
    assert any(
        t["title"] == "Submit Deep Learning Assignment 3"
        for t in planned_body["plan"]["scheduled_tasks"]
    )
