
"""API routes for Sunny's weekly planning agent."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.api.deps import get_current_principal
from app.security import Principal
from app.orchestration.sunny_runner import SunnyRunner


router = APIRouter(prefix="/sunny", tags=["sunny"])


class WeeklyPlanRequest(BaseModel):
    start_date: date | None = None


class SunnyApprovalRequest(BaseModel):
    decision: Literal["approve", "reject"]


def get_sunny_runner(request: Request) -> SunnyRunner:
    """Return Sunny's runner stored on application state."""
    return request.app.state.sunny_runner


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
