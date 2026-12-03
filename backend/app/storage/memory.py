"""Local/test in-memory implementation of RunStore with bounded subscriber buffers."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.api.schemas import EventType, RunEvent, RunStatus
from app.storage.interfaces import RunNotFoundError, RunRecord


class InMemoryEventSubscriber:
    """Bounded per-connection queue for live SSE event delivery."""

    def __init__(self, maxsize: int) -> None:
        self._queue: asyncio.Queue[RunEvent] = asyncio.Queue(maxsize=maxsize)
        self._overflowed = False

    @property
    def overflowed(self) -> bool:
        return self._overflowed

    def clear_overflow(self) -> None:
        self._overflowed = False

    def publish(self, event: RunEvent) -> None:
        """Enqueue an event without blocking; mark overflow if the buffer is full."""
        if self._overflowed:
            return
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            self._overflowed = True

    async def wait_next(self, timeout: float) -> RunEvent | None:
        """Wait for the next buffered event or return None on timeout."""
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except TimeoutError:
            return None


class InMemoryRunStore:
    """In-memory RunStore for local development and tests only."""

    def __init__(self, max_buffer_size: int = 256) -> None:
        self._max_buffer_size = max_buffer_size
        self._lock = asyncio.Lock()
        self._runs: dict[str, RunRecord] = {}
        self._events: dict[str, list[RunEvent]] = {}
        self._subscribers: dict[str, set[InMemoryEventSubscriber]] = {}

    async def create_run(
        self, *, owner_id: str, message: str, run_id: str | None = None
    ) -> RunRecord:
        now = datetime.now(UTC)
        assigned_id = run_id or f"run-{uuid4().hex[:12]}"
        async with self._lock:
            if assigned_id in self._runs:
                raise ValueError(f"Run {assigned_id!r} already exists.")
            record = RunRecord(
                run_id=assigned_id,
                owner_id=owner_id,
                message=message,
                status="queued",
                created_at=now,
                updated_at=now,
                last_seq=0,
            )
            self._runs[assigned_id] = record
            self._events[assigned_id] = []
            self._subscribers[assigned_id] = set()
            return record.model_copy()

    async def get_run(self, run_id: str) -> RunRecord | None:
        async with self._lock:
            record = self._runs.get(run_id)
            return record.model_copy() if record is not None else None

    async def update_run_status(self, run_id: str, status: RunStatus) -> RunRecord:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            updated = record.model_copy(
                update={"status": status, "updated_at": datetime.now(UTC)}
            )
            self._runs[run_id] = updated
            return updated.model_copy()

    async def append_event(
        self, run_id: str, event_type: EventType, data: dict[str, Any]
    ) -> RunEvent:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            next_seq = record.last_seq + 1
            event = RunEvent(
                run_id=run_id,
                seq=next_seq,
                type=event_type,
                data=dict(data),
            )
            # Persist before publishing to live subscribers.
            self._events[run_id].append(event)
            self._runs[run_id] = record.model_copy(
                update={"last_seq": next_seq, "updated_at": datetime.now(UTC)}
            )
            subscribers = list(self._subscribers.get(run_id, ()))

        for subscriber in subscribers:
            subscriber.publish(event)
        return event

    async def list_events(self, run_id: str, after_seq: int = 0) -> list[RunEvent]:
        async with self._lock:
            if run_id not in self._runs:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            return [e for e in self._events[run_id] if e.seq > after_seq]

    async def subscribe(
        self, run_id: str, after_seq: int = 0
    ) -> tuple[RunRecord, list[RunEvent], InMemoryEventSubscriber]:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            missed = [e for e in self._events[run_id] if e.seq > after_seq]
            subscriber = InMemoryEventSubscriber(maxsize=self._max_buffer_size)
            self._subscribers[run_id].add(subscriber)
            return record.model_copy(), missed, subscriber

    async def unsubscribe(self, run_id: str, subscriber: InMemoryEventSubscriber) -> None:
        async with self._lock:
            subs = self._subscribers.get(run_id)
            if subs is not None:
                subs.discard(subscriber)
