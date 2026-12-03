"""Pydantic request, response, event, and error schemas for the runs API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RunStatus = Literal["queued", "running", "awaiting_approval", "completed", "failed"]

EventType = Literal[
    "change_understood",
    "conflict_found",
    "proposal_ready",
    "plan_saved",
    "run_failed",
]

TERMINAL_RUN_STATUSES: frozenset[RunStatus] = frozenset({"completed", "failed"})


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
