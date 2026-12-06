
"""Orchestration service for Sunny's weekly planning agent."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.agents.scheduling.weekly_planner import WeeklyPlanner
from app.services.ai_provider import AIProviderService
from app.services.org_mail import (
    extract_schedule_items_from_notifications,
    extract_schedule_items_from_org_sources,
    validate_organizational_email,
)
from app.storage.interfaces import NotificationStore, ProfileStore, TaskRepository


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
        ai_provider: AIProviderService | None = None,
        notification_store: NotificationStore | None = None,
    ) -> None:
        self._tasks = task_repository
        self._planner = planner or WeeklyPlanner()
        self._notify = notification_callback
        self._profiles = profile_store
        self._ai_provider = ai_provider
        self._notifications_store = notification_store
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
        *,
        horizon_days: int = 7,
        rolling: bool = False,
        allow_polite_empty: bool = False,
    ) -> dict[str, Any]:
        """Generate a schedule proposal from workspace deadlines + last 7 days' notifications."""

        tasks = await self._tasks.list_for_user(owner_id)
        routines = await self._tasks.list_routines_for_user(owner_id)

        # Also inspect the most recent 7 days of notifications for actionable deadlines
        notif_candidates: list[dict[str, Any]] = []
        if self._notifications_store is not None:
            recent_notifs = await self._notifications_store.list_notifications(owner_id, limit=30)
            notif_items = await extract_schedule_items_from_notifications(
                notifications=recent_notifs,
                existing_tasks=tasks,
                ai_provider=self._ai_provider,
            )
            for item in notif_items:
                task_id = f"task-{uuid4().hex[:10]}"
                start_iso = _to_iso(item.get("start"))
                end_iso = _to_iso(item.get("end"))
                if start_iso and end_iso:
                    notif_candidates.append(
                        {
                            "id": task_id,
                            "title": item["title"],
                            "priority": item.get("priority", "P1"),
                            "task_type": "fixed",
                            "status": "pending",
                            "start": start_iso,
                            "end": end_iso,
                            "duration_minutes": int(item.get("duration_minutes") or 60),
                            "date": start_iso[:10],
                            "deadline": _to_iso(item.get("deadline")),
                            "source_subject": item.get("source_subject"),
                            "is_new": True,
                        }
                    )
                else:
                    notif_candidates.append(
                        {
                            "id": task_id,
                            "title": item["title"],
                            "priority": item.get("priority", "P1"),
                            "task_type": "flexible",
                            "status": "pending",
                            "duration_minutes": int(item.get("duration_minutes") or 60),
                            "deadline": _to_iso(item.get("deadline")),
                            "source_subject": item.get("source_subject"),
                            "is_new": True,
                        }
                    )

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

        combined_tasks = [*tasks, *notif_candidates]
        plan = active_planner.build_week_plan(
            tasks=combined_tasks,
            routines=routines,
            start_date=start_date,
            horizon_days=horizon_days,
            rolling=rolling,
        )
        new_fixed_ids = {t["id"] for t in notif_candidates if t.get("task_type") == "fixed"}
        planned_ids = {t.get("id") for t in plan.get("scheduled_tasks", [])}
        new_flex_ids = {t["id"] for t in notif_candidates if t.get("task_type") == "flexible"}
        for item in plan.get("scheduled_tasks", []):
            if item.get("id") in new_flex_ids:
                item["is_new"] = True
        for fixed_notif in notif_candidates:
            if fixed_notif["id"] in new_fixed_ids and fixed_notif["id"] not in planned_ids:
                plan.setdefault("scheduled_tasks", []).append(fixed_notif)

        plan["schedule_style"] = schedule_style
        plan["notification_deadlines_found"] = len(notif_candidates)

        if allow_polite_empty and len(plan.get("scheduled_tasks", [])) == 0:
            unscheduled = plan.get("unscheduled_tasks", [])
            if unscheduled:
                titles = ", ".join(u.get("title", "task") for u in unscheduled[:3])
                polite_msg = (
                    f"I checked {plan['week_start']} to {plan['week_end']} and your recent notifications, "
                    f"but couldn't fit {titles} without conflicting with protected routines or past deadlines."
                )
            else:
                polite_msg = (
                    f"I checked your tasks and the last 7 days of notifications across {plan['week_start']} to {plan['week_end']} — "
                    "no unscheduled deadlines need a calendar block right now, so I kept your schedule calm and open."
                )
            return {
                "proposal_id": None,
                "plan": plan,
                "requires_approval": False,
                "applied": False,
                "nothing_to_schedule": True,
                "polite_message": polite_msg,
                "notification_deadlines_found": len(notif_candidates),
            }

        proposal_id = f"sunny-{uuid4().hex}"

        proposal = {
            "proposal_id": proposal_id,
            "owner_id": owner_id,
            "plan": plan,
            "requires_approval": True,
            "applied": False,
            "nothing_to_schedule": False,
            "notification_deadlines_found": len(notif_candidates),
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

    async def create_org_email_proposal(
        self,
        *,
        owner_id: str,
        messages: list[dict[str, str]],
        ics_or_notice_text: str = "",
        start_date: date | None = None,
    ) -> dict[str, Any]:
        """Generate a Sunny weekly proposal from verified student/organizational emails ONLY."""
        if self._profiles is None:
            raise ValueError("Profile store is required for organizational email verification.")

        profile = await self._profiles.get_or_create_profile(owner_id)
        work_email = profile.integration_permissions.work_email
        if not work_email:
            raise ValueError(
                "Connect a verified student (.edu/.ac) or organizational (@company) email before running Sunny email proposals."
            )
        verified_email, email_kind = validate_organizational_email(work_email)

        existing_tasks = await self._tasks.list_for_user(owner_id)
        routines = await self._tasks.list_routines_for_user(owner_id)
        extracted_items, filtered_personal_count = await extract_schedule_items_from_org_sources(
            messages=messages,
            ics_or_notice_text=ics_or_notice_text,
            connected_email=verified_email,
            existing_tasks=existing_tasks,
            ai_provider=self._ai_provider,
        )

        new_fixed_scheduled: list[dict[str, Any]] = []
        new_flexible_candidates: list[dict[str, Any]] = []

        for item in extracted_items:
            task_id = f"task-{uuid4().hex[:10]}"
            start_iso = _to_iso(item.get("start"))
            end_iso = _to_iso(item.get("end"))
            if start_iso and end_iso:
                new_fixed_scheduled.append(
                    {
                        "id": task_id,
                        "title": item["title"],
                        "priority": item.get("priority", "P1"),
                        "start": start_iso,
                        "end": end_iso,
                        "duration_minutes": int(item.get("duration_minutes") or 60),
                        "date": start_iso[:10],
                        "deadline": _to_iso(item.get("deadline")),
                        "source_subject": item.get("source_subject"),
                        "is_new": True,
                    }
                )
            else:
                new_flexible_candidates.append(
                    {
                        "id": task_id,
                        "title": item["title"],
                        "priority": item.get("priority", "P1"),
                        "task_type": "flexible",
                        "status": "pending",
                        "duration_minutes": int(item.get("duration_minutes") or 60),
                        "deadline": _to_iso(item.get("deadline")),
                        "source_subject": item.get("source_subject"),
                        "is_new": True,
                    }
                )

        anchor_date = start_date
        if anchor_date is None and new_fixed_scheduled:
            try:
                anchor_date = date.fromisoformat(str(new_fixed_scheduled[0]["date"]))
            except ValueError:
                anchor_date = None
        if anchor_date is None:
            anchor_date = datetime.now().astimezone().date()

        combined_tasks = [*existing_tasks, *new_fixed_scheduled, *new_flexible_candidates]
        plan = self._planner.build_week_plan(
            tasks=combined_tasks,
            routines=routines,
            start_date=anchor_date,
        )

        # Attach new fixed institutional events directly into proposed scheduled_tasks cleanly.
        existing_planned_ids = {t.get("id") for t in plan.get("scheduled_tasks", [])}
        new_candidate_ids = {t["id"] for t in new_flexible_candidates}
        for item in plan.get("scheduled_tasks", []):
            if item.get("id") in new_candidate_ids:
                item["is_new"] = True
        for fixed_item in new_fixed_scheduled:
            if fixed_item["id"] not in existing_planned_ids:
                plan.setdefault("scheduled_tasks", []).append(fixed_item)

        plan["schedule_style"] = profile.agent_preferences.sunny.schedule_style
        plan["source_email"] = verified_email
        plan["work_email_kind"] = email_kind
        plan["filtered_personal_count"] = filtered_personal_count

        if len(extracted_items) == 0 or len(plan.get("scheduled_tasks", [])) == 0:
            if filtered_personal_count > 0 and len(extracted_items) == 0:
                polite_msg = (
                    f"Only personal mail was detected ({filtered_personal_count} item(s) blocked by your privacy policy), "
                    f"so nothing from {verified_email} needed to be added to your schedule."
                )
            else:
                polite_msg = (
                    f"I checked your {email_kind} notice from {verified_email} — it looks informational with no concrete deadline or time slot worth cluttering your calendar!"
                )
            return {
                "proposal_id": None,
                "plan": plan,
                "requires_approval": False,
                "applied": False,
                "nothing_to_schedule": True,
                "polite_message": polite_msg,
                "source_email": verified_email,
                "work_email_kind": email_kind,
                "filtered_personal_count": filtered_personal_count,
            }

        proposal_id = f"sunny-{uuid4().hex}"
        proposal = {
            "proposal_id": proposal_id,
            "owner_id": owner_id,
            "plan": plan,
            "requires_approval": True,
            "applied": False,
            "source_email": verified_email,
            "work_email_kind": email_kind,
            "filtered_personal_count": filtered_personal_count,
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
                text=(
                    f"Sunny analyzed {email_kind} mail ({verified_email}); "
                    f"blocked {filtered_personal_count} personal item(s), proposed {len(plan.get('scheduled_tasks', []))} slot(s)"
                ),
            )

        if self._notify is not None:
            await self._notify(
                user_id=owner_id,
                notif_type="approval_required",
                title="Institutional schedule proposal ready",
                message=(
                    f"Sunny filtered {filtered_personal_count} personal item(s) and proposed "
                    f"{len(plan.get('scheduled_tasks', []))} schedule block(s) from {verified_email}."
                ),
                dedupe_key=f"approval_required:sunny:{proposal_id}",
                metadata={"proposal_id": proposal_id, "agent": "sunny"},
            )

        return {k: v for k, v in proposal.items() if k != "owner_id"}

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

            existing = await self._tasks.list_for_user(owner_id)
            existing_ids = {t.get("id") for t in existing if t.get("id")}

            updates = []
            created_count = 0
            for task in scheduled_tasks:
                start_iso = _to_iso(task.get("start"))
                end_iso = _to_iso(task.get("end"))
                task_id = task.get("id")
                if not task_id or start_iso is None or end_iso is None:
                    continue
                if task.get("is_new") and task_id not in existing_ids:
                    await self._tasks.add_for_user(
                        owner_id,
                        {
                            "id": task_id,
                            "title": task.get("title") or "Institutional Event",
                            "note": task.get("source_subject"),
                            "start": start_iso,
                            "end": end_iso,
                            "duration_minutes": int(task.get("duration_minutes") or 60),
                            "deadline": _to_iso(task.get("deadline")),
                            "priority": task.get("priority") or "P1",
                            "task_type": "fixed",
                            "agent": "planner",
                            "status": "pending",
                            "created_at": datetime.now(UTC).isoformat(),
                        },
                    )
                    created_count += 1
                elif task_id in existing_ids:
                    updates.append(
                        {
                            "id": task_id,
                            "start": start_iso,
                            "end": end_iso,
                        }
                    )

            if updates:
                await self._tasks.update_tasks_for_user(
                    owner_id,
                    updates,
                )

            applied_total = len(updates) + created_count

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
                text=f"Applied weekly plan ({applied_total} task(s) scheduled)",
            )

        if self._notify is not None:
            await self._notify(
                user_id=owner_id,
                notif_type="schedule_updated",
                title="Weekly plan applied",
                message=f"Sunny scheduled {applied_total} task(s) into your week.",
                dedupe_key=f"schedule_updated:sunny:{proposal_id}",
                metadata={"proposal_id": proposal_id, "updated_tasks": applied_total},
            )

        return {
            "proposal_id": proposal_id,
            "status": "approved",
            "applied": True,
            "updated_tasks": applied_total,
        }
