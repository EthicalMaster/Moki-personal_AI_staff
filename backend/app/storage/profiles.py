"""In-memory and Supabase-backed implementations of ProfileStore."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.storage.interfaces import (
    AgentPreferences,
    IntegrationPermissions,
    OnboardingState,
    UserProfileRecord,
)


class InMemoryProfileStore:
    """Process-local ProfileStore for tests and local memory mode."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._profiles: dict[str, UserProfileRecord] = {}

    async def get_profile(self, user_id: str) -> UserProfileRecord | None:
        async with self._lock:
            rec = self._profiles.get(user_id)
            return rec.model_copy(deep=True) if rec is not None else None

    async def get_or_create_profile(self, user_id: str) -> UserProfileRecord:
        async with self._lock:
            existing = self._profiles.get(user_id)
            if existing is not None:
                return existing.model_copy(deep=True)
            now = datetime.now(UTC)
            fresh = UserProfileRecord(
                user_id=user_id,
                onboarding_status="not_started",
                onboarding_state=OnboardingState(),
                agent_preferences=AgentPreferences(),
                integration_permissions=IntegrationPermissions(),
                created_at=now,
                updated_at=now,
            )
            self._profiles[user_id] = fresh
            return fresh.model_copy(deep=True)

    async def save_profile(self, profile: UserProfileRecord) -> UserProfileRecord:
        async with self._lock:
            updated = profile.model_copy(
                deep=True,
                update={"updated_at": datetime.now(UTC)},
            )
            self._profiles[profile.user_id] = updated
            return updated.model_copy(deep=True)


class SupabaseProfileStore:
    """PostgreSQL-backed ProfileStore using Supabase PostgREST."""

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

    async def get_profile(self, user_id: str) -> UserProfileRecord | None:
        resp = await self._client.get(
            f"{self._rest_url}/user_profiles",
            params={
                "user_id": f"eq.{user_id}",
                "select": "*",
                "limit": "1",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        if not rows:
            return None
        return UserProfileRecord.model_validate(rows[0])

    async def get_or_create_profile(self, user_id: str) -> UserProfileRecord:
        existing = await self.get_profile(user_id)
        if existing is not None:
            return existing

        now = datetime.now(UTC)
        fresh = UserProfileRecord(
            user_id=user_id,
            onboarding_status="not_started",
            onboarding_state=OnboardingState(),
            agent_preferences=AgentPreferences(),
            integration_permissions=IntegrationPermissions(),
            created_at=now,
            updated_at=now,
        )
        payload = fresh.model_dump(mode="json")
        resp = await self._client.post(
            f"{self._rest_url}/user_profiles",
            json=payload,
            headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 409:
            fetched = await self.get_profile(user_id)
            if fetched is not None:
                return fetched
        resp.raise_for_status()
        rows = resp.json()
        return UserProfileRecord.model_validate(rows[0])

    async def save_profile(self, profile: UserProfileRecord) -> UserProfileRecord:
        updated = profile.model_copy(
            deep=True,
            update={"updated_at": datetime.now(UTC)},
        )
        payload = updated.model_dump(mode="json")
        resp = await self._client.post(
            f"{self._rest_url}/user_profiles",
            params={"on_conflict": "user_id"},
            json=payload,
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return UserProfileRecord.model_validate(rows[0])
