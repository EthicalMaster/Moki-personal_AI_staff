"""In-memory and Supabase-backed implementations of ProgressionStore."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import hashlib
from urllib.parse import urlsplit

import httpx

from app.storage.interfaces import (
    FocusSessionRecord,
    ReferralEventRecord,
    UserProgressionRecord,
)


def make_referral_code(user_id: str) -> str:
    digest = hashlib.sha256(f"moki-ref:{user_id}".encode("utf-8")).hexdigest().upper()
    return f"MOKI-{digest[:6]}"


class InMemoryProgressionStore:
    """Process-local ProgressionStore for local development and tests."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._progression: dict[str, UserProgressionRecord] = {}
        self._sessions: dict[str, FocusSessionRecord] = {}
        self._referrals: dict[str, ReferralEventRecord] = {}

    async def get_or_create_progression(self, user_id: str) -> UserProgressionRecord:
        async with self._lock:
            existing = self._progression.get(user_id)
            if existing is not None:
                return existing.model_copy(deep=True)
            now = datetime.now(UTC)
            fresh = UserProgressionRecord(
                user_id=user_id,
                referral_code=make_referral_code(user_id),
                created_at=now,
                updated_at=now,
            )
            self._progression[user_id] = fresh
            return fresh.model_copy(deep=True)

    async def save_progression(self, record: UserProgressionRecord) -> UserProgressionRecord:
        async with self._lock:
            updated = record.model_copy(deep=True, update={"updated_at": datetime.now(UTC)})
            self._progression[record.user_id] = updated
            return updated.model_copy(deep=True)

    async def find_user_by_referral_code(self, code: str) -> UserProgressionRecord | None:
        normalized = code.strip().upper()
        async with self._lock:
            for rec in self._progression.values():
                if rec.referral_code.upper() == normalized:
                    return rec.model_copy(deep=True)
            return None

    async def list_focus_sessions(self, user_id: str, *, limit: int = 30) -> list[FocusSessionRecord]:
        bounded = max(1, min(limit, 100))
        async with self._lock:
            owned = [
                rec.model_copy(deep=True)
                for rec in self._sessions.values()
                if rec.user_id == user_id
            ]
        owned.sort(key=lambda r: r.started_at, reverse=True)
        return owned[:bounded]

    async def get_focus_session(self, session_id: str) -> FocusSessionRecord | None:
        async with self._lock:
            rec = self._sessions.get(session_id)
            return rec.model_copy(deep=True) if rec is not None else None

    async def save_focus_session(self, session: FocusSessionRecord) -> FocusSessionRecord:
        async with self._lock:
            saved = session.model_copy(deep=True)
            self._sessions[session.id] = saved
            return saved.model_copy(deep=True)

    async def list_referrals_for_referrer(self, referrer_user_id: str) -> list[ReferralEventRecord]:
        async with self._lock:
            items = [
                rec.model_copy(deep=True)
                for rec in self._referrals.values()
                if rec.referrer_user_id == referrer_user_id
            ]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items

    async def get_referral_by_referred_user(self, referred_user_id: str) -> ReferralEventRecord | None:
        async with self._lock:
            for rec in self._referrals.values():
                if rec.referred_user_id == referred_user_id:
                    return rec.model_copy(deep=True)
            return None

    async def save_referral_event(self, event: ReferralEventRecord) -> ReferralEventRecord:
        async with self._lock:
            saved = event.model_copy(deep=True)
            self._referrals[event.id] = saved
            return saved.model_copy(deep=True)


class SupabaseProgressionStore:
    """PostgreSQL-backed ProgressionStore using Supabase PostgREST."""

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
            raise ValueError("SUPABASE_URL must be the project base URL.")

        base_url = f"{parsed.scheme}://{parsed.netloc}"
        secret = supabase_secret_key.strip()
        if not secret:
            raise ValueError("SUPABASE_SECRET_KEY must not be blank.")

        self._rest_url = f"{base_url}/rest/v1"
        self._owns_client = client is None
        default_headers = {"apikey": secret, "Content-Type": "application/json"}
        if secret.count(".") == 2:
            default_headers["Authorization"] = f"Bearer {secret}"
        self._client = client or httpx.AsyncClient(headers=default_headers, timeout=15.0)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get_or_create_progression(self, user_id: str) -> UserProgressionRecord:
        resp = await self._client.get(
            f"{self._rest_url}/user_progression",
            params={"user_id": f"eq.{user_id}", "select": "*"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return UserProgressionRecord.model_validate(rows[0])

        now = datetime.now(UTC)
        fresh = UserProgressionRecord(
            user_id=user_id,
            referral_code=make_referral_code(user_id),
            created_at=now,
            updated_at=now,
        )
        return await self.save_progression(fresh)

    async def save_progression(self, record: UserProgressionRecord) -> UserProgressionRecord:
        updated = record.model_copy(deep=True, update={"updated_at": datetime.now(UTC)})
        payload = updated.model_dump(mode="json")
        resp = await self._client.post(
            f"{self._rest_url}/user_progression",
            json=payload,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return UserProgressionRecord.model_validate(rows[0])
        return updated

    async def find_user_by_referral_code(self, code: str) -> UserProgressionRecord | None:
        normalized = code.strip().upper()
        resp = await self._client.get(
            f"{self._rest_url}/user_progression",
            params={"referral_code": f"eq.{normalized}", "select": "*"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return UserProgressionRecord.model_validate(rows[0])
        return None

    async def list_focus_sessions(self, user_id: str, *, limit: int = 30) -> list[FocusSessionRecord]:
        bounded = max(1, min(limit, 100))
        resp = await self._client.get(
            f"{self._rest_url}/focus_sessions",
            params={
                "user_id": f"eq.{user_id}",
                "select": "*",
                "order": "started_at.desc",
                "limit": str(bounded),
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return [FocusSessionRecord.model_validate(r) for r in rows] if isinstance(rows, list) else []

    async def get_focus_session(self, session_id: str) -> FocusSessionRecord | None:
        resp = await self._client.get(
            f"{self._rest_url}/focus_sessions",
            params={"id": f"eq.{session_id}", "select": "*"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return FocusSessionRecord.model_validate(rows[0])
        return None

    async def save_focus_session(self, session: FocusSessionRecord) -> FocusSessionRecord:
        payload = session.model_dump(mode="json")
        resp = await self._client.post(
            f"{self._rest_url}/focus_sessions",
            json=payload,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return FocusSessionRecord.model_validate(rows[0])
        return session

    async def list_referrals_for_referrer(self, referrer_user_id: str) -> list[ReferralEventRecord]:
        resp = await self._client.get(
            f"{self._rest_url}/referral_events",
            params={
                "referrer_user_id": f"eq.{referrer_user_id}",
                "select": "*",
                "order": "created_at.desc",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return [ReferralEventRecord.model_validate(r) for r in rows] if isinstance(rows, list) else []

    async def get_referral_by_referred_user(self, referred_user_id: str) -> ReferralEventRecord | None:
        resp = await self._client.get(
            f"{self._rest_url}/referral_events",
            params={"referred_user_id": f"eq.{referred_user_id}", "select": "*"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return ReferralEventRecord.model_validate(rows[0])
        return None

    async def save_referral_event(self, event: ReferralEventRecord) -> ReferralEventRecord:
        payload = event.model_dump(mode="json")
        resp = await self._client.post(
            f"{self._rest_url}/referral_events",
            json=payload,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return ReferralEventRecord.model_validate(rows[0])
        return event
