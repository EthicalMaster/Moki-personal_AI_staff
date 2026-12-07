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


PrimaryFocus = Literal["studies", "professional", "personal", "multiple"]
OnboardingStatus = Literal["not_started", "in_progress", "completed", "skipped"]


class ScoutPreferences(BaseModel):
    research_interests: list[str] = Field(default_factory=list)
    research_depth: Literal["concise", "balanced", "deep"] = "balanced"
    source_quality: Literal[
        "broad", "authoritative_only", "academic_and_official"
    ] = "authoritative_only"


class SunnyPreferences(BaseModel):
    work_start: str = "06:00"
    work_end: str = "22:30"
    schedule_style: Literal["balanced", "deep_work_blocks", "light_buffers"] = "balanced"
    protected_routine_notes: list[str] = Field(default_factory=list)


class PipPreferences(BaseModel):
    task_categories: list[str] = Field(default_factory=list)
    priority_bias: Literal["deadline_driven", "balanced", "impact_first"] = "balanced"
    reminder_style: Literal["standard", "early_warnings", "minimal"] = "standard"


class EchoPreferences(BaseModel):
    tone: Literal["warm", "professional", "casual", "executive"] = "warm"
    response_length: Literal["concise", "balanced", "detailed"] = "balanced"
    formality: Literal["casual", "neutral", "formal"] = "neutral"


class MokiPreferences(BaseModel):
    main_goals: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    interaction_style: Literal["concise", "conversational", "structured"] = "conversational"
    proactive_suggestions: bool = False


class AgentPreferences(BaseModel):
    moki: MokiPreferences = Field(default_factory=MokiPreferences)
    scout: ScoutPreferences = Field(default_factory=ScoutPreferences)
    sunny: SunnyPreferences = Field(default_factory=SunnyPreferences)
    pip: PipPreferences = Field(default_factory=PipPreferences)
    echo: EchoPreferences = Field(default_factory=EchoPreferences)


class IntegrationPermissions(BaseModel):
    proactive_suggestions_approved: bool = False
    academic_calendar_interest: bool = False
    gmail_notifications_interest: bool = False
    google_calendar_interest: bool = False
    external_data_access_active: bool = False
    work_email: str | None = None
    work_email_kind: Literal["student", "organizational"] | None = None
    work_email_verified_at: datetime | None = None
    gmail_oauth_connected: bool = False
    gmail_oauth_email: str | None = None
    gmail_oauth_scope: str | None = None
    gmail_last_history_id: str | None = None
    gmail_last_synced_at: datetime | None = None


class OnboardingAnswerRecord(BaseModel):
    question_id: str
    answer: Any
    interpreted_summary: str | None = None
    applied_actions: list[str] = Field(default_factory=list)
    answered_at: datetime


class OnboardingState(BaseModel):
    current_question_id: str | None = "focus"
    answered_questions: list[str] = Field(default_factory=list)
    skipped_questions: list[str] = Field(default_factory=list)
    history_stack: list[str] = Field(default_factory=list)
    answers: dict[str, OnboardingAnswerRecord] = Field(default_factory=dict)
    last_actions: list[str] = Field(default_factory=list)


class UserProfileRecord(BaseModel):
    """Persistent user-owned profile, onboarding state, and specialist preferences."""

    user_id: str
    display_name: str | None = None
    primary_focus: PrimaryFocus | None = None
    role_or_context: str | None = None
    onboarding_status: OnboardingStatus = "not_started"
    onboarding_state: OnboardingState = Field(default_factory=OnboardingState)
    agent_preferences: AgentPreferences = Field(default_factory=AgentPreferences)
    integration_permissions: IntegrationPermissions = Field(
        default_factory=IntegrationPermissions
    )
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class ProfileStore(Protocol):
    """Persistence contract for user profiles and adaptive onboarding state."""

    async def get_profile(self, user_id: str) -> UserProfileRecord | None:
        """Fetch profile for ``user_id``, or None if not created yet."""

    async def get_or_create_profile(self, user_id: str) -> UserProfileRecord:
        """Fetch existing profile for ``user_id`` or create a fresh default profile."""

    async def save_profile(self, profile: UserProfileRecord) -> UserProfileRecord:
        """Persist updated profile scoped strictly to ``profile.user_id``."""


class TaskRepository(Protocol):
    """Persistence contract for user workspace tasks, routines, memories, activities, and Sunny proposals."""

    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]: ...

    async def add_for_user(self, user_id: str, task: dict[str, Any]) -> None: ...

    async def update_tasks_for_user(
        self,
        user_id: str,
        updates: list[dict[str, Any]],
    ) -> None: ...

    async def delete_for_user(self, user_id: str, task_id: str) -> bool: ...

    async def list_routines_for_user(self, user_id: str) -> list[dict[str, Any]]: ...

    async def add_routine_for_user(
        self,
        user_id: str,
        routine: dict[str, Any],
    ) -> None: ...

    async def delete_routine_for_user(
        self,
        user_id: str,
        routine_id: str,
    ) -> bool: ...

    async def list_memories_for_user(self, user_id: str) -> list[dict[str, Any]]: ...

    async def add_memory_for_user(
        self,
        user_id: str,
        memory: dict[str, Any],
    ) -> dict[str, Any]: ...

    async def delete_memory_for_user(
        self,
        user_id: str,
        memory_id: str,
    ) -> bool: ...

    async def list_activities_for_user(self, user_id: str) -> list[dict[str, Any]]: ...

    async def add_activity_for_user(
        self,
        user_id: str,
        *,
        agent: str,
        text: str,
    ) -> dict[str, Any]: ...

    async def save_sunny_proposal(
        self,
        proposal_id: str,
        *,
        owner_id: str,
        plan: dict[str, Any],
        requires_approval: bool = True,
        applied: bool = False,
        status: str = "pending",
    ) -> dict[str, Any]: ...

    async def get_sunny_proposal(self, proposal_id: str) -> dict[str, Any] | None: ...

    async def resolve_sunny_proposal(
        self,
        proposal_id: str,
        *,
        status: str,
        applied: bool,
    ) -> dict[str, Any] | None: ...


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

    async def list_runs(self, owner_id: str, *, limit: int = 20) -> list[RunRecord]:
        """Return recent runs owned by ``owner_id`` ordered newest first."""


FocusSessionStatus = Literal["active", "completed", "abandoned"]


class FocusSessionRecord(BaseModel):
    """Persisted focus timer session."""

    id: str
    user_id: str
    task_id: str | None = None
    task_title: str | None = None
    target_minutes: int
    elapsed_minutes: int = 0
    status: FocusSessionStatus = "active"
    coins_awarded: int = 0
    xp_awarded: int = 0
    started_at: datetime
    ended_at: datetime | None = None


class ReferralEventRecord(BaseModel):
    """Persisted referral invitation and claim state."""

    id: str
    referrer_user_id: str
    referred_user_id: str
    referral_code: str
    reward_theme_id: str | None = None
    referrer_coins: int = 25
    referred_coins: int = 50
    status: Literal["pending", "claimed"] = "pending"
    created_at: datetime
    claimed_at: datetime | None = None


class UserProgressionRecord(BaseModel):
    """Persisted Moki Coins, XP, streaks, unlocks, equipped cosmetics, and referral state."""

    user_id: str
    moki_coins: int = 0
    xp: int = 0
    current_streak: int = 0
    longest_streak: int = 0
    streak_shields: int = 0
    last_active_date: str | None = None
    spin_tickets: int = 0
    total_focus_minutes: int = 0
    completed_sessions_count: int = 0
    sage_unlocked: bool = False
    active_theme: str = "classic"
    equipped_hat: str | None = None
    equipped_outfit: str | None = None
    equipped_accessory: str | None = None
    owned_items: list[str] = Field(default_factory=lambda: ["theme:classic"])
    referral_code: str
    referred_by_code: str | None = None
    referral_activated: bool = False
    daily_target_sessions: int = 1
    daily_target_tasks: int = 2
    daily_target_claimed_date: str | None = None
    created_at: datetime
    updated_at: datetime


class ProgressionStore(Protocol):
    """Persistence contract for Focus Arena progression, coins, unlocks, and referrals."""

    async def get_or_create_progression(self, user_id: str) -> UserProgressionRecord: ...

    async def save_progression(self, record: UserProgressionRecord) -> UserProgressionRecord: ...

    async def find_user_by_referral_code(self, code: str) -> UserProgressionRecord | None: ...

    async def list_focus_sessions(self, user_id: str, *, limit: int = 30) -> list[FocusSessionRecord]: ...

    async def get_focus_session(self, session_id: str) -> FocusSessionRecord | None: ...

    async def save_focus_session(self, session: FocusSessionRecord) -> FocusSessionRecord: ...

    async def list_referrals_for_referrer(self, referrer_user_id: str) -> list[ReferralEventRecord]: ...

    async def get_referral_by_referred_user(self, referred_user_id: str) -> ReferralEventRecord | None: ...

    async def save_referral_event(self, event: ReferralEventRecord) -> ReferralEventRecord: ...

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
