"""Deterministic scheduling rules adapted from the original MOKI prototype."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4


class TaskScheduler:
    """In-memory scheduling engine. Persistence belongs to the backend storage layer."""

    VALID_PRIORITIES = {"P0", "P1", "P2"}

    def __init__(self, initial_tasks: list[dict[str, Any]] | None = None) -> None:
        self.tasks: list[dict[str, Any]] = []
        for raw in initial_tasks or []:
            task = dict(raw)
            if not task.get("id"):
                task["id"] = self._next_id()
            task.setdefault("status", "pending")
            if task.get("priority") not in self.VALID_PRIORITIES:
                task["priority"] = self.compute_priority(task.get("deadline"))
            self.tasks.append(task)

    def _next_id(self) -> str:
        while True:
            candidate = f"task-{uuid4().hex[:12]}"
            if all(task.get("id") != candidate for task in self.tasks):
                return candidate

    @staticmethod
    def _parse_dt(value: str | None) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Datetime values must be ISO-8601 strings.")
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid ISO-8601 datetime: {value!r}.") from exc

    @staticmethod
    def _align_timezones(left: datetime, right: datetime) -> tuple[datetime, datetime]:
        if (left.utcoffset() is None) == (right.utcoffset() is None):
            return left, right
        if left.utcoffset() is None:
            return left.replace(tzinfo=right.tzinfo), right
        return left, right.replace(tzinfo=left.tzinfo)

    @staticmethod
    def _ensure_compatible_timezones(left: datetime, right: datetime) -> None:
        if (left.utcoffset() is None) != (right.utcoffset() is None):
            raise ValueError("All compared datetimes must either include timezone offsets or omit them.")

    def compute_priority(self, deadline_iso: str | None, now: datetime | None = None) -> str:
        deadline = self._parse_dt(deadline_iso)
        if deadline is None:
            return "P2"
        reference = now or datetime.now(deadline.tzinfo)
        deadline, reference = self._align_timezones(deadline, reference)
        hours_left = (deadline - reference).total_seconds() / 3600
        if hours_left <= 24:
            return "P0"
        if hours_left <= 72:
            return "P1"
        return "P2"

    def find_clashes(self, start_iso: str, end_iso: str, ignore_task_id: str | None = None) -> list[dict[str, Any]]:
        start, end = self._parse_dt(start_iso), self._parse_dt(end_iso)
        if start is None or end is None or end <= start:
            raise ValueError("Task end must be strictly after task start.")
        clashes = []
        for task in self.tasks:
            if task.get("id") == ignore_task_id or task.get("status") == "completed":
                continue
            try:
                task_start, task_end = self._parse_dt(task.get("start")), self._parse_dt(task.get("end"))
            except ValueError:
                continue
            if task_start is None or task_end is None:
                continue
            cmp_start, cmp_task_start = self._align_timezones(start, task_start)
            cmp_end, cmp_task_end = self._align_timezones(end, task_end)
            if cmp_start < cmp_task_end and cmp_end > cmp_task_start:
                clashes.append({
                    "task_id": task.get("id"), "title": task.get("title", "Untitled task"),
                    "start": task.get("start"), "end": task.get("end"),
                    "priority": task.get("priority", "P2"), "deadline": task.get("deadline"),
                })
        return clashes

    def add_task(self, title: str, start_iso: str, end_iso: str, deadline_iso: str | None = None,
                 force_on_clash: bool = False, now: datetime | None = None) -> dict[str, Any]:
        clean_title = title.strip() if isinstance(title, str) else ""
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        clashes = self.find_clashes(start_iso, end_iso)
        priority = self.compute_priority(deadline_iso, now)
        if clashes and not force_on_clash:
            return {"status": "clash", "message": f"Found {len(clashes)} clash(es).",
                    "proposed_task": {"title": clean_title, "start": start_iso, "end": end_iso,
                                      "deadline": deadline_iso, "priority": priority}, "clashes": clashes}
        task = {"id": self._next_id(), "title": clean_title, "start": start_iso, "end": end_iso,
                "deadline": deadline_iso, "priority": priority, "status": "pending"}
        self.tasks.append(task)
        return {"status": "added", "task": task, "clashes": clashes}

    def delete_task(self, task_id: str) -> dict[str, Any]:
        for index, task in enumerate(self.tasks):
            if task.get("id") == task_id:
                return {"status": "deleted", "task": self.tasks.pop(index)}
        return {"status": "not_found", "task_id": task_id}

    def list_tasks(self) -> list[dict[str, Any]]:
        return sorted(self.tasks, key=lambda task: (task.get("start") or "", task.get("id") or ""))
