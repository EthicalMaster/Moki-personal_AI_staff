"""Authenticated API routes for Focus Arena, Moki Coins, Coin Spin, Themes/Wardrobe, Sage unlock, and Referrals."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_principal
from app.api.schemas import ErrorResponse
from app.security import Principal
from app.services.progression import ProgressionService

router = APIRouter(tags=["progression", "focus"])


class StartFocusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_minutes: int = Field(..., ge=5, le=180)
    task_id: str | None = Field(default=None, max_length=128)
    task_title: str | None = Field(default=None, max_length=300)


class UnlockItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(..., min_length=1, max_length=64)


class EquipCosmeticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_theme: str | None = Field(default=None, max_length=64)
    equipped_hat: str | None = Field(default=..., max_length=64)
    equipped_outfit: str | None = Field(default=..., max_length=64)
    equipped_accessory: str | None = Field(default=..., max_length=64)


class EquipPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_theme: str | None = Field(default=None, max_length=64)
    equipped_hat: str | None = None
    equipped_outfit: str | None = None
    equipped_accessory: str | None = None


class ApplyReferralRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    referral_code: str = Field(..., min_length=3, max_length=32)


def get_progression_service(request: Request) -> ProgressionService:
    return request.app.state.progression_service


@router.get(
    "/progression/state",
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_progression_state(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    return await service.get_full_state(principal.user_id)


@router.post(
    "/focus/start",
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def start_focus(
    payload: StartFocusRequest,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        session = await service.start_focus_session(
            principal.user_id,
            target_minutes=payload.target_minutes,
            task_id=payload.task_id,
            task_title=payload.task_title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"session": session.model_dump(mode="json")}


@router.post(
    "/focus/{session_id}/complete",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def complete_focus(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        session, prog = await service.complete_focus_session(principal.user_id, session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "session": session.model_dump(mode="json"),
        "progression": prog.model_dump(mode="json"),
    }


@router.post(
    "/focus/{session_id}/abandon",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def abandon_focus(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        session = await service.abandon_focus_session(principal.user_id, session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"session": session.model_dump(mode="json")}


@router.post(
    "/focus/spin",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def spin_wheel(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        return await service.spin_coin_wheel(principal.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/progression/daily-target/claim",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def claim_daily_target(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        prog, reward = await service.claim_daily_target(principal.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"reward_coins": reward, "progression": prog.model_dump(mode="json")}


@router.post(
    "/progression/weekly-challenge/claim",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def claim_weekly_challenge(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        prog, reward = await service.claim_weekly_challenge(principal.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"reward_coins": reward, "progression": prog.model_dump(mode="json")}


@router.post(
    "/progression/unlock",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def unlock_item(
    payload: UnlockItemRequest,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        prog = await service.unlock_catalog_item(principal.user_id, payload.item_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"progression": prog.model_dump(mode="json")}


@router.patch(
    "/progression/equip",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def equip_items(
    request: Request,
    payload: EquipPatchRequest,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    raw_body = await request.json()
    try:
        prog = await service.equip_cosmetics(
            principal.user_id,
            active_theme=payload.active_theme if "active_theme" in raw_body else None,
            equipped_hat=payload.equipped_hat if "equipped_hat" in raw_body else ...,
            equipped_outfit=payload.equipped_outfit if "equipped_outfit" in raw_body else ...,
            equipped_accessory=payload.equipped_accessory if "equipped_accessory" in raw_body else ...,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"progression": prog.model_dump(mode="json")}


@router.post(
    "/progression/unlock-sage",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def unlock_sage_agent(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        prog = await service.unlock_sage(principal.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"progression": prog.model_dump(mode="json")}


@router.post(
    "/referrals/apply",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def apply_referral(
    payload: ApplyReferralRequest,
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    try:
        event = await service.apply_referral_code(principal.user_id, payload.referral_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"referral": event.model_dump(mode="json")}


@router.post(
    "/referrals/claim",
    responses={401: {"model": ErrorResponse}},
)
async def claim_referral(
    principal: Principal = Depends(get_current_principal),
    service: ProgressionService = Depends(get_progression_service),
) -> dict[str, Any]:
    event = await service.claim_referral_reward(principal.user_id)
    return {"referral": event.model_dump(mode="json") if event else None}
