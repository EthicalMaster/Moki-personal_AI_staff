"""Tests for SSE headers, event ordering, Last-Event-ID replay, and buffering."""

import json

from fastapi.testclient import TestClient
import pytest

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
) -> tuple[dict[str, str], list[dict[str, object]]]:
    events: list[dict[str, object]] = []
    with client.stream("GET", url, headers=headers) as response:
        assert response.status_code == 200
        resp_headers = {k.lower(): v for k, v in response.headers.items()}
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
        return resp_headers, events


def test_sse_streams_ordered_synthetic_events_and_headers(client: TestClient) -> None:
    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    run_id = create_resp.json()["run_id"]

    headers, events = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers=auth_headers("user-a"),
        limit=3,
    )
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache"
    assert headers["x-accel-buffering"] == "no"

    assert [e["id"] for e in events] == ["1", "2", "3"]
    assert [e["event"] for e in events] == [
        "change_understood",
        "conflict_found",
        "proposal_ready",
    ]
    for idx, evt in enumerate(events, start=1):
        payload = evt["payload"]
        assert isinstance(payload, dict)
        assert payload["run_id"] == run_id
        assert payload["seq"] == idx
        assert payload["type"] == evt["event"]
        assert payload["data"]["synthetic"] is True


def test_sse_replays_missed_events_with_last_event_id(client: TestClient) -> None:
    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    run_id = create_resp.json()["run_id"]

    # Ensure initial events are produced.
    _, first_batch = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers=auth_headers("user-a"),
        limit=3,
    )
    assert len(first_batch) == 3

    # Reconnect claiming seq=1 was last received -> only seq 2 and 3 replay.
    _, replayed = _read_sse_events(
        client,
        f"/runs/{run_id}/events",
        headers={**auth_headers("user-a"), "Last-Event-ID": "1"},
        limit=2,
    )
    assert [e["id"] for e in replayed] == ["2", "3"]
    assert [e["event"] for e in replayed] == ["conflict_found", "proposal_ready"]


def test_sse_rejects_invalid_last_event_id_and_unknown_run(client: TestClient) -> None:
    unknown = client.get("/runs/run-missing/events", headers=auth_headers("user-a"))
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"

    create_resp = client.post(
        "/runs",
        json={"message": "Move my review to Thursday at 10 AM"},
        headers=auth_headers("user-a"),
    )
    run_id = create_resp.json()["run_id"]

    invalid = client.get(
        f"/runs/{run_id}/events",
        headers={**auth_headers("user-a"), "Last-Event-ID": "not-a-number"},
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "bad_request"


def test_sse_terminates_cleanly_on_failed_run(test_settings: Settings) -> None:
    store = InMemoryRunStore(max_buffer_size=test_settings.max_event_buffer_size)

    class FailingRunner:
        async def start(self, run_id: str, message: str) -> None:
            await store.update_run_status(run_id, "running")
            await store.append_event(
                run_id,
                "change_understood",
                {"synthetic": True, "summary": "Parsed input"},
            )
            await store.append_event(
                run_id,
                "run_failed",
                {"synthetic": True, "reason": "Simulated runner failure"},
            )
            await store.update_run_status(run_id, "failed")

        async def shutdown(self) -> None:
            return None

    runner: RunRunner = FailingRunner()
    app = create_app(settings=test_settings, store=store, runner=runner)
    with TestClient(app) as client:
        create_resp = client.post(
            "/runs",
            json={"message": "Move my review to Thursday at 10 AM"},
            headers=auth_headers("user-a"),
        )
        run_id = create_resp.json()["run_id"]

        # Read without a limit: stream must close naturally at terminal state.
        _, events = _read_sse_events(
            client,
            f"/runs/{run_id}/events",
            headers=auth_headers("user-a"),
        )
        assert [e["event"] for e in events] == ["change_understood", "run_failed"]

        # Reconnecting with Last-Event-ID=2 on terminal run yields 0 events and closes.
        _, replay = _read_sse_events(
            client,
            f"/runs/{run_id}/events",
            headers={**auth_headers("user-a"), "Last-Event-ID": "2"},
        )
        assert replay == []


@pytest.mark.anyio
async def test_bounded_subscriber_buffer_resyncs_without_dropping_persisted_events() -> None:
    store = InMemoryRunStore(max_buffer_size=2)
    run = await store.create_run(owner_id="user-a", message="Test buffer")
    _, _, subscriber = await store.subscribe(run.run_id, after_seq=0)

    # Publish 4 events into a maxsize=2 subscriber before it reads.
    for idx in range(1, 5):
        await store.append_event(run.run_id, "change_understood", {"step": idx})

    assert subscriber.overflowed is True
    persisted = await store.list_events(run.run_id, after_seq=0)
    assert [e.seq for e in persisted] == [1, 2, 3, 4]
    await store.unsubscribe(run.run_id, subscriber)
