"""Tests for POST /runs/{run_id}/approval, idempotency, security, and Stage 2 SSE."""

import json

from fastapi.testclient import TestClient

from app.api.runner import RunRunner
from app.config import Settings
from app.main import create_app
from app.storage.memory import InMemoryRunStore
from tests.conftest import auth_headers


def _read_sse_events(
    client: TestClient,
    url: str,
    *,
    headers: dict[str, str],
    limit: int | None = None,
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
                    if limit is not None and len(events) >= limit:
                        break
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            current[field] = value.lstrip(" ")
    return events


def _create_run_awaiting_approval(client: TestClient, user_id: str = "user-a") -> tuple[str, str]:
    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers(user_id),
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["run_id"]

    events = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers=auth_headers(user_id),
        limit=3,
    )
    assert [e["event"] for e in events] == [
        "change_understood",
        "conflict_found",
        "proposal_ready",
    ]
    proposal_payload = events[2]["payload"]
    assert isinstance(proposal_payload, dict)
    proposal_id = proposal_payload["data"]["proposal_id"]
    return run_id, proposal_id


def test_approve_proposal_success_and_sse_delivery(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client)

    resp = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "run_id": run_id,
        "proposal_id": proposal_id,
        "decision": "approve",
        "status": "completed",
        "idempotent_replay": False,
    }

    # Replay from seq=3 should yield plan_saved at seq=4 and close cleanly.
    final_events = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers={**auth_headers("user-a"), "Last-Event-ID": "3"},
    )
    assert len(final_events) == 1
    assert final_events[0]["id"] == "4"
    assert final_events[0]["event"] == "plan_saved"
    payload = final_events[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["data"]["synthetic"] is True
    assert payload["data"]["proposal_id"] == proposal_id


def test_reject_proposal_success_and_sse_delivery(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client)

    resp = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "reject"},
        headers=auth_headers("user-a"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "run_id": run_id,
        "proposal_id": proposal_id,
        "decision": "reject",
        "status": "failed",
        "idempotent_replay": False,
    }

    final_events = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers={**auth_headers("user-a"), "Last-Event-ID": "3"},
    )
    assert len(final_events) == 1
    assert final_events[0]["id"] == "4"
    assert final_events[0]["event"] == "run_failed"
    payload = final_events[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["data"]["synthetic"] is True
    assert payload["data"]["decision"] == "reject"
    assert payload["data"]["proposal_id"] == proposal_id


def test_repeated_identical_approval_is_idempotent(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client)

    first = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert first.status_code == 200
    assert first.json()["idempotent_replay"] is False

    second = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert second.status_code == 200
    assert second.json() == {
        "run_id": run_id,
        "proposal_id": proposal_id,
        "decision": "approve",
        "status": "completed",
        "idempotent_replay": True,
    }

    # Ensure plan_saved was emitted only once (4 total events).
    all_events = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers=auth_headers("user-a"),
    )
    assert [e["event"] for e in all_events] == [
        "change_understood",
        "conflict_found",
        "proposal_ready",
        "plan_saved",
    ]


def test_conflicting_repeated_decisions_return_409(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client)

    approved = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert approved.status_code == 200

    conflicting = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "reject"},
        headers=auth_headers("user-a"),
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "conflict"


def test_wrong_proposal_id_returns_409(client: TestClient) -> None:
    run_id, _ = _create_run_awaiting_approval(client)

    resp = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": "prop-wrong", "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


def test_approval_missing_run_returns_404(client: TestClient) -> None:
    resp = client.post(
        "/runs/run-does-not-exist/approval",
        json={"proposal_id": "prop-01", "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_approval_requires_auth_and_owner_isolation(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client, user_id="owner-alice")

    unauthenticated = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
    )
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "unauthorized"

    other_user = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "approve"},
        headers=auth_headers("intruder-bob"),
    )
    assert other_user.status_code == 403
    assert other_user.json()["error"]["code"] == "forbidden"


def test_approval_rejects_invalid_run_state(test_settings: Settings) -> None:
    store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)

    class QueuedOnlyRunner:
        async def start(self, run_id: str, message: str) -> None:
            return None

        async def handle_approval(self, run_id: str, *, proposal_id: str, decision: str) -> None:
            return None

        async def shutdown(self) -> None:
            return None

    runner: RunRunner = QueuedOnlyRunner()
    app = create_app(settings=test_settings, store=store, runner=runner)
    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Move my review"},
            headers=auth_headers("user-a"),
        )
        run_id = create_resp.json()["run_id"]

        resp = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": "prop-01", "decision": "approve"},
            headers=auth_headers("user-a"),
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "conflict"


def test_approval_validates_payload(client: TestClient) -> None:
    run_id, proposal_id = _create_run_awaiting_approval(client)

    blank_proposal = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": "   ", "decision": "approve"},
        headers=auth_headers("user-a"),
    )
    assert blank_proposal.status_code == 422
    assert blank_proposal.json()["error"]["code"] == "validation_error"

    bad_decision = client.post(
        f"/runs/{run_id}/approval",
        json={"proposal_id": proposal_id, "decision": "maybe"},
        headers=auth_headers("user-a"),
    )
    assert bad_decision.status_code == 422
    assert bad_decision.json()["error"]["code"] == "validation_error"


def test_concurrent_duplicate_approvals_claim_once(test_settings: Settings) -> None:
    import asyncio

    async def _run() -> None:
        store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
        run = await store.create_run(owner_id="user-a", message="Move review")
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
        await store.update_run_status(run.run_id, "awaiting_approval")

        results = await asyncio.gather(
            store.record_approval(run.run_id, proposal_id="prop-01", decision="approve"),
            store.record_approval(run.run_id, proposal_id="prop-01", decision="approve"),
        )
        replays = [is_replay for _, is_replay in results]
        assert sorted(replays) == [False, True]

    asyncio.run(_run())


def test_recovery_after_simulated_interruption_completes_once(test_settings: Settings) -> None:
    import asyncio
    from datetime import UTC, datetime, timedelta
    from app.api.runner import SyntheticDemoRunner

    store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
    runner = SyntheticDemoRunner(store=store)
    app = create_app(settings=test_settings, store=store, runner=runner)

    async def _simulate_interrupted_claim() -> str:
        run = await store.create_run(owner_id="user-a", message="Move review")
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
        await store.update_run_status(run.run_id, "awaiting_approval")
        await store.record_approval(run.run_id, proposal_id="prop-01", decision="approve")
        # Simulate stale claim left behind by a crashed worker before handle_approval ran.
        store._runs[run.run_id] = store._runs[run.run_id].model_copy(
            update={"approval_claimed_at": datetime.now(UTC) - timedelta(seconds=60)}
        )
        return run.run_id

    run_id = asyncio.run(_simulate_interrupted_claim())

    with TestClient(app) as client:
        recovered = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": "prop-01", "decision": "approve"},
            headers=auth_headers("user-a"),
        )
        assert recovered.status_code == 200
        assert recovered.json()["status"] == "completed"
        assert recovered.json()["idempotent_replay"] is False

        # Subsequent retry is idempotent and does not duplicate plan_saved.
        again = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": "prop-01", "decision": "approve"},
            headers=auth_headers("user-a"),
        )
        assert again.status_code == 200
        assert again.json()["idempotent_replay"] is True

        events = _read_sse_events(client, f"/runs/{run_id}/events", headers=auth_headers("user-a"))
        assert [e["event"] for e in events] == ["proposal_ready", "plan_saved"]


def test_runner_does_not_duplicate_terminal_events(test_settings: Settings) -> None:
    import asyncio
    from app.api.runner import SyntheticDemoRunner

    async def _run() -> None:
        store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
        runner = SyntheticDemoRunner(store=store)
        run = await store.create_run(owner_id="user-a", message="Move review")
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
        await store.update_run_status(run.run_id, "awaiting_approval")

        await runner.handle_approval(run.run_id, proposal_id="prop-01", decision="approve")
        await runner.handle_approval(run.run_id, proposal_id="prop-01", decision="approve")

        events = await store.list_events(run.run_id)
        assert [e.type for e in events] == ["proposal_ready", "plan_saved"]

    asyncio.run(_run())


def test_stale_worker_cannot_write_after_newer_claim(test_settings: Settings) -> None:
    import asyncio
    from datetime import UTC, datetime, timedelta
    from app.storage.interfaces import ApprovalConflictError

    async def _run() -> None:
        store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
        run = await store.create_run(owner_id="user-a", message="Move review")
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
        await store.update_run_status(run.run_id, "awaiting_approval")

        first, replay_1 = await store.record_approval(
            run.run_id, proposal_id="prop-01", decision="approve"
        )
        assert replay_1 is False
        assert first.approval_claim_generation == 1

        # Simulate stale lease and reclaim by a newer worker.
        store._runs[run.run_id] = store._runs[run.run_id].model_copy(
            update={"approval_claimed_at": datetime.now(UTC) - timedelta(seconds=60)}
        )
        second, replay_2 = await store.record_approval(
            run.run_id, proposal_id="prop-01", decision="approve"
        )
        assert replay_2 is False
        assert second.approval_claim_generation == 2

        # Old worker (generation 1) and unfenced (None) writes are both rejected.
        try:
            await store.append_event(
                run.run_id,
                "plan_saved",
                {"proposal_id": "prop-01"},
                approval_claim_generation=None,
            )
            raise AssertionError("Expected ApprovalConflictError for missing generation")
        except ApprovalConflictError:
            pass

        try:
            await store.append_event(
                run.run_id,
                "plan_saved",
                {"proposal_id": "prop-01"},
                approval_claim_generation=first.approval_claim_generation,
            )
            raise AssertionError("Expected ApprovalConflictError for stale generation")
        except ApprovalConflictError:
            pass

        try:
            await store.update_run_status(
                run.run_id,
                "completed",
                approval_claim_generation=first.approval_claim_generation,
            )
            raise AssertionError("Expected ApprovalConflictError for stale generation")
        except ApprovalConflictError:
            pass

        # Newer worker (generation 2) succeeds and atomically finalizes status.
        await store.append_event(
            run.run_id,
            "plan_saved",
            {"proposal_id": "prop-01"},
            approval_claim_generation=second.approval_claim_generation,
        )
        final_run = await store.get_run(run.run_id)
        assert final_run is not None
        assert final_run.status == "completed"

    asyncio.run(_run())


def test_previous_proposal_terminal_event_does_not_block_new_proposal(test_settings: Settings) -> None:
    import asyncio

    async def _run() -> None:
        store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
        run = await store.create_run(owner_id="user-a", message="Move review")
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})

        # Supersede prop-01 with a new proposal_ready (prop-02) while run is still non-terminal.
        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-02"})
        awaiting = await store.get_run(run.run_id)
        assert awaiting is not None
        assert awaiting.status == "awaiting_approval"
        assert awaiting.current_proposal_id == "prop-02"

        claimed, replay = await store.record_approval(
            run.run_id, proposal_id="prop-02", decision="approve"
        )
        assert replay is False
        await store.append_event(
            run.run_id,
            "plan_saved",
            {"proposal_id": "prop-02"},
            approval_claim_generation=claimed.approval_claim_generation,
        )
        final_run = await store.get_run(run.run_id)
        assert final_run is not None
        assert final_run.status == "completed"

    asyncio.run(_run())


def test_state_integrity_and_fencing_edge_cases(test_settings: Settings) -> None:
    import asyncio
    from app.storage.interfaces import ApprovalConflictError

    async def _run() -> None:
        store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)
        run = await store.create_run(owner_id="user-a", message="Move review")

        # 1. proposal_ready requires non-empty proposal_id.
        try:
            await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "   "})
            raise AssertionError("Expected ApprovalConflictError for blank proposal_id")
        except ApprovalConflictError:
            pass

        await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
        claimed, _ = await store.record_approval(
            run.run_id, proposal_id="prop-01", decision="approve"
        )

        # 2. Missing generation is rejected for ALL subsequent writes (including proposal_ready).
        for evt_type, evt_data in (
            ("change_understood", {"summary": "late"}),
            ("proposal_ready", {"proposal_id": "prop-02"}),
            ("plan_saved", {"proposal_id": "prop-01"}),
        ):
            try:
                await store.append_event(run.run_id, evt_type, evt_data, approval_claim_generation=None)
                raise AssertionError(f"Expected ApprovalConflictError for unfenced {evt_type}")
            except ApprovalConflictError:
                pass

        # 3. Missing or mismatched proposal_id on terminal event is rejected.
        for bad_data in ({}, {"proposal_id": "prop-wrong"}):
            try:
                await store.append_event(
                    run.run_id,
                    "plan_saved",
                    bad_data,
                    approval_claim_generation=claimed.approval_claim_generation,
                )
                raise AssertionError("Expected ApprovalConflictError for invalid terminal proposal_id")
            except ApprovalConflictError:
                pass

        # 4. Valid fenced terminal event completes the run; further writes are rejected.
        await store.append_event(
            run.run_id,
            "plan_saved",
            {"proposal_id": "prop-01"},
            approval_claim_generation=claimed.approval_claim_generation,
        )
        try:
            await store.append_event(
                run.run_id,
                "change_understood",
                {"summary": "after terminal"},
                approval_claim_generation=claimed.approval_claim_generation,
            )
            raise AssertionError("Expected ApprovalConflictError after terminal status")
        except ApprovalConflictError:
            pass

        try:
            await store.update_run_status(
                run.run_id,
                "running",
                approval_claim_generation=claimed.approval_claim_generation,
            )
            raise AssertionError("Expected ApprovalConflictError on status update after terminal")
        except ApprovalConflictError:
            pass

    asyncio.run(_run())
