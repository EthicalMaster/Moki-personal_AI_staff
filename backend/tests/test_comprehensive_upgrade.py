"""Comprehensive integration and regression tests for Moki's upgraded subsystems."""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.agents.sage import SageAgent
from app.config import Settings
from app.main import create_app
from app.orchestration.context_engine import MokiContextEngine, resolve_task_references
from app.orchestration.moki_runner import MokiRunRunner
from app.services.ai_provider import AIProviderService
from app.services.gmail_service import (
    GMAIL_READONLY_SCOPE,
    GmailNoticeService,
    _extract_body_from_payload,
)
from app.services.org_mail import extract_schedule_items_from_org_sources
from app.services.progression import ProgressionService
from app.services.reliability import classify_error, run_with_bounded_retry
from app.storage.memory import InMemoryRunStore
from app.storage.progression import InMemoryProgressionStore
from app.storage.tasks import InMemoryTaskRepository
from tests.conftest import auth_headers


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def test_task_full_edit_duplicate_prevention_and_history(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    uid = "pip-task-user"
    with TestClient(app) as client:
        start_iso = (datetime.now(UTC) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
        end_iso = (datetime.now(UTC) + timedelta(days=1)).replace(hour=11, minute=0, second=0, microsecond=0).isoformat()

        created = client.post(
            "/tasks",
            json={
                "title": "Compiler Design Lab",
                "priority": "low",
                "start": start_iso,
                "end": end_iso,
                "duration_minutes": 60,
            },
            headers=auth_headers(uid),
        )
        assert created.status_code == 201
        task = created.json()["task"]
        task_id = task["id"]
        assert task["priority"] == "P2"

        # Duplicate pending task with identical title/day rejected with 409
        dup = client.post(
            "/tasks",
            json={"title": "  compiler   design lab ", "start": start_iso, "end": end_iso},
            headers=auth_headers(uid),
        )
        assert dup.status_code == 409

        # Invalid time range rejected cleanly with 422
        bad = client.patch(
            f"/tasks/{task_id}",
            json={"start": end_iso, "end": start_iso},
            headers=auth_headers(uid),
        )
        assert bad.status_code == 422

        # Valid edit updates priority, note, duration, sets manual_edited + appends change_history
        patched = client.patch(
            f"/tasks/{task_id}",
            json={
                "title": "Compiler Design Lab v2",
                "priority": "high",
                "note": "Focus on LL(1) parser",
                "duration_minutes": 90,
            },
            headers=auth_headers(uid),
        )
        assert patched.status_code == 200
        updated = patched.json()["task"]
        assert updated["title"] == "Compiler Design Lab v2"
        assert updated["priority"] == "P0"
        assert updated["note"] == "Focus on LL(1) parser"
        assert updated["manual_edited"] is True
        assert len(updated["change_history"]) >= 2

        # Complete then reopen works and preserves Experience memory
        done_resp = client.patch(f"/tasks/{task_id}", json={"status": "completed"}, headers=auth_headers(uid))
        assert done_resp.status_code == 200
        assert done_resp.json()["task"]["status"] == "completed"

        reopen_resp = client.patch(f"/tasks/{task_id}", json={"status": "pending"}, headers=auth_headers(uid))
        assert reopen_resp.status_code == 200
        assert reopen_resp.json()["task"]["status"] == "pending"

        exp_resp = client.post(
            "/memories",
            json={
                "category": "Goals",
                "memory_category": "experience",
                "title": "Compiler Design Lab outcome",
                "text": "Finished LL(1) parser setup cleanly before sprint review.",
                "source_type": "task_outcome",
                "confidence": "confirmed",
            },
            headers=auth_headers(uid),
        )
        assert exp_resp.status_code == 201
        ws = client.get("/workspace/state", headers=auth_headers(uid)).json()
        assert any(m.get("memory_category") == "experience" for m in ws["memories"])


def test_pip_natural_language_edit_duplicate_list_and_ambiguity() -> None:
    class ScriptedExtractor:
        def __init__(self) -> None:
            self.next_payload: dict[str, Any] = {}

        def extract(self, message: str, **kwargs: Any) -> dict[str, Any]:
            return dict(self.next_payload)

    async def _run() -> None:
        store = InMemoryRunStore()
        repo = InMemoryTaskRepository()
        extractor = ScriptedExtractor()
        runner = MokiRunRunner(store=store, extractor=extractor, task_repository=repo, enable_orchestration=False)
        uid = "nl-pip-user"

        await repo.add_for_user(
            uid,
            {"id": "t-1", "title": "Math Project Report", "priority": "P2", "task_type": "flexible", "status": "pending", "duration_minutes": 60},
        )
        await repo.add_for_user(
            uid,
            {"id": "t-2", "title": "Physics Lab Report", "priority": "P2", "task_type": "flexible", "status": "pending", "duration_minutes": 45},
        )

        # Ambiguous match triggers clarification instead of silently editing one
        extractor.next_payload = {"action": "edit", "target_title": "Report", "priority": "P0"}
        res_ambig = await runner._execute_pip_for_orchestration("r1", uid, "Change priority of my report to high", {})
        assert res_ambig.needs_clarification is True
        assert "Math Project Report" in res_ambig.content and "Physics Lab Report" in res_ambig.content

        # Exact edit updates task and appends history
        extractor.next_payload = {"action": "edit", "target_title": "Math Project Report", "priority": "P0"}
        res_edit = await runner._execute_pip_for_orchestration("r2", uid, "Change priority of Math Project Report to high", {})
        assert not res_edit.needs_clarification
        assert res_edit.scheduling["task"]["priority"] == "P0"

        # List incomplete tasks
        extractor.next_payload = {"action": "list"}
        res_list = await runner._execute_pip_for_orchestration("r3", uid, "Show me what I still haven't completed", {})
        assert "Math Project Report" in res_list.content
        assert "Physics Lab Report" in res_list.content

        # Duplicate add detected safely
        extractor.next_payload = {
            "action": "add",
            "title": "Math Project Report",
            "duration_minutes": 60,
            "deadline": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
            "task_type": "flexible",
        }
        res_dup = await runner._execute_pip_for_orchestration("r4", uid, "Add Math Project Report", {})
        assert res_dup.needs_clarification is True
        assert "already have an active task" in res_dup.content.lower()

    asyncio.run(_run())


def test_gmail_oauth_status_sync_and_sunny_pip_collaboration_manual_protection(
    test_settings: Settings,
) -> None:
    # 1) Unconfigured Gmail OAuth reports honestly (never fakes connection)
    app = create_app(settings=test_settings)
    uid = "gmail-collab-user"
    with TestClient(app) as client:
        st = client.get("/sunny/gmail/status", headers=auth_headers(uid))
        assert st.status_code == 200
        body = st.json()
        assert body["oauth_configured"] is False
        assert body["gmail_oauth_connected"] is False
        assert body["sign_in_grants_gmail"] is False
        assert "GOOGLE_OAUTH_CLIENT_ID" in body["missing_config"]

    # 2) Mocked Gmail OAuth + History API incremental sync + Sunny/Pip 14d plan + manual_edited protection
    tomorrow = (datetime.now().astimezone().date() + timedelta(days=2))
    start_dt = datetime.combine(tomorrow, datetime.min.time(), tzinfo=UTC).replace(hour=14)
    end_dt = start_dt + timedelta(hours=1)

    def gmail_http_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            return httpx.Response(
                200,
                json={
                    "access_token": "gmail-access-tok",
                    "refresh_token": "gmail-refresh-tok",
                    "scope": GMAIL_READONLY_SCOPE,
                    "expires_in": 3600,
                },
            )
        if url.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "student@iitm.ac.in", "historyId": "900"})
        if "/messages?" in url:
            return httpx.Response(200, json={"messages": [{"id": "msg-exam-1", "threadId": "thr-1"}]})
        if "/history?" in url:
            return httpx.Response(
                200,
                json={
                    "historyId": "955",
                    "history": [{"messagesAdded": [{"message": {"id": "msg-cancel-2"}}]}],
                },
            )
        if "/messages/msg-exam-1" in url:
            return httpx.Response(
                200,
                json={
                    "id": "msg-exam-1",
                    "threadId": "thr-1",
                    "historyId": "901",
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "Registrar <registrar@iitm.ac.in>"},
                            {"name": "Subject", "value": "CS201 Quiz Scheduled"},
                        ],
                        "body": {"data": _b64url("CS201 Quiz is scheduled for this Friday 14:00-15:00.")},
                    },
                },
            )
        if "/messages/msg-cancel-2" in url:
            return httpx.Response(
                200,
                json={
                    "id": "msg-cancel-2",
                    "threadId": "thr-2",
                    "historyId": "955",
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "Faculty <prof@iitm.ac.in>"},
                            {"name": "Subject", "value": "Algorithms Seminar Cancelled"},
                        ],
                        "body": {"data": _b64url("Notice: Algorithms Seminar this week is cancelled.")},
                    },
                },
            )
        return httpx.Response(404)

    def ai_handler(request: httpx.Request) -> httpx.Response:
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
                                            "title": "CS201 Quiz",
                                            "start": start_dt.isoformat(),
                                            "end": end_dt.isoformat(),
                                            "deadline": None,
                                            "duration_minutes": 60,
                                            "priority": "P1",
                                            "change_kind": "new",
                                            "source_subject": "CS201 Quiz Scheduled",
                                            "source_message_id": "msg-exam-1",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    app2 = create_app(
        settings=test_settings.model_copy(
            update={
                "groq_api_key": SecretStr("groq-test"),
                "google_oauth_client_id": "gclient",
                "google_oauth_client_secret": SecretStr("gsecret"),
                "google_gmail_redirect_uri": "http://localhost:8000/sunny/gmail/oauth/callback",
            }
        )
    )
    app2.state.gmail_service = GmailNoticeService(
        client_id="gclient",
        client_secret="gsecret",
        redirect_uri="http://localhost:8000/sunny/gmail/oauth/callback",
        transport=httpx.MockTransport(gmail_http_handler),
    )
    ai_svc = AIProviderService(groq_api_key="groq-test", transport=httpx.MockTransport(ai_handler))
    app2.state.ai_provider = ai_svc
    app2.state.sunny_runner._ai_provider = ai_svc

    with TestClient(app2) as client:
        # Connect verified student email + authorize readonly Gmail OAuth
        conn = client.post("/sunny/org-email/connect", json={"email": "student@iitm.ac.in"}, headers=auth_headers(uid))
        assert conn.status_code == 200

        # Manually add an edited "Algorithms Seminar" task so we verify cancellation flags it instead of deleting
        t_manual = client.post(
            "/tasks",
            json={
                "title": "Algorithms Seminar",
                "start": start_dt.isoformat(),
                "end": end_dt.isoformat(),
            },
            headers=auth_headers(uid),
        ).json()["task"]
        client.patch(f"/tasks/{t_manual['id']}", json={"note": "User manual edit"}, headers=auth_headers(uid))

        auth_start = client.get("/sunny/gmail/oauth/start", headers=auth_headers(uid))
        assert auth_start.status_code == 200
        assert "gmail.readonly" in auth_start.json()["authorization_url"]
        state_tok = auth_start.json()["state"]

        cb = client.get("/sunny/gmail/oauth/callback", params={"code": "ok-code", "state": state_tok})
        assert cb.status_code == 200
        assert cb.json()["connected"] is True

        # Initial sync fetches msg-exam-1 + stores historyId=900
        sync1 = client.post("/sunny/gmail/sync", headers=auth_headers(uid))
        assert sync1.status_code == 200
        s1_data = sync1.json()
        assert s1_data["sync_mode"] == "query"
        assert s1_data["last_history_id"] == "901"
        prop1 = s1_data["proposal"]
        assert prop1["requires_approval"] is True
        assert prop1["plan"]["pip_audit"]["collaborators"] == ["sunny", "pip"]

        # Approve proposal 1
        app_resp = client.post(
            f"/sunny/weekly-plan/{prop1['proposal_id']}/approval",
            json={"decision": "approve"},
            headers=auth_headers(uid),
        )
        assert app_resp.status_code == 200

        # Incremental sync uses startHistoryId -> sees msg-cancel-2
        sync2 = client.post("/sunny/gmail/sync", headers=auth_headers(uid))
        assert sync2.status_code == 200
        s2_data = sync2.json()
        assert s2_data["sync_mode"] == "history_incremental"
        assert s2_data["last_history_id"] == "955"
        prop2 = s2_data["proposal"]
        flagged = prop2["plan"]["flagged_tasks"]
        assert len(flagged) >= 1
        assert flagged[0]["task_id"] == t_manual["id"]

        # Approve flagging -> manual task is flagged for review, NOT deleted!
        client.post(
            f"/sunny/weekly-plan/{prop2['proposal_id']}/approval",
            json={"decision": "approve"},
            headers=auth_headers(uid),
        )
        ws_after = client.get("/workspace/state", headers=auth_headers(uid)).json()
        sem = next(t for t in ws_after["tasks"] if t["id"] == t_manual["id"])
        assert "cancelled" in (sem.get("needs_review_reason") or "").lower()


def test_context_engine_reliability_and_headers(test_settings: Settings) -> None:
    tasks = [
        {"id": "t1", "title": "Linear Algebra Quiz", "start": "2026-12-08T10:00:00+05:30"},
        {"id": "t2", "title": "Team Standup", "start": "2026-12-08T15:00:00+05:30"},
    ]
    res = resolve_task_references(
        raw_message="Actually shift it to Friday at the same time",
        pending_tasks=tasks,
        recent_conversation=[{"user_message": "Schedule Linear Algebra Quiz", "outcome": "Scheduled"}],
    )
    assert res["resolved_tasks"][0]["id"] == "t1"
    assert res["confidence"] == "high"

    # Permission-scoped memory filtering: Sage sees allowed Knowledge doc, not blocked doc
    memories = [
        {
            "id": "m1",
            "category": "Goals",
            "memory_category": "knowledge",
            "title": "Eigenvalues Guide",
            "text": "Eigenvectors preserve direction.",
            "agent_access": ["sage", "moki"],
            "confidence": "confirmed",
        },
        {
            "id": "m2",
            "category": "Preferences",
            "memory_category": "profile",
            "text": "Private HR salary note",
            "agent_access": ["moki"],
            "confidence": "confirmed",
        },
    ]
    sage_mems = MokiContextEngine.select_memories_for_agent(
        agent="sage",
        memories=memories,
        user_message="Explain eigenvalues",
    )
    assert [m["id"] for m in sage_mems] == ["m1"]

    # Bounded retry recovers transient failures and refuses retrying validation errors
    async def _retry_check() -> None:
        calls = 0

        async def _flaky() -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise httpx.ReadTimeout("timeout")
            return "recovered"

        out = await run_with_bounded_retry(_flaky, max_retries=2, base_delay_seconds=0.01)
        assert out == "recovered"
        assert calls == 2

        val_cls = classify_error(ValueError("bad input"))
        assert val_cls.retryable is False
        assert val_cls.category == "validation_error"

    asyncio.run(_retry_check())

    app = create_app(settings=test_settings)
    with TestClient(app) as client:
        r = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
        assert r.status_code == 200
        assert r.headers["X-Request-ID"] == "trace-abc-123"


def test_memory_centre_upload_edit_and_sage_knowledge_integration(test_settings: Settings) -> None:
    captured_prompts: list[str] = []

    def ai_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        captured_prompts.append(payload["messages"][1]["content"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "## Revision Plan\n- **Revise B-Trees (45 min)**: Practice insertion splits."
                        }
                    }
                ]
            },
        )

    app = create_app(settings=test_settings.model_copy(update={"groq_api_key": SecretStr("g-key")}))
    ai_svc = AIProviderService(groq_api_key="g-key", transport=httpx.MockTransport(ai_handler))
    app.state.ai_provider = ai_svc
    app.state.sage_agent = SageAgent(ai_provider=ai_svc)

    uid = "sage-memory-user"
    with TestClient(app) as client:
        # Upload knowledge material permitted for Sage
        up = client.post(
            "/memories/knowledge/upload",
            json={
                "title": "DBMS B-Tree Notes",
                "content": "A B-Tree of order m guarantees balanced search height O(log n).",
                "agent_access": ["moki", "sage"],
            },
            headers=auth_headers(uid),
        )
        assert up.status_code == 201
        mem = up.json()["memory"]
        assert mem["memory_category"] == "knowledge"
        assert mem["source_type"] == "uploaded_doc"

        # Edit memory confidence & text via PATCH
        edited = client.patch(
            f"/memories/{mem['id']}",
            json={"confidence": "inferred", "text": "B-Tree height stays O(log n)."},
            headers=auth_headers(uid),
        )
        assert edited.status_code == 200
        assert edited.json()["memory"]["confidence"] == "inferred"

        # Sage returns 403 while locked
        locked = client.post(
            "/agents/execute",
            json={"agent": "sage", "message": "Make a revision plan", "mode": "revision_plan"},
            headers=auth_headers(uid),
        )
        assert locked.status_code == 403

        # Unlock Sage via valid progression state and execute Sage revision_plan
        prog_store: InMemoryProgressionStore = app.state.progression_store
        asyncio.run(
            prog_store.save_progression(
                asyncio.run(prog_store.get_or_create_progression(uid)).model_copy(
                    update={"moki_coins": 600, "current_streak": 6}
                )
            )
        )
        assert client.post("/progression/unlock-sage", headers=auth_headers(uid)).status_code == 200

        sage_resp = client.post(
            "/agents/execute",
            json={
                "agent": "sage",
                "message": "Build a B-Tree revision plan",
                "mode": "revision_plan",
                "difficulty": "deep",
            },
            headers=auth_headers(uid),
        )
        assert sage_resp.status_code == 200
        sbody = sage_resp.json()
        assert len(sbody["referenced_docs"]) == 1
        assert sbody["referenced_docs"][0]["title"] == "DBMS B-Tree Notes"
        assert len(sbody["suggested_study_tasks"]) >= 1
        assert "DBMS B-Tree Notes" in captured_prompts[-1]


def test_focus_arena_concurrency_lock_weekly_challenge_and_ledger() -> None:
    async def _run() -> None:
        store = InMemoryProgressionStore()
        service = ProgressionService(store=store, min_completion_ratio=0.0)
        uid = "focus-lock-user"

        now = datetime.now(UTC)
        for idx in range(4):
            s = await service.start_focus_session(uid, target_minutes=30, now=now + timedelta(minutes=idx * 35))
            await service.complete_focus_session(uid, s.id, now=now + timedelta(minutes=idx * 35 + 31))

        # Concurrent claim_weekly_challenge: exactly 1 succeeds, 1 raises ValueError!
        results = await asyncio.gather(
            service.claim_weekly_challenge(uid, now=now + timedelta(hours=3)),
            service.claim_weekly_challenge(uid, now=now + timedelta(hours=3)),
            return_exceptions=True,
        )
        successes = [r for r in results if not isinstance(r, BaseException)]
        failures = [r for r in results if isinstance(r, ValueError)]
        assert len(successes) == 1
        assert len(failures) == 1

        full = await service.get_full_state(uid, now=now + timedelta(hours=3))
        assert full["weekly_challenge"]["claimed_this_week"] is True
        assert len(full["milestones"]) == 5
        assert len(full["reward_history"]) >= 5

    asyncio.run(_run())


def test_gmail_html_only_body_extraction_strips_markup() -> None:
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {
                "mimeType": "text/html",
                "body": {
                    "data": _b64url(
                        "<html><head><style>.hide{display:none}</style></head>"
                        "<body><p>Dear Student,</p>"
                        "<p>ML Foundations Assignment 4 is due on <strong>12 Dec 2026</strong> &amp; Quiz 2 starts at 2:00 PM.</p>"
                        "<script>console.log('ignored')</script></body></html>"
                    )
                },
            }
        ],
    }
    text = _extract_body_from_payload(payload)
    assert "ML Foundations Assignment 4" in text
    assert "12 Dec 2026 & Quiz 2" in text
    assert "display:none" not in text
    assert "ignored" not in text


def test_org_mail_batches_messages_to_prevent_payload_overflow() -> None:
    calls: list[dict[str, Any]] = []

    class BatchRecordingAI:
        def is_configured(self) -> bool:
            return True

        async def generate_text(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            temperature: float = 0.1,
        ) -> Any:
            payload = json.loads(user_prompt)
            calls.append(payload)
            batch_msgs = payload["approved_org_messages"]
            first = batch_msgs[0]
            return type(
                "AIRes",
                (),
                {
                    "text": json.dumps(
                        {
                            "items": [
                                {
                                    "title": f"Deadline from {first['message_id']}",
                                    "start": None,
                                    "end": None,
                                    "deadline": (datetime.now(UTC) + timedelta(days=3)).isoformat(),
                                    "duration_minutes": 60,
                                    "priority": "P1",
                                    "change_kind": "new",
                                    "source_subject": first["subject"],
                                    "source_message_id": first["message_id"],
                                }
                            ]
                        }
                    )
                },
            )()

    async def _run() -> None:
        long_body = "Notice details " + ("X" * 2000)
        messages = [
            {
                "message_id": f"m-{idx}",
                "sender": "notices@iitm.ac.in",
                "subject": f"Course Notice {idx}",
                "body": long_body,
                "received_at": "Mon, 07 Dec 2026 10:00:00 +0530",
            }
            for idx in range(12)
        ]
        extracted, filtered_count = await extract_schedule_items_from_org_sources(
            messages=messages,
            ics_or_notice_text="",
            connected_email="student@ds.study.iitm.ac.in",
            existing_tasks=[],
            ai_provider=BatchRecordingAI(),  # type: ignore[arg-type]
        )
        assert filtered_count == 0
        # 12 messages chunked in batches of 5 -> 3 AI calls (5, 5, 2)
        assert len(calls) == 3
        assert [len(c["approved_org_messages"]) for c in calls] == [5, 5, 2]
        assert all(
            len(msg["body"]) <= 900
            for call in calls
            for msg in call["approved_org_messages"]
        )
        assert len(extracted) == 3

    asyncio.run(_run())
