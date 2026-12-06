"""In-memory and Supabase-backed implementations of NotificationStore."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from app.storage.interfaces import NotificationRecord, NotificationType


class InMemoryNotificationStore:
    """Process-local NotificationStore for tests and explicit local memory mode."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, list[NotificationRecord]] = {}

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
        cleaned_dedupe = dedupe_key.strip() if isinstance(dedupe_key, str) and dedupe_key.strip() else None
        async with self._lock:
            user_items = self._items.setdefault(user_id, [])
            if cleaned_dedupe is not None:
                for existing in user_items:
                    if existing.dedupe_key == cleaned_dedupe:
                        return existing.model_copy(), False

            record = NotificationRecord(
                id=f"notif-{uuid4().hex[:12]}",
                user_id=user_id,
                type=notif_type,
                title=title.strip() or "Notification",
                message=message.strip(),
                read=False,
                created_at=datetime.now(UTC),
                related_run_id=related_run_id,
                related_task_id=related_task_id,
                dedupe_key=cleaned_dedupe,
                metadata=dict(metadata or {}),
            )
            user_items.insert(0, record)
            return record.model_copy(), True

    async def list_notifications(
        self,
        user_id: str,
        *,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[NotificationRecord]:
        bounded_limit = max(1, min(limit, 100))
        async with self._lock:
            items = self._items.get(user_id, [])
            filtered = [n for n in items if not unread_only or not n.read]
            return [n.model_copy() for n in filtered[:bounded_limit]]

    async def count_unread(self, user_id: str) -> int:
        async with self._lock:
            return sum(1 for n in self._items.get(user_id, []) if not n.read)

    async def mark_read(
        self,
        user_id: str,
        notification_id: str,
    ) -> NotificationRecord | None:
        async with self._lock:
            items = self._items.get(user_id, [])
            for idx, item in enumerate(items):
                if item.id == notification_id:
                    updated = item.model_copy(update={"read": True})
                    items[idx] = updated
                    return updated.model_copy()
            return None

    async def mark_all_read(self, user_id: str) -> int:
        async with self._lock:
            items = self._items.get(user_id, [])
            updated_count = 0
            for idx, item in enumerate(items):
                if not item.read:
                    items[idx] = item.model_copy(update={"read": True})
                    updated_count += 1
            return updated_count

    async def delete_notification(
        self,
        user_id: str,
        notification_id: str,
    ) -> bool:
        async with self._lock:
            items = self._items.get(user_id, [])
            for idx, item in enumerate(items):
                if item.id == notification_id:
                    del items[idx]
                    return True
            return False


class SupabaseNotificationStore:
    """PostgreSQL-backed NotificationStore using Supabase PostgREST."""

    def __init__(
        self,
        *,
        supabase_url: str,
        supabase_secret_key: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        raw_url = supabase_url.strip().rstrip("/")
        if not raw_url:
            raise ValueError("SUPABASE_URL must not be blank.")
        parsed = urlsplit(raw_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("SUPABASE_URL must be a valid http(s) project base URL.")
        path = parsed.path.rstrip("/")
        if path and path != "/rest/v1" and not path.startswith("/rest/v1/"):
            raise ValueError(
                "SUPABASE_URL must be the project base URL (e.g. https://<project-ref>.supabase.co)."
            )

        base_url = f"{parsed.scheme}://{parsed.netloc}"
        secret = supabase_secret_key.strip()
        if not secret:
            raise ValueError("SUPABASE_SECRET_KEY must not be blank.")

        self._rest_url = f"{base_url}/rest/v1"
        self._owns_client = client is None
        default_headers = {
            "apikey": secret,
            "Content-Type": "application/json",
        }
        if secret.count(".") == 2:
            default_headers["Authorization"] = f"Bearer {secret}"
        self._client = client or httpx.AsyncClient(
            headers=default_headers,
            timeout=15.0,
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get_by_dedupe_key(
        self, user_id: str, dedupe_key: str
    ) -> NotificationRecord | None:
        resp = await self._client.get(
            f"{self._rest_url}/notifications",
            params={
                "user_id": f"eq.{user_id}",
                "dedupe_key": f"eq.{dedupe_key}",
                "select": "*",
                "limit": "1",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        if not rows:
            return None
        return NotificationRecord.model_validate(rows[0])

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
        cleaned_dedupe = dedupe_key.strip() if isinstance(dedupe_key, str) and dedupe_key.strip() else None

        if cleaned_dedupe is not None:
            existing = await self._get_by_dedupe_key(user_id, cleaned_dedupe)
            if existing is not None:
                return existing, False

        payload = {
            "id": f"notif-{uuid4().hex[:12]}",
            "user_id": user_id,
            "type": notif_type,
            "title": title.strip() or "Notification",
            "message": message.strip(),
            "read": False,
            "created_at": datetime.now(UTC).isoformat(),
            "related_run_id": related_run_id,
            "related_task_id": related_task_id,
            "dedupe_key": cleaned_dedupe,
            "metadata": dict(metadata or {}),
        }

        resp = await self._client.post(
            f"{self._rest_url}/notifications",
            json=payload,
            headers={"Prefer": "return=representation"},
        )

        if resp.status_code == 409 and cleaned_dedupe is not None:
            existing = await self._get_by_dedupe_key(user_id, cleaned_dedupe)
            if existing is not None:
                return existing, False

        resp.raise_for_status()
        rows = resp.json()
        return NotificationRecord.model_validate(rows[0]), True

    async def list_notifications(
        self,
        user_id: str,
        *,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[NotificationRecord]:
        bounded_limit = max(1, min(limit, 100))
        params: dict[str, str] = {
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(bounded_limit),
            "select": "*",
        }
        if unread_only:
            params["read"] = "eq.false"

        resp = await self._client.get(
            f"{self._rest_url}/notifications",
            params=params,
        )
        resp.raise_for_status()
        return [NotificationRecord.model_validate(row) for row in resp.json()]

    async def count_unread(self, user_id: str) -> int:
        resp = await self._client.get(
            f"{self._rest_url}/notifications",
            params={
                "user_id": f"eq.{user_id}",
                "read": "eq.false",
                "select": "id",
            },
        )
        resp.raise_for_status()
        return len(resp.json())

    async def mark_read(
        self,
        user_id: str,
        notification_id: str,
    ) -> NotificationRecord | None:
        resp = await self._client.patch(
            f"{self._rest_url}/notifications",
            params={
                "id": f"eq.{notification_id}",
                "user_id": f"eq.{user_id}",
            },
            json={"read": True},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if not rows:
            return None
        return NotificationRecord.model_validate(rows[0])

    async def mark_all_read(self, user_id: str) -> int:
        resp = await self._client.patch(
            f"{self._rest_url}/notifications",
            params={
                "user_id": f"eq.{user_id}",
                "read": "eq.false",
            },
            json={"read": True},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        return len(resp.json())

    async def delete_notification(
        self,
        user_id: str,
        notification_id: str,
    ) -> bool:
        resp = await self._client.delete(
            f"{self._rest_url}/notifications",
            params={
                "id": f"eq.{notification_id}",
                "user_id": f"eq.{user_id}",
            },
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        return len(resp.json()) > 0
