
import asyncio
from typing import Any


class InMemoryTaskRepository:
    """Per-user demo repository shared across MOKI agents."""

    def __init__(self) -> None:
        self._tasks: dict[str, list[dict[str, Any]]] = {}
        self._routines: dict[str, list[dict[str, Any]]] = {}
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
