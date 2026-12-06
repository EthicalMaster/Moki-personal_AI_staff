"""Notification creation service with idempotency and optional SSE emission."""

from __future__ import annotations

import logging
from typing import Any

from app.storage.interfaces import (
    NotificationRecord,
    NotificationStore,
    NotificationType,
    RunStore,
)

logger = logging.getLogger(__name__)


class NotificationService:
    """Creates deduplicated user-scoped notifications and optional run SSE events."""

    def __init__(
        self,
        *,
        notification_store: NotificationStore,
        run_store: RunStore | None = None,
    ) -> None:
        self._store = notification_store
        self._run_store = run_store

    async def notify(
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
        emit_sse: bool = True,
    ) -> tuple[NotificationRecord, bool]:
        record, created = await self._store.create_notification(
            user_id=user_id,
            notif_type=notif_type,
            title=title,
            message=message,
            related_run_id=related_run_id,
            related_task_id=related_task_id,
            dedupe_key=dedupe_key,
            metadata=metadata,
        )

        if created and emit_sse and related_run_id and self._run_store is not None:
            try:
                run = await self._run_store.get_run(related_run_id)
                if (
                    run is not None
                    and run.status not in ("completed", "failed", "cancelled")
                    and run.approval_decision is None
                ):
                    await self._run_store.append_event(
                        related_run_id,
                        "notification_created",
                        {
                            "notification_id": record.id,
                            "type": record.type,
                            "title": record.title,
                            "message": record.message,
                            "related_run_id": record.related_run_id,
                            "related_task_id": record.related_task_id,
                        },
                    )
            except Exception as exc:
                logger.debug(
                    "Skipped SSE notification_created emission for run %s (%s)",
                    related_run_id,
                    type(exc).__name__,
                )

        return record, created
