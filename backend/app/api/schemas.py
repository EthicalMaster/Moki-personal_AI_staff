"""Pydantic request, response, event, and error schemas for the runs API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RunStatus = Literal[
    "queued",
    "running",
    "awaiting_approval",
    "completed",
    "failed",
    "cancelled",
]

ApprovalDecision = Literal["approve", "reject"]

EventType = Literal[
    "change_understood",
    "conflict_found",
    "proposal_ready",
    "plan_saved",
    "run_failed",
    "needs_clarification",
    "request_understood",
    "context_retrieved",
    "execution_plan_created",
    "delegation_started",
    "specialist_started",
    "specialist_completed",
    "specialist_failed",
    "review_started",
    "review_passed",
    "revision_requested",
    "waiting_for_approval",
    "applying_changes",
    "partially_completed",
    "final_response_ready",
    "notification_created",
    "run_cancelled",
]

TERMINAL_RUN_STATUSES: frozenset[RunStatus] = frozenset(
    {"awaiting_approval", "completed", "failed", "cancelled"}
)


class CreateRunRequest(BaseModel):
    """Payload to create and start a workflow run."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        return cleaned


class CreateRunResponse(BaseModel):
    """Response returned when a workflow run is created."""

    run_id: str
    status: RunStatus
    created_at: datetime


class ApprovalRequest(BaseModel):
    """Payload to approve or reject a specific pending proposal."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(..., min_length=1, max_length=128)
    decision: ApprovalDecision

    @field_validator("proposal_id")
    @classmethod
    def validate_proposal_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("proposal_id must not be blank")
        return cleaned

class ReplyRunRequest(BaseModel):
    """Payload containing a user's reply to a clarification question."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        return cleaned
class ApprovalResponse(BaseModel):
    """Response returned when a proposal decision is recorded or replayed."""

    run_id: str
    proposal_id: str
    decision: ApprovalDecision
    status: RunStatus
    idempotent_replay: bool = False


class CancelRunResponse(BaseModel):
    """Response returned when a run is cancelled."""

    run_id: str
    status: RunStatus
    cancelled: bool


class RunEvent(BaseModel):
    """Ordered workflow event envelope matching docs/demo-flow.md."""

    run_id: str
    seq: int = Field(..., ge=1)
    type: EventType
    data: dict[str, Any]


class ErrorDetail(BaseModel):
    """Structured error body."""

    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    """Consistent error envelope returned across API failures."""

    error: ErrorDetail


AgentName = Literal["scout", "echo", "sage"]


class AgentSource(BaseModel):
    """Verified web source returned by an agent."""

    title: str
    url: str
    content: str = ""


class AgentExecuteRequest(BaseModel):
    """Payload to execute a direct specialist agent request."""

    model_config = ConfigDict(extra="forbid")

    agent: AgentName
    message: str = Field(..., min_length=1)
    mode: Literal["explain", "quiz", "summarize", "gaps", "revision_plan", "code"] = "explain"
    difficulty: Literal["beginner", "intermediate", "deep", "auto"] = "auto"

    @field_validator("message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        return cleaned


class AgentExecuteResponse(BaseModel):
    """Structured response returned by POST /agents/execute."""

    agent: AgentName
    answer: str
    sources: list[AgentSource] = Field(default_factory=list)
    referenced_docs: list[dict[str, Any]] = Field(default_factory=list)
    suggested_study_tasks: list[dict[str, Any]] = Field(default_factory=list)


class RunEventRecord(BaseModel):
    """Serialized persisted event returned by run history endpoints."""

    run_id: str
    seq: int
    type: EventType
    data: dict[str, Any] = Field(default_factory=dict)


class RunSummaryItem(BaseModel):
    """Summary of a persisted workflow run owned by the caller."""

    run_id: str
    message: str
    status: RunStatus
    created_at: datetime
    updated_at: datetime
    last_seq: int = 0
    current_proposal_id: str | None = None
    approved_proposal_id: str | None = None
    approval_decision: ApprovalDecision | None = None
    events: list[RunEventRecord] = Field(default_factory=list)


class RunListResponse(BaseModel):
    """Response returned by GET /runs."""

    runs: list[RunSummaryItem] = Field(default_factory=list)


class RunDetailResponse(BaseModel):
    """Response returned by GET /runs/{run_id}."""

    run: RunSummaryItem
    events: list[RunEventRecord] = Field(default_factory=list)
