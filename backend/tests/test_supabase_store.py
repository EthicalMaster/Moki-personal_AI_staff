"""Mocked tests for SupabaseRunStore persistence, replay, approval atomicity, and ownership."""

from datetime import UTC, datetime
import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import _build_store, create_app
from app.storage.interfaces import ApprovalConflictError, RunNotFoundError
from app.storage.supabase import SupabaseRunStore
from tests.conftest import auth_headers


class FakeSupabaseBackend:
    """In-memory PostgREST + RPC simulator for testing SupabaseRunStore."""

    def __init__(self) -> None:
        self.runs: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content.decode("utf-8")) if request.content else {}

        if path == "/rest/v1/runs" and request.method == "POST":
            run_id = body["run_id"]
            row = {
                "run_id": run_id,
                "owner_id": body["owner_id"],
                "message": body["message"],
                "status": body["status"],
                "last_seq": body.get("last_seq", 0),
                "current_proposal_id": None,
                "approved_proposal_id": None,
                "approval_decision": None,
                "approval_claimed_at": None,
                "approval_claim_generation": 0,
                "created_at": body["created_at"],
                "updated_at": body["updated_at"],
            }
            self.runs[run_id] = row
            self.events[run_id] = []
            return httpx.Response(201, json=[row])

        if path == "/rest/v1/runs" and request.method == "GET":
            run_id = request.url.params["run_id"].removeprefix("eq.")
            row = self.runs.get(run_id)
            return httpx.Response(200, json=[row] if row else [])

        if path == "/rest/v1/runs" and request.method == "PATCH":
            run_id = request.url.params["run_id"].removeprefix("eq.")
            row = self.runs.get(run_id)
            if row is None:
                return httpx.Response(200, json=[])
            row["status"] = body["status"]
            row["updated_at"] = body["updated_at"]
            return httpx.Response(200, json=[row])

        if path == "/rest/v1/run_events" and request.method == "GET":
            run_id = request.url.params["run_id"].removeprefix("eq.")
            after_seq = int(request.url.params["seq"].removeprefix("gt."))
            rows = [e for e in self.events.get(run_id, []) if e["seq"] > after_seq]
            return httpx.Response(200, json=rows)

        if path == "/rest/v1/rpc/append_run_event" and request.method == "POST":
            run_id = body["p_run_id"]
            event_type = body["p_event_type"]
            event_data = dict(body.get("p_data") or {})
            expected_gen = body.get("p_approval_claim_generation")
            row = self.runs.get(run_id)
            if row is None:
                return httpx.Response(
                    404, json={"code": "P0002", "message": f"NOT_FOUND: Run {run_id} not found."}
                )
            if row["status"] in ("completed", "failed", "cancelled"):
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Run {run_id} is already in terminal status."},
                )
            if expected_gen is not None and row["approval_claim_generation"] != expected_gen:
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Stale approval claim generation {expected_gen}."},
                )
            if row["approval_decision"] is not None and expected_gen is None:
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Approval claim generation is required for {run_id}."},
                )
            raw_proposal_id = event_data.get("proposal_id")
            proposal_id = raw_proposal_id.strip() if isinstance(raw_proposal_id, str) else ""
            if event_type == "proposal_ready" and not proposal_id:
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": "CONFLICT: proposal_ready requires a non-empty proposal_id."},
                )
            if event_type in ("plan_saved", "run_failed"):
                if row["approval_decision"] is not None:
                    if not proposal_id:
                        return httpx.Response(
                            409,
                            json={"code": "P0001", "message": "CONFLICT: Terminal event requires proposal_id."},
                        )
                    if row["approved_proposal_id"] != proposal_id:
                        return httpx.Response(
                            409,
                            json={"code": "P0001", "message": "CONFLICT: Proposal mismatch."},
                        )
                if proposal_id and any(
                    e["type"] in ("plan_saved", "run_failed")
                    and e["data"].get("proposal_id") == proposal_id
                    for e in self.events[run_id]
                ):
                    return httpx.Response(
                        409,
                        json={"code": "P0001", "message": f"CONFLICT: Terminal event already recorded for {proposal_id}."},
                    )
            next_seq = row["last_seq"] + 1
            event = {
                "run_id": run_id,
                "seq": next_seq,
                "type": event_type,
                "data": event_data,
            }
            self.events[run_id].append(event)
            row["last_seq"] = next_seq
            row["updated_at"] = datetime.now(UTC).isoformat()
            if event_type == "proposal_ready":
                row["status"] = "awaiting_approval"
                if proposal_id:
                    row["current_proposal_id"] = proposal_id
                    row["approved_proposal_id"] = None
                    row["approval_decision"] = None
                    row["approval_claimed_at"] = None
            elif event_type in ("plan_saved", "final_response_ready"):
                row["status"] = "completed"
            elif event_type == "run_failed":
                row["status"] = "failed"
            elif event_type == "run_cancelled":
                row["status"] = "cancelled"
            return httpx.Response(200, json=[event])

        if path == "/rest/v1/rpc/record_run_approval" and request.method == "POST":
            run_id = body["p_run_id"]
            proposal_id = body["p_proposal_id"]
            decision = body["p_decision"]
            ttl_seconds = float(body.get("p_claim_ttl_seconds", 30.0))
            row = self.runs.get(run_id)
            if row is None:
                return httpx.Response(
                    404, json={"code": "P0002", "message": f"NOT_FOUND: Run {run_id} not found."}
                )
            now = datetime.now(UTC)
            if row["approval_decision"] is not None:
                if row["approved_proposal_id"] == proposal_id and row["approval_decision"] == decision:
                    claimed_raw = row.get("approval_claimed_at")
                    claimed_at = datetime.fromisoformat(claimed_raw) if claimed_raw else None
                    if row["status"] == "running" and (
                        claimed_at is None or (now - claimed_at).total_seconds() >= max(ttl_seconds, 0.0)
                    ):
                        row["approval_claimed_at"] = now.isoformat()
                        row["approval_claim_generation"] += 1
                        row["updated_at"] = now.isoformat()
                        return httpx.Response(200, json=[{**row, "idempotent_replay": False}])
                    return httpx.Response(200, json=[{**row, "idempotent_replay": True}])
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Decision already recorded for {run_id}."},
                )
            if row["status"] != "awaiting_approval":
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Run {run_id} is not awaiting approval."},
                )
            if row["current_proposal_id"] != proposal_id:
                return httpx.Response(
                    409,
                    json={"code": "P0001", "message": f"CONFLICT: Proposal {proposal_id} mismatch."},
                )
            row["status"] = "running"
            row["approved_proposal_id"] = proposal_id
            row["approval_decision"] = decision
            row["approval_claimed_at"] = now.isoformat()
            row["approval_claim_generation"] += 1
            row["updated_at"] = now.isoformat()
            return httpx.Response(200, json=[{**row, "idempotent_replay": False}])

        return httpx.Response(404, json={"message": f"Unhandled route: {request.method} {path}"})


def _make_store(db: FakeSupabaseBackend) -> SupabaseRunStore:
    client = httpx.AsyncClient(transport=httpx.MockTransport(db.handler))
    return SupabaseRunStore(
        supabase_url="https://example.supabase.co",
        supabase_secret_key="test-secret-key",
        client=client,
    )


@pytest.mark.anyio
async def test_supabase_store_persists_ordered_events_and_replays_after_restart() -> None:
    db = FakeSupabaseBackend()
    store_before_restart = _make_store(db)

    run = await store_before_restart.create_run(owner_id="user-a", message="Move review")
    e1 = await store_before_restart.append_event(run.run_id, "change_understood", {"summary": "Parsed"})
    e2 = await store_before_restart.append_event(run.run_id, "conflict_found", {"reason": "Overlap"})
    e3 = await store_before_restart.append_event(
        run.run_id, "proposal_ready", {"proposal_id": "prop-01", "synthetic": True}
    )
    assert [e1.seq, e2.seq, e3.seq] == [1, 2, 3]

    # Simulate server restart with a brand-new SupabaseRunStore instance.
    store_after_restart = _make_store(db)
    record, missed, subscriber = await store_after_restart.subscribe(run.run_id, after_seq=1)
    assert record.run_id == run.run_id
    assert [e.seq for e in missed] == [2, 3]
    assert [e.type for e in missed] == ["conflict_found", "proposal_ready"]
    await store_after_restart.unsubscribe(run.run_id, subscriber)

    # Verify orchestration events including final_response_ready persist and complete run.
    orch_run = await store_after_restart.create_run(owner_id="user-a", message="Research AI")
    await store_after_restart.append_event(orch_run.run_id, "request_understood", {"summary": "Got it"})
    await store_after_restart.append_event(orch_run.run_id, "final_response_ready", {"answer": "Done"})
    completed_orch = await store_after_restart.get_run(orch_run.run_id)
    assert completed_orch is not None
    assert completed_orch.status == "completed"


@pytest.mark.anyio
async def test_supabase_store_approval_idempotency_and_conflicts() -> None:
    db = FakeSupabaseBackend()
    store = _make_store(db)

    with pytest.raises(RunNotFoundError):
        await store.record_approval("run-missing", proposal_id="prop-01", decision="approve")

    run = await store.create_run(owner_id="user-a", message="Move review")
    await store.append_event(run.run_id, "proposal_ready", {"proposal_id": "prop-01"})
    awaiting = await store.get_run(run.run_id)
    assert awaiting is not None
    assert awaiting.status == "awaiting_approval"

    updated, replay_1 = await store.record_approval(
        run.run_id, proposal_id="prop-01", decision="approve"
    )
    assert replay_1 is False
    assert updated.status == "running"

    replayed, replay_2 = await store.record_approval(
        run.run_id, proposal_id="prop-01", decision="approve"
    )
    assert replay_2 is True
    assert replayed.approved_proposal_id == "prop-01"

    with pytest.raises(ApprovalConflictError):
        await store.record_approval(run.run_id, proposal_id="prop-01", decision="reject")


def test_supabase_store_end_to_end_ownership_and_replay(test_settings: Settings) -> None:
    db = FakeSupabaseBackend()
    store = _make_store(db)
    app = create_app(settings=test_settings, store=store)

    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Move my review to Thursday at 10 AM"},
            headers=auth_headers("owner-alice"),
        )
        assert create_resp.status_code == 201
        run_id = create_resp.json()["run_id"]

        forbidden = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": "prop-01", "decision": "approve"},
            headers=auth_headers("intruder-bob"),
        )
        assert forbidden.status_code == 403

        approved = client.post(
            f"/runs/{run_id}/approval",
            json={"proposal_id": "prop-01", "decision": "approve"},
            headers=auth_headers("owner-alice"),
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "completed"


def test_build_store_requires_supabase_credentials() -> None:
    missing = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
    )
    with pytest.raises(ValueError, match="SUPABASE_URL"):
        _build_store(missing)

    configured = Settings(
        _env_file=None,
        app_env="production",
        storage_backend="supabase",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="secret-key",
    )
    assert isinstance(_build_store(configured), SupabaseRunStore)

    local_supabase = Settings(
        _env_file=None,
        app_env="local",
        storage_backend="supabase",
        allow_local_dev_auth=True,
        supabase_url="https://example.supabase.co",
        supabase_secret_key="secret-key",
    )
    app = create_app(settings=local_supabase)
    assert isinstance(app.state.store, SupabaseRunStore)


def test_supabase_url_normalization_and_validation() -> None:
    for url in (
        "https://example.supabase.co",
        "https://example.supabase.co/",
        "https://example.supabase.co/rest/v1",
        "https://example.supabase.co/rest/v1/",
        "https://example.supabase.co/rest/v1/runs",
    ):
        store = SupabaseRunStore(supabase_url=url, supabase_secret_key="secret-key")
        assert store._rest_url == "https://example.supabase.co/rest/v1"

    for bad_url in ("", "not-a-url", "https://example.supabase.co/custom/path"):
        with pytest.raises(ValueError):
            SupabaseRunStore(supabase_url=bad_url, supabase_secret_key="secret-key")
