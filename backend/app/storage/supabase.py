
"""Supabase PostgREST/RPC implementation of RunStore with in-process SSE fan-out."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from app.api.schemas import ApprovalDecision, EventType, RunEvent, RunStatus
from app.storage.interfaces import (
    ApprovalConflictError,
    RunNotFoundError,
    RunRecord,
)
from app.storage.memory import InMemoryEventSubscriber


class SupabaseRunStore:
    """PostgreSQL-backed RunStore using Supabase PostgREST and RPCs.

    Events and run state are persisted in Supabase; live SSE delivery uses
    in-process InMemoryEventSubscriber queues with DB-backed replay.
    """

    def __init__(
        self,
        *,
        supabase_url: str,
        supabase_secret_key: str,
        max_buffer_size: int = 256,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        raw_url = supabase_url.strip().rstrip("/")

        if not raw_url:
            raise ValueError("SUPABASE_URL must not be blank.")

        parsed = urlsplit(raw_url)

        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(
                "SUPABASE_URL must be a valid http(s) project base URL."
            )

        path = parsed.path.rstrip("/")

        if path and path != "/rest/v1" and not path.startswith("/rest/v1/"):
            raise ValueError(
                "SUPABASE_URL must be the project base URL "
                "(e.g. https://<project-ref>.supabase.co)."
            )

        base_url = f"{parsed.scheme}://{parsed.netloc}"
        secret = supabase_secret_key.strip()

        if not secret:
            raise ValueError("SUPABASE_SECRET_KEY must not be blank.")

        self._rest_url = f"{base_url}/rest/v1"
        self._max_buffer_size = max_buffer_size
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

        self._sub_lock = asyncio.Lock()
        self._subscribers: dict[str, set[InMemoryEventSubscriber]] = {}

    async def aclose(self) -> None:
        """Close the underlying HTTP client if owned by this store."""
        if self._owns_client:
            await self._client.aclose()

    def _raise_for_rpc_error(
        self,
        response: httpx.Response,
        run_id: str,
    ) -> None:
        if response.is_success:
            return

        message = ""
        code = ""

        try:
            payload = response.json()

            if isinstance(payload, dict):
                message = str(payload.get("message") or "")
                code = str(payload.get("code") or "")

        except Exception:
            message = response.text

        if code == "P0002" or "NOT_FOUND:" in message:
            raise RunNotFoundError(f"Run {run_id!r} not found.")

        if code == "P0001" or "CONFLICT:" in message:
            clean = message.split("CONFLICT:", 1)[-1].strip() or message
            raise ApprovalConflictError(clean)

        response.raise_for_status()

    async def create_run(
        self,
        *,
        owner_id: str,
        message: str,
        run_id: str | None = None,
    ) -> RunRecord:
        now = datetime.now(UTC).isoformat()
        assigned_id = run_id or f"run-{uuid4().hex[:12]}"

        payload = {
            "run_id": assigned_id,
            "owner_id": owner_id,
            "message": message,
            "status": "queued",
            "last_seq": 0,
            "created_at": now,
            "updated_at": now,
        }

        response = await self._client.post(
            f"{self._rest_url}/runs",
            json=payload,
            headers={"Prefer": "return=representation"},
        )

        if not response.is_success:
            print("SUPABASE ERROR STATUS:", response.status_code)
            print("SUPABASE ERROR BODY:", response.text[:1000])

        response.raise_for_status()

        rows = response.json()
        return RunRecord.model_validate(rows[0])

    async def list_runs(self, owner_id: str, *, limit: int = 20) -> list[RunRecord]:
        bounded = max(1, min(limit, 100))
        response = await self._client.get(
            f"{self._rest_url}/runs",
            params={
                "owner_id": f"eq.{owner_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": str(bounded),
            },
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [RunRecord.model_validate(row) for row in rows]

    async def get_run(self, run_id: str) -> RunRecord | None:
        response = await self._client.get(
            f"{self._rest_url}/runs",
            params={
                "run_id": f"eq.{run_id}",
                "select": "*",
            },
        )

        response.raise_for_status()
        rows = response.json()

        if not rows:
            return None

        return RunRecord.model_validate(rows[0])

    async def list_runs(self, owner_id: str, *, limit: int = 20) -> list[RunRecord]:
        bounded = max(1, min(limit, 100))
        response = await self._client.get(
            f"{self._rest_url}/runs",
            params={
                "owner_id": f"eq.{owner_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": str(bounded),
            },
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [RunRecord.model_validate(row) for row in rows]

    async def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        approval_claim_generation: int | None = None,
    ) -> RunRecord:
        params: dict[str, str] = {
            "run_id": f"eq.{run_id}",
        }

        if approval_claim_generation is not None:
            params["approval_claim_generation"] = (
                f"eq.{approval_claim_generation}"
            )

        response = await self._client.patch(
            f"{self._rest_url}/runs",
            params=params,
            json={
                "status": status,
                "updated_at": datetime.now(UTC).isoformat(),
            },
            headers={"Prefer": "return=representation"},
        )

        response.raise_for_status()
        rows = response.json()

        if not rows:
            if (
                approval_claim_generation is not None
                and await self.get_run(run_id) is not None
            ):
                raise ApprovalConflictError(
                    f"Stale approval claim generation "
                    f"{approval_claim_generation} for run {run_id!r}."
                )

            raise RunNotFoundError(f"Run {run_id!r} not found.")

        return RunRecord.model_validate(rows[0])

    async def list_runs(self, owner_id: str, *, limit: int = 20) -> list[RunRecord]:
        bounded = max(1, min(limit, 100))
        response = await self._client.get(
            f"{self._rest_url}/runs",
            params={
                "owner_id": f"eq.{owner_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": str(bounded),
            },
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [RunRecord.model_validate(row) for row in rows]

    async def record_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        claim_ttl_seconds: float = 30.0,
    ) -> tuple[RunRecord, bool]:
        response = await self._client.post(
            f"{self._rest_url}/rpc/record_run_approval",
            json={
                "p_run_id": run_id,
                "p_proposal_id": proposal_id,
                "p_decision": decision,
                "p_claim_ttl_seconds": claim_ttl_seconds,
            },
        )

        self._raise_for_rpc_error(response, run_id)

        rows = response.json()

        if not rows:
            raise RunNotFoundError(f"Run {run_id!r} not found.")

        row = dict(rows[0])
        idempotent_replay = bool(row.pop("idempotent_replay", False))

        return RunRecord.model_validate(row), idempotent_replay

    async def append_event(
        self,
        run_id: str,
        event_type: EventType,
        data: dict[str, Any],
        *,
        approval_claim_generation: int | None = None,
    ) -> RunEvent:
        payload: dict[str, Any] = {
            "p_run_id": run_id,
            "p_event_type": event_type,
            "p_data": dict(data),
        }

        if approval_claim_generation is not None:
            payload["p_approval_claim_generation"] = (
                approval_claim_generation
            )

        response = await self._client.post(
            f"{self._rest_url}/rpc/append_run_event",
            json=payload,
        )

        self._raise_for_rpc_error(response, run_id)

        rows = response.json()

        if not rows:
            raise RunNotFoundError(f"Run {run_id!r} not found.")

        event = RunEvent.model_validate(rows[0])

        async with self._sub_lock:
            subscribers = list(self._subscribers.get(run_id, ()))

        for subscriber in subscribers:
            subscriber.publish(event)

        return event

    async def list_events(
        self,
        run_id: str,
        after_seq: int = 0,
    ) -> list[RunEvent]:
        record = await self.get_run(run_id)

        if record is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")

        return await self._fetch_events(run_id, after_seq=after_seq)

    async def _fetch_events(
        self,
        run_id: str,
        after_seq: int = 0,
    ) -> list[RunEvent]:
        response = await self._client.get(
            f"{self._rest_url}/run_events",
            params={
                "run_id": f"eq.{run_id}",
                "seq": f"gt.{after_seq}",
                "order": "seq.asc",
                "select": "run_id,seq,type,data",
            },
        )

        response.raise_for_status()

        return [
            RunEvent.model_validate(row)
            for row in response.json()
        ]

    async def subscribe(
        self,
        run_id: str,
        after_seq: int = 0,
    ) -> tuple[
        RunRecord,
        list[RunEvent],
        InMemoryEventSubscriber,
    ]:
        record = await self.get_run(run_id)

        if record is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")

        subscriber = InMemoryEventSubscriber(
            maxsize=self._max_buffer_size
        )

        async with self._sub_lock:
            self._subscribers.setdefault(run_id, set()).add(subscriber)

        missed = await self._fetch_events(
            run_id,
            after_seq=after_seq,
        )

        return record, missed, subscriber

    async def unsubscribe(
        self,
        run_id: str,
        subscriber: InMemoryEventSubscriber,
    ) -> None:
        async with self._sub_lock:
            subs = self._subscribers.get(run_id)

            if subs is not None:
                subs.discard(subscriber)

                if not subs:
                    self._subscribers.pop(run_id, None)
