"""Authenticated API routes for user-scoped notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_principal, get_settings
from app.api.schemas import ErrorResponse
from app.config import Settings
from app.security import Principal
from app.storage.interfaces import NotificationRecord, NotificationStore, NotificationType

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationDTO(BaseModel):
    id: str
    user_id: str
    type: NotificationType
    title: str
    message: str
    read: bool
    created_at: datetime
    related_run_id: str | None = None
    related_task_id: str | None = None
    metadata: dict[str, Any]


class NotificationListResponse(BaseModel):
    notifications: list[NotificationDTO]
    unread_count: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class NotificationActionResponse(BaseModel):
    notification: NotificationDTO


class MarkAllReadResponse(BaseModel):
    updated_count: int


class DeleteNotificationResponse(BaseModel):
    deleted: bool
    id: str


def get_notification_store(request: Request) -> NotificationStore:
    return request.app.state.notification_store


def _to_dto(record: NotificationRecord) -> NotificationDTO:
    return NotificationDTO(
        id=record.id,
        user_id=record.user_id,
        type=record.type,
        title=record.title,
        message=record.message,
        read=record.read,
        created_at=record.created_at,
        related_run_id=record.related_run_id,
        related_task_id=record.related_task_id,
        metadata=record.metadata,
    )


@router.get(
    "",
    response_model=NotificationListResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    principal: Principal = Depends(get_current_principal),
    store: NotificationStore = Depends(get_notification_store),
) -> NotificationListResponse:
    """List notifications owned by the authenticated user."""
    items = await store.list_notifications(
        principal.user_id,
        unread_only=unread_only,
        limit=limit,
    )
    unread_count = await store.count_unread(principal.user_id)
    return NotificationListResponse(
        notifications=[_to_dto(item) for item in items],
        unread_count=unread_count,
    )


@router.get(
    "/unread-count",
    response_model=UnreadCountResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def get_unread_count(
    principal: Principal = Depends(get_current_principal),
    store: NotificationStore = Depends(get_notification_store),
) -> UnreadCountResponse:
    """Return the unread notification count for the authenticated user."""
    count = await store.count_unread(principal.user_id)
    return UnreadCountResponse(unread_count=count)


@router.post(
    "/read-all",
    response_model=MarkAllReadResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def mark_all_notifications_read(
    principal: Principal = Depends(get_current_principal),
    store: NotificationStore = Depends(get_notification_store),
) -> MarkAllReadResponse:
    """Mark all notifications owned by the authenticated user as read."""
    updated_count = await store.mark_all_read(principal.user_id)
    return MarkAllReadResponse(updated_count=updated_count)


class PushSubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str = Field(..., min_length=10, max_length=2000)
    keys: dict[str, str] = Field(default_factory=dict)


@router.get("/push-config")
async def get_push_config(
    request: Request,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return Web Push VAPID readiness and current device subscription count for caller."""
    subs: dict[str, list[dict[str, Any]]] = getattr(request.app.state, "push_subscriptions", {})
    user_subs = subs.get(principal.user_id, [])
    vapid_pub = (settings.vapid_public_key or "").strip() or None
    vapid_priv = settings.vapid_private_key is not None and bool(settings.vapid_private_key.get_secret_value().strip())
    return {
        "vapid_public_key": vapid_pub,
        "push_ready": bool(vapid_pub and vapid_priv),
        "subscribed_devices": len(user_subs),
    }


@router.post("/push-subscribe", status_code=status.HTTP_201_CREATED)
async def register_push_subscription(
    payload: PushSubscriptionRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Store a caller's Web Push subscription for background / lock-screen notifications."""
    if not payload.endpoint.startswith("https://"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Push subscription endpoint must use HTTPS.",
        )
    subs: dict[str, list[dict[str, Any]]] = getattr(request.app.state, "push_subscriptions", None)
    if subs is None:
        subs = {}
        request.app.state.push_subscriptions = subs
    user_subs = subs.setdefault(principal.user_id, [])
    if not any(item.get("endpoint") == payload.endpoint for item in user_subs):
        user_subs.append({"endpoint": payload.endpoint, "keys": payload.keys})
    return {"subscribed": True, "subscribed_devices": len(user_subs)}


@router.delete("/push-subscribe")
async def unregister_push_subscription(
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Clear stored Web Push subscriptions for the caller."""
    subs: dict[str, list[dict[str, Any]]] = getattr(request.app.state, "push_subscriptions", {})
    subs.pop(principal.user_id, None)
    return {"subscribed": False, "subscribed_devices": 0}


@router.post(
    "/{notification_id}/read",
    response_model=NotificationActionResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def mark_notification_read(
    notification_id: str,
    principal: Principal = Depends(get_current_principal),
    store: NotificationStore = Depends(get_notification_store),
) -> NotificationActionResponse:
    """Mark a single notification owned by the authenticated user as read."""
    cleaned_id = notification_id.strip()
    if not cleaned_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )

    updated = await store.mark_read(principal.user_id, cleaned_id)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification '{cleaned_id}' was not found.",
        )
    return NotificationActionResponse(notification=_to_dto(updated))


@router.delete(
    "/{notification_id}",
    response_model=DeleteNotificationResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def delete_notification(
    notification_id: str,
    principal: Principal = Depends(get_current_principal),
    store: NotificationStore = Depends(get_notification_store),
) -> DeleteNotificationResponse:
    """Delete a notification owned by the authenticated user."""
    cleaned_id = notification_id.strip()
    if not cleaned_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )

    deleted = await store.delete_notification(principal.user_id, cleaned_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification '{cleaned_id}' was not found.",
        )
    return DeleteNotificationResponse(deleted=True, id=cleaned_id)
