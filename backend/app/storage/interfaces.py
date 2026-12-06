"""Storage contracts for workflow runs and ordered SSE events."""

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.api.schemas import ApprovalDecision, EventType, RunEvent, RunStatus

NotificationType = Literal[
    "task_created",
    "task_completed",
    "schedule_updated",
    "approval_required",
    "agent_started",
    "agent_completed",
    "agent_failed",
    "review_revision",
    "orchestration_completed",
    "orchestration_failed",
    "system",
]


class NotificationRecord(BaseModel):
    """Persisted user-scoped notification item."""

    id: str
    user_id: str
    type: NotificationType
    title: str
    message: str
    read: bool = False
    created_at: datetime
    related_run_id: str | None = None
    related_task_id: str | None = None
    dedupe_key: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class NotificationStore(Protocol):
    """Persistence contract for user-scoped notifications."""

    async def create_notification(
        self,
        *,
        user_id: str,
        notif_type: NotificationType,
        title: str,
        message: str,
        related_run_id: str | None = None,
        related_task_id: str | None = None,
        dedupe_key: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[NotificationRecord, bool]:
        """Create a notification or return an existing one if dedupe_key matches."""

    async def list_notifications(
        self,
        user_id: str,
        *,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[NotificationRecord]:
        """Return notifications owned by ``user_id`` ordered newest first."""

    async def count_unread(self, user_id: str) -> int:
        """Return the number of unread notifications owned by ``user_id``."""

    async def mark_read(
        self,
        user_id: str,
        notification_id: str,
    ) -> NotificationRecord | None:
        """Mark one notification owned by ``user_id`` as read."""

    async def mark_all_read(self, user_id: str) -> int:
        """Mark all unread notifications owned by ``user_id`` as read; return count."""

    async def delete_notification(
        self,
        user_id: str,
        notification_id: str,
    ) -> bool:
        """Delete a notification owned by ``user_id``."""


class RunNotFoundError(LookupError):
    """Raised when an operation targets a non-existent run_id."""


class ApprovalConflictError(ValueError):
    """Raised when an approval request conflicts with run state or prior decision."""


class RunRecord(BaseModel):
    """Persisted run state owned by a specific principal."""

    run_id: str
    owner_id: str
    message: str
    status: RunStatus
    created_at: datetime
    updated_at: datetime
    last_seq: int = 0
    current_proposal_id: str | None = None
    approved_proposal_id: str | None = None
    approval_decision: ApprovalDecision | None = None
    approval_claimed_at: datetime | None = None
    approval_claim_generation: int = 0


class EventSubscriber(Protocol):
    """Handle for receiving live run events from a RunStore subscription."""

    async def wait_next(self, timeout: float) -> RunEvent | None:
        """Wait up to ``timeout`` seconds for the next event, or None on timeout."""

    @property
    def overflowed(self) -> bool:
        """True if the bounded live buffer filled and missed events need resync."""

    def clear_overflow(self) -> None:
        """Reset the overflow flag after resyncing from persisted events."""


class RunStore(Protocol):
    """Persistence interface for runs and ordered events (swappable for Supabase)."""

    async def create_run(
        self, *, owner_id: str, message: str, run_id: str | None = None
    ) -> RunRecord:
        """Create and persist a new run in queued status."""

    async def get_run(self, run_id: str) -> RunRecord | None:
        """Fetch a run by ID, or None if not found."""

    async def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        approval_claim_generation: int | None = None,
    ) -> RunRecord:
        """Update and persist the run status."""

    async def record_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        claim_ttl_seconds: float = 30.0,
    ) -> tuple[RunRecord, bool]:
        """Atomically record a proposal decision or detect an idempotent replay.

        Returns ``(record, idempotent_replay)``.
        Raises ``RunNotFoundError`` if ``run_id`` is missing, or
        ``ApprovalConflictError`` on invalid state, proposal mismatch, or
        conflicting duplicate decision.
        """

    async def append_event(
        self,
        run_id: str,
        event_type: EventType,
        data: dict[str, Any],
        *,
        approval_claim_generation: int | None = None,
    ) -> RunEvent:
        """Persist an event with the next monotonic seq before notifying subscribers."""

    async def list_events(self, run_id: str, after_seq: int = 0) -> list[RunEvent]:
        """Return persisted events for ``run_id`` with ``seq > after_seq`` in order."""

    async def subscribe(
        self, run_id: str, after_seq: int = 0
    ) -> tuple[RunRecord, list[RunEvent], EventSubscriber]:
        """Atomically read missed events (> after_seq) and register a live subscriber."""

    async def unsubscribe(self, run_id: str, subscriber: EventSubscriber) -> None:
        """Remove a live subscriber and release its buffer."""
