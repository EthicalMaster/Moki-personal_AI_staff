"""Supabase PostgREST-backed TaskRepository for persistent workspace data and Sunny proposals."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def _serialize_json_safe(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _serialize_json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_json_safe(item) for item in value]
    return value


_EXTENDED_TASK_COLUMNS = {
    "updated_at",
    "manual_edited",
    "change_history",
    "source_fingerprint",
    "source_notice_id",
    "needs_review_reason",
}

_EXTENDED_MEMORY_COLUMNS = {
    "memory_category",
    "title",
    "source_type",
    "source_label",
    "confidence",
    "agent_access",
    "updated_at",
}


def _strip_extended_task_cols(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k not in _EXTENDED_TASK_COLUMNS}


def _task_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
    task: dict[str, Any] = {
        "id": row["id"],
        "title": row["title"],
        "note": row.get("note"),
        "start": row.get("start_at"),
        "end": row.get("end_at"),
        "duration_minutes": row.get("duration_minutes"),
        "deadline": row.get("deadline"),
        "due_label": row.get("due_label"),
        "priority": row.get("priority", "P2"),
        "task_type": row.get("task_type", "flexible"),
        "agent": row.get("agent", "task"),
        "status": row.get("status", "pending"),
        "created_at": row.get("created_at"),
        "completed_at": row.get("completed_at"),
    }
    for opt_col in _EXTENDED_TASK_COLUMNS:
        if opt_col in row and row[opt_col] is not None:
            task[opt_col] = row[opt_col]
    return task


def _is_non_unique_short_id(raw_id: Any) -> bool:
    if not isinstance(raw_id, str) or not raw_id.strip():
        return True
    cleaned = raw_id.strip()
    return len(cleaned) <= 6 and cleaned.startswith("T") and cleaned[1:].isdigit()


def _task_dict_to_row(user_id: str, task: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now(UTC).isoformat()
    raw_id = task.get("id")
    task_id = f"task-{uuid4().hex[:12]}" if _is_non_unique_short_id(raw_id) else str(raw_id)
    row: dict[str, Any] = {
        "id": task_id,
        "user_id": user_id,
        "title": str(task.get("title") or "").strip() or "Untitled task",
        "note": task.get("note"),
        "start_at": _serialize_json_safe(task.get("start")),
        "end_at": _serialize_json_safe(task.get("end")),
        "duration_minutes": task.get("duration_minutes"),
        "deadline": _serialize_json_safe(task.get("deadline")),
        "due_label": task.get("due_label"),
        "priority": task.get("priority") or "P2",
        "task_type": task.get("task_type") or ("fixed" if task.get("start") and task.get("end") else "flexible"),
        "agent": task.get("agent") or "task",
        "status": task.get("status") or "pending",
        "created_at": _serialize_json_safe(task.get("created_at")) or now_iso,
        "completed_at": _serialize_json_safe(task.get("completed_at")),
    }
    for opt_col in _EXTENDED_TASK_COLUMNS:
        if opt_col in task and task[opt_col] is not None:
            row[opt_col] = _serialize_json_safe(task[opt_col])
    return row


class SupabaseTaskRepository:
    """PostgreSQL-backed TaskRepository using Supabase PostgREST."""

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

    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        resp = await self._client.get(
            f"{self._rest_url}/workspace_tasks",
            params={
                "user_id": f"eq.{user_id}",
                "select": "*",
                "order": "created_at.asc",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return [_task_row_to_dict(row) for row in rows] if isinstance(rows, list) else []

    async def _post_with_retry_on_schema_or_pk(
        self,
        table: str,
        row: dict[str, Any],
        *,
        extended_cols: set[str] | None = None,
        id_prefix: str = "item",
    ) -> httpx.Response:
        resp = await self._client.post(
            f"{self._rest_url}/{table}",
            json=row,
            headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 400 and extended_cols and any(k in row for k in extended_cols):
            row = {k: v for k, v in row.items() if k not in extended_cols}
            resp = await self._client.post(
                f"{self._rest_url}/{table}",
                json=row,
                headers={"Prefer": "return=representation"},
            )
        if resp.status_code == 409:
            row = {**row, "id": f"{id_prefix}-{uuid4().hex[:12]}"}
            resp = await self._client.post(
                f"{self._rest_url}/{table}",
                json=row,
                headers={"Prefer": "return=representation"},
            )
        return resp

    async def add_for_user(self, user_id: str, task: dict[str, Any]) -> None:
        row = _task_dict_to_row(user_id, task)
        resp = await self._post_with_retry_on_schema_or_pk(
            "workspace_tasks",
            row,
            extended_cols=_EXTENDED_TASK_COLUMNS,
            id_prefix="task",
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows and isinstance(rows[0], dict) and rows[0].get("id"):
            task["id"] = rows[0]["id"]

    async def update_tasks_for_user(
        self,
        user_id: str,
        updates: list[dict[str, Any]],
    ) -> None:
        existing = await self.list_for_user(user_id)
        existing_ids = {t.get("id") for t in existing}
        for update in updates:
            task_id = update.get("id")
            if task_id not in existing_ids:
                raise ValueError(f"Task '{task_id}' was not found.")

        for update in updates:
            task_id = str(update["id"])
            patch_body: dict[str, Any] = {}
            for key, value in update.items():
                if key == "id":
                    continue
                if key == "start":
                    patch_body["start_at"] = _serialize_json_safe(value)
                elif key == "end":
                    patch_body["end_at"] = _serialize_json_safe(value)
                else:
                    patch_body[key] = _serialize_json_safe(value)

            if not patch_body:
                continue

            resp = await self._client.patch(
                f"{self._rest_url}/workspace_tasks",
                params={"id": f"eq.{task_id}", "user_id": f"eq.{user_id}"},
                json=patch_body,
                headers={"Prefer": "return=representation"},
            )
            if resp.status_code == 400 and any(k in patch_body for k in _EXTENDED_TASK_COLUMNS):
                core_patch = _strip_extended_task_cols(patch_body)
                if core_patch:
                    resp = await self._client.patch(
                        f"{self._rest_url}/workspace_tasks",
                        params={"id": f"eq.{task_id}", "user_id": f"eq.{user_id}"},
                        json=core_patch,
                        headers={"Prefer": "return=representation"},
                    )
            resp.raise_for_status()

    async def delete_for_user(self, user_id: str, task_id: str) -> bool:
        resp = await self._client.delete(
            f"{self._rest_url}/workspace_tasks",
            params={"id": f"eq.{task_id}", "user_id": f"eq.{user_id}"},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return isinstance(rows, list) and len(rows) > 0

    async def list_routines_for_user(self, user_id: str) -> list[dict[str, Any]]:
        resp = await self._client.get(
            f"{self._rest_url}/workspace_routines",
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,title,days,start_time,end_time,created_at",
                "order": "created_at.asc",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return list(rows) if isinstance(rows, list) else []

    async def add_routine_for_user(self, user_id: str, routine: dict[str, Any]) -> None:
        row = {
            "id": routine.get("id") or f"routine-{uuid4().hex[:12]}",
            "user_id": user_id,
            "title": routine["title"],
            "days": list(routine.get("days") or []),
            "start_time": routine["start_time"],
            "end_time": routine["end_time"],
            "created_at": datetime.now(UTC).isoformat(),
        }
        resp = await self._post_with_retry_on_schema_or_pk(
            "workspace_routines",
            row,
            id_prefix="routine",
        )
        resp.raise_for_status()

    async def delete_routine_for_user(self, user_id: str, routine_id: str) -> bool:
        resp = await self._client.delete(
            f"{self._rest_url}/workspace_routines",
            params={"id": f"eq.{routine_id}", "user_id": f"eq.{user_id}"},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return isinstance(rows, list) and len(rows) > 0

    async def list_memories_for_user(self, user_id: str) -> list[dict[str, Any]]:
        resp = await self._client.get(
            f"{self._rest_url}/workspace_memories",
            params={
                "user_id": f"eq.{user_id}",
                "select": "*",
                "order": "created_at.desc",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return list(rows) if isinstance(rows, list) else []

    async def add_memory_for_user(
        self,
        user_id: str,
        memory: dict[str, Any],
    ) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        record: dict[str, Any] = {
            "id": memory.get("id") or f"mem-{uuid4().hex[:10]}",
            "user_id": user_id,
            "category": memory.get("category", "Preferences"),
            "text": memory["text"],
            "created_at": memory.get("created_at") or now_iso,
        }
        for opt_col in _EXTENDED_MEMORY_COLUMNS:
            if opt_col in memory and memory[opt_col] is not None:
                record[opt_col] = _serialize_json_safe(memory[opt_col])

        resp = await self._post_with_retry_on_schema_or_pk(
            "workspace_memories",
            record,
            extended_cols=_EXTENDED_MEMORY_COLUMNS,
            id_prefix="mem",
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            merged = {**record, **rows[0]}
            return {k: v for k, v in merged.items() if k != "user_id"}
        return {k: v for k, v in record.items() if k != "user_id"}

    async def update_memory_for_user(
        self,
        user_id: str,
        memory_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        patch_body = {
            k: _serialize_json_safe(v)
            for k, v in updates.items()
            if k not in ("id", "user_id")
        }
        patch_body["updated_at"] = datetime.now(UTC).isoformat()
        resp = await self._client.patch(
            f"{self._rest_url}/workspace_memories",
            params={"id": f"eq.{memory_id}", "user_id": f"eq.{user_id}"},
            json=patch_body,
            headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 400 and any(k in patch_body for k in _EXTENDED_MEMORY_COLUMNS):
            core_patch = {k: v for k, v in patch_body.items() if k not in _EXTENDED_MEMORY_COLUMNS}
            if core_patch:
                resp = await self._client.patch(
                    f"{self._rest_url}/workspace_memories",
                    params={"id": f"eq.{memory_id}", "user_id": f"eq.{user_id}"},
                    json=core_patch,
                    headers={"Prefer": "return=representation"},
                )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return {k: v for k, v in rows[0].items() if k != "user_id"}
        return None

    async def delete_memory_for_user(self, user_id: str, memory_id: str) -> bool:
        resp = await self._client.delete(
            f"{self._rest_url}/workspace_memories",
            params={"id": f"eq.{memory_id}", "user_id": f"eq.{user_id}"},
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return isinstance(rows, list) and len(rows) > 0

    async def list_activities_for_user(self, user_id: str) -> list[dict[str, Any]]:
        resp = await self._client.get(
            f"{self._rest_url}/workspace_activities",
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,agent,text,created_at",
                "order": "created_at.desc",
                "limit": "100",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return list(rows) if isinstance(rows, list) else []

    async def add_activity_for_user(
        self,
        user_id: str,
        *,
        agent: str,
        text: str,
    ) -> dict[str, Any]:
        entry = {
            "id": f"act-{uuid4().hex[:10]}",
            "user_id": user_id,
            "agent": agent,
            "text": text,
            "created_at": datetime.now(UTC).isoformat(),
        }
        resp = await self._post_with_retry_on_schema_or_pk(
            "workspace_activities",
            entry,
            id_prefix="act",
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return {k: v for k, v in rows[0].items() if k != "user_id"}
        return {k: v for k, v in entry.items() if k != "user_id"}

    async def save_sunny_proposal(
        self,
        proposal_id: str,
        *,
        owner_id: str,
        plan: dict[str, Any],
        requires_approval: bool = True,
        applied: bool = False,
        status: str = "pending",
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        row = {
            "proposal_id": proposal_id,
            "owner_id": owner_id,
            "plan": _serialize_json_safe(plan),
            "requires_approval": requires_approval,
            "applied": applied,
            "status": status,
            "created_at": now,
            "updated_at": now,
        }
        resp = await self._client.post(
            f"{self._rest_url}/sunny_proposals",
            json=row,
            headers={
                "Prefer": "resolution=merge-duplicates,return=representation",
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return dict(rows[0]) if isinstance(rows, list) and rows else row

    async def get_sunny_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        resp = await self._client.get(
            f"{self._rest_url}/sunny_proposals",
            params={"proposal_id": f"eq.{proposal_id}", "select": "*"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return dict(rows[0]) if isinstance(rows, list) and rows else None

    async def resolve_sunny_proposal(
        self,
        proposal_id: str,
        *,
        status: str,
        applied: bool,
    ) -> dict[str, Any] | None:
        resp = await self._client.patch(
            f"{self._rest_url}/sunny_proposals",
            params={"proposal_id": f"eq.{proposal_id}"},
            json={
                "status": status,
                "applied": applied,
                "updated_at": datetime.now(UTC).isoformat(),
            },
            headers={"Prefer": "return=representation"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return dict(rows[0]) if isinstance(rows, list) and rows else None
