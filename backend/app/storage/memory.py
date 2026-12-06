"""Local/test in-memory implementation of RunStore with bounded subscriber buffers."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.api.schemas import ApprovalDecision, EventType, RunEvent, RunStatus
from app.storage.interfaces import ApprovalConflictError, RunNotFoundError, RunRecord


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

    async def list_runs(self, owner_id: str, *, limit: int = 20) -> list[RunRecord]:
        bounded = max(1, min(limit, 100))
        async with self._lock:
            owned = [
                rec.model_copy()
                for rec in self._runs.values()
                if rec.owner_id == owner_id
            ]
        owned.sort(key=lambda r: r.created_at, reverse=True)
        return owned[:bounded]

    async def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        approval_claim_generation: int | None = None,
    ) -> RunRecord:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            if record.status in ("completed", "failed", "cancelled"):
                if record.status == status:
                    return record.model_copy()
                raise ApprovalConflictError(
                    f"Run {run_id!r} is already in terminal status {record.status!r}."
                )
            if (
                approval_claim_generation is not None
                and record.approval_claim_generation != approval_claim_generation
            ):
                raise ApprovalConflictError(
                    f"Stale approval claim generation {approval_claim_generation} for run {run_id!r}."
                )
            if (
                record.approval_decision is not None
                and approval_claim_generation is None
            ):
                raise ApprovalConflictError(
                    f"Approval claim generation is required for run {run_id!r}."
                )
            updated = record.model_copy(
                update={"status": status, "updated_at": datetime.now(UTC)}
            )
            self._runs[run_id] = updated
            return updated.model_copy()

    async def record_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        claim_ttl_seconds: float = 30.0,
    ) -> tuple[RunRecord, bool]:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")

            now = datetime.now(UTC)
            if record.approval_decision is not None:
                if (
                    record.approved_proposal_id == proposal_id
                    and record.approval_decision == decision
                ):
                    if record.status == "running" and (
                        record.approval_claimed_at is None
                        or (now - record.approval_claimed_at).total_seconds()
                        >= max(claim_ttl_seconds, 0.0)
                    ):
                        reclaimed = record.model_copy(
                            update={
                                "approval_claimed_at": now,
                                "approval_claim_generation": record.approval_claim_generation + 1,
                                "updated_at": now,
                            }
                        )
                        self._runs[run_id] = reclaimed
                        return reclaimed.model_copy(), False
                    return record.model_copy(), True
                if record.approved_proposal_id == proposal_id:
                    raise ApprovalConflictError(
                        f"Proposal '{proposal_id}' already has a '{record.approval_decision}' decision."
                    )
                raise ApprovalConflictError(
                    f"Run '{run_id}' already recorded a decision for proposal '{record.approved_proposal_id}'."
                )

            if record.status != "awaiting_approval":
                raise ApprovalConflictError(
                    f"Run '{run_id}' is in '{record.status}' status and is not awaiting approval."
                )

            if (
                record.current_proposal_id is None
                or record.current_proposal_id != proposal_id
            ):
                raise ApprovalConflictError(
                    f"Proposal '{proposal_id}' does not match the active proposal for run '{run_id}'."
                )

            updated = record.model_copy(
                update={
                    "status": "running",
                    "approved_proposal_id": proposal_id,
                    "approval_decision": decision,
                    "approval_claimed_at": now,
                    "approval_claim_generation": record.approval_claim_generation + 1,
                    "updated_at": now,
                }
            )
            self._runs[run_id] = updated
            return updated.model_copy(), False

    async def append_event(
        self,
        run_id: str,
        event_type: EventType,
        data: dict[str, Any],
        *,
        approval_claim_generation: int | None = None,
    ) -> RunEvent:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")
            if record.status in ("completed", "failed", "cancelled"):
                raise ApprovalConflictError(
                    f"Run {run_id!r} is already in terminal status {record.status!r}."
                )
            if (
                approval_claim_generation is not None
                and record.approval_claim_generation != approval_claim_generation
            ):
                raise ApprovalConflictError(
                    f"Stale approval claim generation {approval_claim_generation} for run {run_id!r}."
                )
            if (
                record.approval_decision is not None
                and approval_claim_generation is None
            ):
                raise ApprovalConflictError(
                    f"Approval claim generation is required for run {run_id!r}."
                )

            raw_proposal_id = data.get("proposal_id")
            proposal_id = raw_proposal_id.strip() if isinstance(raw_proposal_id, str) else ""

            if event_type == "proposal_ready" and not proposal_id:
                raise ApprovalConflictError(
                    f"proposal_ready requires a non-empty proposal_id for run {run_id!r}."
                )

            if event_type in ("plan_saved", "run_failed"):
                if record.approval_decision is not None:
                    if not proposal_id:
                        raise ApprovalConflictError(
                            f"{event_type} requires a non-empty proposal_id for run {run_id!r}."
                        )
                    if record.approved_proposal_id != proposal_id:
                        raise ApprovalConflictError(
                            f"Proposal {proposal_id!r} does not match approved proposal {record.approved_proposal_id!r}."
                        )
                if proposal_id and any(
                    e.type in ("plan_saved", "run_failed")
                    and e.data.get("proposal_id") == proposal_id
                    for e in self._events[run_id]
                ):
                    raise ApprovalConflictError(
                        f"Terminal event already recorded for proposal {proposal_id!r}."
                    )

            next_seq = record.last_seq + 1
            event = RunEvent(
                run_id=run_id,
                seq=next_seq,
                type=event_type,
                data=dict(data),
            )
            # Persist before publishing to live subscribers.
            self._events[run_id].append(event)
            record_updates: dict[str, Any] = {
                "last_seq": next_seq,
                "updated_at": datetime.now(UTC),
            }
            if event_type == "proposal_ready":
                record_updates["status"] = "awaiting_approval"
                if proposal_id:
                    record_updates["current_proposal_id"] = proposal_id
                    record_updates["approved_proposal_id"] = None
                    record_updates["approval_decision"] = None
                    record_updates["approval_claimed_at"] = None
            elif event_type in ("plan_saved", "final_response_ready"):
                record_updates["status"] = "completed"
            elif event_type == "run_failed":
                record_updates["status"] = "failed"
            elif event_type == "run_cancelled":
                record_updates["status"] = "cancelled"

            self._runs[run_id] = record.model_copy(update=record_updates)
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
