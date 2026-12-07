
"""API routes for Sunny's weekly planning agent."""

from datetime import UTC, date, datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_principal, get_settings
from app.config import Settings
from app.orchestration.sunny_runner import SunnyRunner
from app.security import Principal
from app.services.gmail_service import (
    GmailAuthorizationError,
    GmailError,
    GmailNotConfiguredError,
    GmailNoticeService,
    GmailSyncError,
)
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
    horizon_days: int = Field(default=14, ge=1, le=31)


def get_sunny_runner(request: Request) -> SunnyRunner:
    """Return Sunny's runner stored on application state."""
    return request.app.state.sunny_runner


def get_profile_store(request: Request) -> ProfileStore:
    return request.app.state.profile_store


def get_gmail_service(request: Request) -> GmailNoticeService | None:
    return getattr(request.app.state, "gmail_service", None)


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
            horizon_days=payload.horizon_days,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/gmail/status")
async def get_gmail_oauth_status(
    principal: Principal = Depends(get_current_principal),
    profile_store: ProfileStore = Depends(get_profile_store),
    gmail: GmailNoticeService | None = Depends(get_gmail_service),
) -> dict[str, Any]:
    """Report read-only Gmail OAuth configuration, consent state, and last incremental historyId."""
    profile = await profile_store.get_or_create_profile(principal.user_id)
    perms = profile.integration_permissions
    oauth_configured = bool(gmail and gmail.is_configured())
    missing_env = gmail.missing_config_details() if gmail else [
        "GOOGLE_OAUTH_CLIENT_ID",
        "GOOGLE_OAUTH_CLIENT_SECRET",
        "GOOGLE_GMAIL_REDIRECT_URI",
    ]
    has_token = await gmail.has_active_token(principal.user_id) if gmail else False
    return {
        "oauth_configured": oauth_configured,
        "missing_config": missing_env,
        "redirect_uri": gmail.redirect_uri if gmail else None,
        "scope_required": "https://www.googleapis.com/auth/gmail.readonly",
        "work_email": perms.work_email,
        "work_email_kind": perms.work_email_kind,
        "gmail_oauth_connected": bool(perms.gmail_oauth_connected and has_token),
        "gmail_oauth_email": perms.gmail_oauth_email,
        "last_history_id": perms.gmail_last_history_id,
        "last_synced_at": perms.gmail_last_synced_at.isoformat() if perms.gmail_last_synced_at else None,
        "sign_in_grants_gmail": False,
    }


@router.get("/gmail/oauth/start")
async def start_gmail_oauth(
    request: Request,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    profile_store: ProfileStore = Depends(get_profile_store),
    gmail: GmailNoticeService | None = Depends(get_gmail_service),
) -> dict[str, Any]:
    """Generate a strictly scoped read-only Google Gmail OAuth consent URL."""
    if gmail is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gmail OAuth service is unavailable.",
        )
    profile = await profile_store.get_or_create_profile(principal.user_id)
    work_email = profile.integration_permissions.work_email
    if not work_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connect your student (.edu/.ac) or organizational email first before authorizing Gmail read-only access.",
        )
    req_origin = (request.headers.get("origin") or "").strip().rstrip("/")
    allowed = [o.strip().rstrip("/") for o in settings.cors_origins if o.strip()]
    frontend_origin = req_origin if req_origin in allowed else (allowed[0] if allowed else None)
    try:
        auth_url, state = await gmail.create_authorization_url(
            user_id=principal.user_id,
            work_email=work_email,
            frontend_origin=frontend_origin,
        )
    except GmailNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "authorization_url": auth_url,
        "state": state,
        "redirect_uri": gmail.redirect_uri,
        "scope": "https://www.googleapis.com/auth/gmail.readonly",
    }


@router.get("/gmail/oauth/callback")
async def complete_gmail_oauth(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    settings: Settings = Depends(get_settings),
    profile_store: ProfileStore = Depends(get_profile_store),
    gmail: GmailNoticeService | None = Depends(get_gmail_service),
) -> Any:
    """Handle Google OAuth callback and redirect browser sessions back to My Schedule."""
    if gmail is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gmail OAuth service is unavailable.",
        )

    accept = (request.headers.get("accept") or "").lower()
    wants_html = "text/html" in accept
    default_origin = (settings.cors_origins[0] if settings.cors_origins else "").strip().rstrip("/")
    state_origin = await gmail.peek_state_origin(state)
    frontend_origin = (state_origin or default_origin).rstrip("/")

    def _error_or_redirect(status_code: int, message: str) -> Any:
        if wants_html and frontend_origin:
            return RedirectResponse(
                url=f"{frontend_origin}/app?view=schedule&gmail_error={quote(message)}",
                status_code=status.HTTP_302_FOUND,
            )
        raise HTTPException(status_code=status_code, detail=message)

    if error:
        return _error_or_redirect(
            status.HTTP_400_BAD_REQUEST,
            f"Google authorization was cancelled or denied ({error}).",
        )
    if not code or not state:
        return _error_or_redirect(
            status.HTTP_400_BAD_REQUEST,
            "Missing authorization code or OAuth state.",
        )

    try:
        user_id, bundle = await gmail.complete_oauth_callback(code=code, state=state)
    except GmailNotConfiguredError as exc:
        return _error_or_redirect(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    except (GmailAuthorizationError, ValueError) as exc:
        return _error_or_redirect(status.HTTP_400_BAD_REQUEST, str(exc))
    except GmailSyncError as exc:
        return _error_or_redirect(status.HTTP_502_BAD_GATEWAY, str(exc))

    profile = await profile_store.get_or_create_profile(user_id)
    perms = profile.integration_permissions.model_copy(
        update={
            "gmail_oauth_connected": True,
            "gmail_oauth_email": bundle.email,
            "gmail_oauth_scope": bundle.scope,
        }
    )
    await profile_store.save_profile(profile.model_copy(update={"integration_permissions": perms}))

    if wants_html and (bundle.frontend_origin or frontend_origin):
        target = (bundle.frontend_origin or frontend_origin).rstrip("/")
        return RedirectResponse(
            url=f"{target}/app?view=schedule&gmail=connected",
            status_code=status.HTTP_302_FOUND,
        )
    return {
        "connected": True,
        "email": bundle.email,
        "scope": bundle.scope,
    }


@router.post("/gmail/sync", status_code=status.HTTP_200_OK)
async def sync_gmail_notices(
    principal: Principal = Depends(get_current_principal),
    profile_store: ProfileStore = Depends(get_profile_store),
    sunny: SunnyRunner = Depends(get_sunny_runner),
    gmail: GmailNoticeService | None = Depends(get_gmail_service),
) -> dict[str, Any]:
    """Incrementally sync institutional Gmail notices and build a 14-day Sunny+Pip proposal."""
    if gmail is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gmail notice sync service is unavailable.",
        )
    profile = await profile_store.get_or_create_profile(principal.user_id)
    perms = profile.integration_permissions
    if not perms.work_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connect a verified student or organizational email first.",
        )

    try:
        notices, latest_history_id, sync_mode = await gmail.fetch_incremental_notices(
            user_id=principal.user_id,
            last_history_id=perms.gmail_last_history_id,
        )
    except GmailNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GmailAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except GmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gmail sync unavailable right now: {exc}. Existing workspace schedule was preserved.",
        ) from exc

    updated_perms = perms.model_copy(
        update={
            "gmail_last_history_id": latest_history_id or perms.gmail_last_history_id,
            "gmail_last_synced_at": datetime.now(UTC),
        }
    )
    await profile_store.save_profile(
        profile.model_copy(update={"integration_permissions": updated_perms})
    )

    proposal = await sunny.create_org_email_proposal(
        owner_id=principal.user_id,
        messages=notices,
        horizon_days=14,
    )
    proposal_plan = proposal.get("plan") if isinstance(proposal, dict) else {}
    extracted_items_count = len((proposal_plan or {}).get("scheduled_tasks", [])) + len(
        (proposal_plan or {}).get("flagged_tasks", [])
    )
    return {
        "sync_mode": sync_mode,
        "fetched_notices_count": len(notices),
        "extracted_items_count": extracted_items_count,
        "last_history_id": updated_perms.gmail_last_history_id,
        "proposal": proposal,
    }
