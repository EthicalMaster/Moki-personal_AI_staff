
"""Orchestration service for Sunny's weekly planning agent."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from app.agents.scheduling.weekly_planner import WeeklyPlanner
from app.storage.interfaces import ProfileStore, TaskRepository


def _to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return str(value)


class SunnyRunner:
    """Creates weekly plans and applies them only after user approval."""

    def __init__(
        self,
        task_repository: TaskRepository,
        planner: WeeklyPlanner | None = None,
        notification_callback: Callable[..., Awaitable[None]] | None = None,
        profile_store: ProfileStore | None = None,
    ) -> None:
        self._tasks = task_repository
        self._planner = planner or WeeklyPlanner()
        self._notify = notification_callback
        self._profiles = profile_store
        self._pending: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    def set_notification_callback(
        self, callback: Callable[..., Awaitable[None]] | None
    ) -> None:
        """Attach or update the async notification callback."""
        self._notify = callback

    async def create_weekly_plan(
        self,
        owner_id: str,
        start_date: date | None = None,
    ) -> dict[str, Any]:
        """Generate a weekly plan without changing existing tasks."""

        tasks = await self._tasks.list_for_user(owner_id)
        routines = await self._tasks.list_routines_for_user(owner_id)

        active_planner = self._planner
        schedule_style = "balanced"
        if self._profiles is not None:
            profile = await self._profiles.get_profile(owner_id)
            if profile is not None:
                sunny_prefs = profile.agent_preferences.sunny
                schedule_style = sunny_prefs.schedule_style
                try:
                    active_planner = WeeklyPlanner(
                        planning_start=sunny_prefs.work_start,
                        planning_end=sunny_prefs.work_end,
                    )
                except ValueError:
                    active_planner = self._planner

        plan = active_planner.build_week_plan(
            tasks=tasks,
            routines=routines,
            start_date=start_date,
        )
        plan["schedule_style"] = schedule_style

        proposal_id = f"sunny-{uuid4().hex}"

        proposal = {
            "proposal_id": proposal_id,
            "owner_id": owner_id,
            "plan": plan,
            "requires_approval": True,
            "applied": False,
        }

        async with self._lock:
            self._pending[proposal_id] = proposal

        if hasattr(self._tasks, "save_sunny_proposal"):
            await self._tasks.save_sunny_proposal(
                proposal_id,
                owner_id=owner_id,
                plan=plan,
                requires_approval=True,
                applied=False,
                status="pending",
            )

        if hasattr(self._tasks, "add_activity_for_user"):
            await self._tasks.add_activity_for_user(
                owner_id,
                agent="planner",
                text=f"Generated weekly plan ({plan['week_start']} to {plan['week_end']}) awaiting approval",
            )

        if self._notify is not None:
            await self._notify(
                user_id=owner_id,
                notif_type="approval_required",
                title="Weekly plan ready for review",
                message=f"Sunny prepared your plan for {plan['week_start']} to {plan['week_end']}.",
                dedupe_key=f"approval_required:sunny:{proposal_id}",
                metadata={"proposal_id": proposal_id, "agent": "sunny"},
            )

        return {
            key: value
            for key, value in proposal.items()
            if key != "owner_id"
        }

    async def handle_approval(
        self,
        owner_id: str,
        proposal_id: str,
        decision: str,
    ) -> dict[str, Any]:
        """Apply or reject a weekly plan proposal."""

        if decision not in {"approve", "reject"}:
            raise ValueError("Decision must be 'approve' or 'reject'.")

        async with self._lock:
            proposal = self._pending.get(proposal_id)
            if proposal is None and hasattr(self._tasks, "get_sunny_proposal"):
                proposal = await self._tasks.get_sunny_proposal(proposal_id)

            if proposal is None or proposal.get("status", "pending") != "pending":
                raise ValueError(
                    "Weekly plan proposal was not found or has expired."
                )

            if proposal["owner_id"] != owner_id:
                raise PermissionError(
                    "You cannot approve another user's plan."
                )

            if decision == "reject":
                self._pending.pop(proposal_id, None)
                if hasattr(self._tasks, "resolve_sunny_proposal"):
                    await self._tasks.resolve_sunny_proposal(
                        proposal_id,
                        status="rejected",
                        applied=False,
                    )
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="planner",
                        text="Rejected weekly plan proposal",
                    )

                return {
                    "proposal_id": proposal_id,
                    "status": "rejected",
                    "applied": False,
                }

            plan = proposal["plan"]
            scheduled_tasks = plan.get("scheduled_tasks", [])

            updates = []
            for task in scheduled_tasks:
                start_iso = _to_iso(task.get("start"))
                end_iso = _to_iso(task.get("end"))
                if task.get("id") and start_iso is not None and end_iso is not None:
                    updates.append(
                        {
                            "id": task["id"],
                            "start": start_iso,
                            "end": end_iso,
                        }
                    )

            if updates:
                await self._tasks.update_tasks_for_user(
                    owner_id,
                    updates,
                )

            self._pending.pop(proposal_id, None)
            if hasattr(self._tasks, "resolve_sunny_proposal"):
                await self._tasks.resolve_sunny_proposal(
                    proposal_id,
                    status="approved",
                    applied=True,
                )

        if hasattr(self._tasks, "add_activity_for_user"):
            await self._tasks.add_activity_for_user(
                owner_id,
                agent="planner",
                text=f"Applied weekly plan ({len(updates)} task(s) scheduled)",
            )

        if self._notify is not None:
            await self._notify(
                user_id=owner_id,
                notif_type="schedule_updated",
                title="Weekly plan applied",
                message=f"Sunny scheduled {len(updates)} task(s) into your week.",
                dedupe_key=f"schedule_updated:sunny:{proposal_id}",
                metadata={"proposal_id": proposal_id, "updated_tasks": len(updates)},
            )

        return {
            "proposal_id": proposal_id,
            "status": "approved",
            "applied": True,
            "updated_tasks": len(updates),
        }
