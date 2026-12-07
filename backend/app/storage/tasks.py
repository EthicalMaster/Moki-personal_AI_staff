"""In-memory workspace repository for tasks, routines, memories, and activity."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4


def _serialize_json_safe(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _serialize_json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_json_safe(item) for item in value]
    return value


class InMemoryTaskRepository:
    """Per-user repository shared across MOKI agents and workspace APIs."""

    def __init__(self) -> None:
        self._tasks: dict[str, list[dict[str, Any]]] = {}
        self._routines: dict[str, list[dict[str, Any]]] = {}
        self._memories: dict[str, list[dict[str, Any]]] = {}
        self._activities: dict[str, list[dict[str, Any]]] = {}
        self._sunny_proposals: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            return [dict(task) for task in self._tasks.get(user_id, [])]

    async def add_for_user(self, user_id: str, task: dict[str, Any]) -> None:
        async with self._lock:
            self._tasks.setdefault(user_id, []).append(dict(task))

    async def update_tasks_for_user(
        self,
        user_id: str,
        updates: list[dict[str, Any]],
    ) -> None:
        """Update existing tasks by ID without replacing unrelated fields."""
        async with self._lock:
            tasks = self._tasks.get(user_id, [])
            task_map = {
                task.get("id"): task
                for task in tasks
                if task.get("id") is not None
            }

            for update in updates:
                task_id = update.get("id")
                if task_id not in task_map:
                    raise ValueError(f"Task '{task_id}' was not found.")

            for update in updates:
                task_id = update["id"]
                task_map[task_id].update(update)

    async def delete_for_user(self, user_id: str, task_id: str) -> bool:
        async with self._lock:
            tasks = self._tasks.get(user_id, [])
            for index, task in enumerate(tasks):
                if task.get("id") == task_id:
                    del tasks[index]
                    return True
            return False

    async def list_routines_for_user(self, user_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            return [dict(routine) for routine in self._routines.get(user_id, [])]

    async def add_routine_for_user(
        self,
        user_id: str,
        routine: dict[str, Any],
    ) -> None:
        async with self._lock:
            self._routines.setdefault(user_id, []).append(dict(routine))

    async def delete_routine_for_user(
        self,
        user_id: str,
        routine_id: str,
    ) -> bool:
        async with self._lock:
            routines = self._routines.get(user_id, [])
            for index, routine in enumerate(routines):
                if routine.get("id") == routine_id:
                    del routines[index]
                    return True
            return False

    async def list_memories_for_user(self, user_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            return [dict(memory) for memory in self._memories.get(user_id, [])]

    async def add_memory_for_user(
        self,
        user_id: str,
        memory: dict[str, Any],
    ) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        record = dict(memory)
        record.setdefault("id", f"mem-{uuid4().hex[:10]}")
        record.setdefault("category", "Preferences")
        record.setdefault("memory_category", "profile")
        record.setdefault("source_type", "user_explicit")
        record.setdefault("confidence", "confirmed")
        record.setdefault("agent_access", ["moki", "scout", "sunny", "pip", "echo", "sage"])
        record.setdefault("created_at", now_iso)
        record.setdefault("updated_at", now_iso)
        async with self._lock:
            self._memories.setdefault(user_id, []).insert(0, record)
            return dict(record)

    async def update_memory_for_user(
        self,
        user_id: str,
        memory_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        async with self._lock:
            memories = self._memories.get(user_id, [])
            for memory in memories:
                if memory.get("id") == memory_id:
                    for key, value in updates.items():
                        if key != "id":
                            memory[key] = value
                    memory["updated_at"] = datetime.now(UTC).isoformat()
                    return dict(memory)
            return None

    async def delete_memory_for_user(self, user_id: str, memory_id: str) -> bool:
        async with self._lock:
            memories = self._memories.get(user_id, [])
            for index, memory in enumerate(memories):
                if memory.get("id") == memory_id:
                    del memories[index]
                    return True
            return False

    async def list_activities_for_user(self, user_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            return [dict(item) for item in self._activities.get(user_id, [])]

    async def add_activity_for_user(
        self,
        user_id: str,
        *,
        agent: str,
        text: str,
    ) -> dict[str, Any]:
        entry = {
            "id": f"act-{uuid4().hex[:10]}",
            "agent": agent,
            "text": text,
            "created_at": datetime.now(UTC).isoformat(),
        }
        async with self._lock:
            entries = self._activities.setdefault(user_id, [])
            entries.insert(0, entry)
            if len(entries) > 100:
                del entries[100:]
            return dict(entry)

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
        record = {
            "proposal_id": proposal_id,
            "owner_id": owner_id,
            "plan": _serialize_json_safe(plan),
            "requires_approval": requires_approval,
            "applied": applied,
            "status": status,
        }
        async with self._lock:
            self._sunny_proposals[proposal_id] = record
            return dict(record)

    async def get_sunny_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        async with self._lock:
            rec = self._sunny_proposals.get(proposal_id)
            return dict(rec) if rec is not None else None

    async def resolve_sunny_proposal(
        self,
        proposal_id: str,
        *,
        status: str,
        applied: bool,
    ) -> dict[str, Any] | None:
        async with self._lock:
            rec = self._sunny_proposals.get(proposal_id)
            if rec is None:
                return None
            rec["status"] = status
            rec["applied"] = applied
            return dict(rec)
