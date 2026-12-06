
"""API routes for Sunny's weekly planning agent."""

from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_principal
from app.orchestration.sunny_runner import SunnyRunner
from app.security import Principal
from app.services.org_mail import validate_organizational_email
from app.storage.interfaces import ProfileStore

router = APIRouter(prefix="/sunny", tags=["sunny"])


class WeeklyPlanRequest(BaseModel):
    start_date: date | None = None
    horizon_days: int = Field(default=7, ge=1, le=31)
    rolling: bool = False
    allow_polite_empty: bool = False


class SunnyApprovalRequest(BaseModel):
    decision: Literal["approve", "reject"]


class ConnectOrgEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=254)


class OrgEmailMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender: str = Field(default="", max_length=254)
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=6000)


class ProposeOrgScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[OrgEmailMessageInput] = Field(default_factory=list, max_length=20)
    ics_or_notice_text: str = Field(default="", max_length=12000)
    start_date: date | None = None


def get_sunny_runner(request: Request) -> SunnyRunner:
    """Return Sunny's runner stored on application state."""
    return request.app.state.sunny_runner


def get_profile_store(request: Request) -> ProfileStore:
    return request.app.state.profile_store


@router.post(
    "/weekly-plan",
    status_code=status.HTTP_201_CREATED,
)
async def create_weekly_plan(
    payload: WeeklyPlanRequest,
    principal: Principal = Depends(get_current_principal),
    sunny: SunnyRunner = Depends(get_sunny_runner),
):
    """Generate a weekly plan proposal for the authenticated user."""

    return await sunny.create_weekly_plan(
        owner_id=principal.user_id,
        start_date=payload.start_date,
        horizon_days=payload.horizon_days,
        rolling=payload.rolling,
        allow_polite_empty=payload.allow_polite_empty,
    )


@router.post("/weekly-plan/{proposal_id}/approval")
async def approve_weekly_plan(
    proposal_id: str,
    payload: SunnyApprovalRequest,
    principal: Principal = Depends(get_current_principal),
    sunny: SunnyRunner = Depends(get_sunny_runner),
):
    """Approve or reject a Sunny weekly plan proposal."""

    try:
        return await sunny.handle_approval(
            owner_id=principal.user_id,
            proposal_id=proposal_id,
            decision=payload.decision,
        )

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post("/org-email/connect")
async def connect_organizational_email(
    payload: ConnectOrgEmailRequest,
    principal: Principal = Depends(get_current_principal),
    profile_store: ProfileStore = Depends(get_profile_store),
) -> dict[str, Any]:
    """Connect a verified student or organizational email; strictly rejects personal mail."""
    try:
        verified_email, email_kind = validate_organizational_email(payload.email)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    profile = await profile_store.get_or_create_profile(principal.user_id)
    perms = profile.integration_permissions.model_copy(
        update={
            "work_email": verified_email,
            "work_email_kind": email_kind,
            "work_email_verified_at": datetime.now(UTC),
            "academic_calendar_interest": email_kind == "student",
        }
    )
    saved = await profile_store.save_profile(
        profile.model_copy(update={"integration_permissions": perms})
    )
    return {
        "work_email": saved.integration_permissions.work_email,
        "work_email_kind": saved.integration_permissions.work_email_kind,
        "personal_emails_blocked": True,
        "profile": saved.model_dump(mode="json"),
    }


@router.delete("/org-email/connect")
async def disconnect_organizational_email(
    principal: Principal = Depends(get_current_principal),
    profile_store: ProfileStore = Depends(get_profile_store),
) -> dict[str, Any]:
    """Disconnect the institutional/work email account."""
    profile = await profile_store.get_or_create_profile(principal.user_id)
    perms = profile.integration_permissions.model_copy(
        update={
            "work_email": None,
            "work_email_kind": None,
            "work_email_verified_at": None,
        }
    )
    saved = await profile_store.save_profile(
        profile.model_copy(update={"integration_permissions": perms})
    )
    return {"connected": False, "profile": saved.model_dump(mode="json")}


@router.post("/org-email/propose", status_code=status.HTTP_201_CREATED)
async def propose_schedule_from_org_email(
    payload: ProposeOrgScheduleRequest,
    principal: Principal = Depends(get_current_principal),
    sunny: SunnyRunner = Depends(get_sunny_runner),
) -> dict[str, Any]:
    """Have Sunny filter personal emails out and build a schedule proposal from org/student sources."""
    try:
        return await sunny.create_org_email_proposal(
            owner_id=principal.user_id,
            messages=[m.model_dump() for m in payload.messages],
            ics_or_notice_text=payload.ics_or_notice_text,
            start_date=payload.start_date,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
