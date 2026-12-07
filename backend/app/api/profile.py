"""Authenticated API routes for user profile, preferences, and adaptive onboarding."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_principal
from app.api.schemas import ErrorResponse
from app.orchestration.onboarding import OnboardingEngine, OnboardingStepResponse
from app.security import Principal
from app.storage.interfaces import (
    AgentPreferences,
    IntegrationPermissions,
    PrimaryFocus,
    ProfileStore,
    UserProfileRecord,
)

router = APIRouter(tags=["profile", "onboarding"])


class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=120)
    primary_focus: PrimaryFocus | None = None
    role_or_context: str | None = Field(default=None, max_length=240)
    agent_preferences: AgentPreferences | None = None
    integration_permissions: IntegrationPermissions | None = None


class OnboardingAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str | None = Field(default=None, max_length=64)
    answer: Any


class OnboardingSkipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skip_all: bool = False


class ProfileResponse(BaseModel):
    profile: UserProfileRecord


class AuthMeResponse(BaseModel):
    authenticated: bool = True
    user_id: str
    email: str | None = None
    display_name: str | None = None
    provider: str | None = None
    storage_backend: str


def get_profile_store(request: Request) -> ProfileStore:
    return request.app.state.profile_store


def get_onboarding_engine(request: Request) -> OnboardingEngine:
    return request.app.state.onboarding_engine


async def _seed_display_name_if_missing(
    principal: Principal,
    store: ProfileStore,
) -> None:
    if not principal.display_name:
        return
    existing = await store.get_or_create_profile(principal.user_id)
    if not existing.display_name:
        await store.save_profile(
            existing.model_copy(update={"display_name": principal.display_name})
        )


@router.get(
    "/auth/me",
    response_model=AuthMeResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_auth_me(
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> AuthMeResponse:
    """Verify caller credentials against the backend verifier and return safe identity metadata."""
    settings = getattr(request.app.state, "settings", None)
    storage_backend = getattr(settings, "storage_backend", "unknown")
    return AuthMeResponse(
        authenticated=True,
        user_id=principal.user_id,
        email=principal.email,
        display_name=principal.display_name,
        provider=principal.provider,
        storage_backend=str(storage_backend),
    )


@router.get(
    "/profile",
    response_model=ProfileResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_profile(
    principal: Principal = Depends(get_current_principal),
    store: ProfileStore = Depends(get_profile_store),
) -> ProfileResponse:
    """Return the authenticated user's profile and agent preferences."""
    await _seed_display_name_if_missing(principal, store)
    profile = await store.get_or_create_profile(principal.user_id)
    return ProfileResponse(profile=profile)


@router.patch(
    "/profile",
    response_model=ProfileResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def update_profile(
    payload: UpdateProfileRequest,
    principal: Principal = Depends(get_current_principal),
    store: ProfileStore = Depends(get_profile_store),
) -> ProfileResponse:
    """Update profile info, agent preferences, or integration permissions for caller only."""
    existing = await store.get_or_create_profile(principal.user_id)
    updates: dict[str, Any] = {}
    if payload.display_name is not None:
        updates["display_name"] = payload.display_name.strip() or None
    if payload.primary_focus is not None:
        updates["primary_focus"] = payload.primary_focus
    if payload.role_or_context is not None:
        updates["role_or_context"] = payload.role_or_context.strip() or None
    if payload.agent_preferences is not None:
        updates["agent_preferences"] = payload.agent_preferences
    if payload.integration_permissions is not None:
        # External OAuth ingestion remains disabled until future OAuth milestone,
        # while verified institutional/student mail connection metadata is preserved.
        existing_perms = existing.integration_permissions
        perm_updates: dict[str, Any] = {"external_data_access_active": False}
        if not payload.integration_permissions.work_email and existing_perms.work_email:
            perm_updates["work_email"] = existing_perms.work_email
            perm_updates["work_email_kind"] = existing_perms.work_email_kind
            perm_updates["work_email_verified_at"] = existing_perms.work_email_verified_at
        safe_perms = payload.integration_permissions.model_copy(update=perm_updates)
        updates["integration_permissions"] = safe_perms

    updated = existing.model_copy(update=updates)
    saved = await store.save_profile(updated)
    return ProfileResponse(profile=saved)


@router.get(
    "/onboarding/state",
    response_model=OnboardingStepResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_onboarding_state(
    principal: Principal = Depends(get_current_principal),
    store: ProfileStore = Depends(get_profile_store),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Return the caller's current adaptive onboarding step and profile."""
    await _seed_display_name_if_missing(principal, store)
    return await engine.get_state(principal.user_id)


@router.post(
    "/onboarding/answer",
    response_model=OnboardingStepResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def submit_onboarding_answer(
    request: Request,
    payload: OnboardingAnswerRequest,
    principal: Principal = Depends(get_current_principal),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Validate and store an onboarding answer, apply actions, and compute the next question."""
    try:
        step = await engine.submit_answer(
            principal.user_id,
            question_id=payload.question_id,
            answer=payload.answer,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if step.profile.onboarding_status == "completed":
        prog_service = getattr(request.app.state, "progression_service", None)
        if prog_service is not None:
            await prog_service.claim_referral_reward(principal.user_id)
    return step


@router.post(
    "/onboarding/back",
    response_model=OnboardingStepResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def onboarding_back(
    principal: Principal = Depends(get_current_principal),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Step back to edit the previous onboarding question."""
    try:
        return await engine.go_back(principal.user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/onboarding/skip",
    response_model=OnboardingStepResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def onboarding_skip(
    payload: OnboardingSkipRequest,
    principal: Principal = Depends(get_current_principal),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Skip an optional question or skip remaining onboarding setup."""
    try:
        return await engine.skip(principal.user_id, skip_all=payload.skip_all)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/onboarding/restart",
    response_model=OnboardingStepResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def onboarding_restart(
    principal: Principal = Depends(get_current_principal),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Restart adaptive onboarding from the first question."""
    return await engine.restart(principal.user_id)


@router.post(
    "/onboarding/resume",
    response_model=OnboardingStepResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def onboarding_resume(
    principal: Principal = Depends(get_current_principal),
    engine: OnboardingEngine = Depends(get_onboarding_engine),
) -> OnboardingStepResponse:
    """Resume an incomplete or skipped onboarding flow."""
    return await engine.resume(principal.user_id)
