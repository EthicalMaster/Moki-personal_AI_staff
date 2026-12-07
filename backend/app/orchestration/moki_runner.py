"""MOKI RunRunner connecting the runs API to Moki orchestration and Pip/Sunny scheduling."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
import inspect
import json
import logging
import os
from typing import Any, Protocol
from uuid import uuid4

from app.agents.echo import EchoAgent
from app.agents.scheduling import TaskScheduler, resolve_clash_flow
from app.agents.scout import ScoutAgent
from app.api.schemas import ApprovalDecision
from app.orchestration.contracts import SpecialistResult
from app.orchestration.coordinator import MokiCoordinator
from app.orchestration.sunny_runner import SunnyRunner
from app.services.ai_provider import AIProviderService
from app.services.reliability import sanitize_user_facing_error
from app.storage.interfaces import ApprovalConflictError, ProfileStore, RunStore
from app.storage.tasks import InMemoryTaskRepository

logger = logging.getLogger(__name__)


class TaskRequestExtractor(Protocol):
    def extract(self, message: str) -> dict[str, Any]: ...


class TaskRepository(Protocol):
    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]: ...
    async def add_for_user(self, user_id: str, task: dict[str, Any]) -> None: ...


_FIXED_TASK_TYPE_SYNONYMS = frozenset({
    "fixed",
    "fix",
    "scheduled",
    "event",
    "meeting",
    "appointment",
    "calendar",
    "time_block",
    "timed",
    "specific",
})
_FLEXIBLE_TASK_TYPE_SYNONYMS = frozenset({
    "flexible",
    "flex",
    "deadline",
    "todo",
    "task",
    "unscheduled",
    "anytime",
})


def _normalize_task_type(
    raw_task_type: Any,
    *,
    start: Any = None,
    end: Any = None,
    duration_minutes: Any = None,
    deadline: Any = None,
) -> str:
    if isinstance(raw_task_type, str):
        cleaned = raw_task_type.strip().lower().replace("-", "_").replace(" ", "_")
        if cleaned in _FIXED_TASK_TYPE_SYNONYMS:
            return "fixed"
        if cleaned in _FLEXIBLE_TASK_TYPE_SYNONYMS:
            return "flexible"
    if start is not None or end is not None:
        return "fixed"
    if deadline is not None or (isinstance(duration_minutes, int) and not isinstance(duration_minutes, bool) and duration_minutes > 0):
        return "flexible"
    return "fixed"


def _coerce_duration_minutes(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lstrip("+-").isdigit():
            return int(stripped)
    return None


def _parse_iso_datetime_or_none(value: Any) -> str | None:
    if value is None or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return cleaned
    except ValueError:
        return None


def _extract_json_object(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        cleaned = cleaned[start_idx : end_idx + 1]
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Extractor returned non-object JSON.")
    return data


class GeminiTaskRequestExtractor:
    """Extract one task via shared AIProviderService; never invent dates or times."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-3.5-flash-lite",
        ai_provider: AIProviderService | None = None,
    ) -> None:
        self._api_key = api_key or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        self._model = model
        self._ai_provider = ai_provider or AIProviderService(
            groq_api_key=os.getenv("GROQ_API_KEY"),
            google_api_key=self._api_key,
            gemini_model=model,
            timeout_seconds=30.0,
        )

    def extract(
        self,
        message: str,
        *,
        existing_tasks: list[dict[str, Any]] | None = None,
        recent_conversation: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not self._ai_provider.is_configured():
            raise RuntimeError(
                "No AI provider is configured for task extraction. Set GROQ_API_KEY or GOOGLE_API_KEY."
            )

        current_datetime = datetime.now().astimezone().isoformat(timespec="seconds")

        system_prompt = (
            "Extract exactly one task scheduling, editing, query, or modification request from the conversation. "
            "Return JSON only (no markdown fences) with these exact fields: action, target_task_id, "
            "target_title, title, priority, note, start, end, duration_minutes, deadline, task_type, missing_fields, question. "
            "Allowed action values: 'add' (create a new task), 'reschedule' (move/shift/update date, time, "
            "duration, or deadline of an existing task), 'edit' (rename title, change priority P0/P1/P2, duration, or note of an existing task), "
            "'complete' (mark an existing task done), 'reopen' (reopen a completed task), "
            "'delete' (cancel/remove an existing task), 'list' (show pending/incomplete/overdue/upcoming tasks). "
            "Use ISO-8601 datetime strings with timezone offsets for start, end, and deadline. "
            f"Current datetime: {current_datetime}. "
            "User timezone: Asia/Kolkata (IST, UTC+05:30). "
            "Resolve relative dates and pronouns ('it', 'that one', 'this', 'previous task') using current_datetime, existing_tasks, and recent_conversation. "
            "CRITICAL FOR RESCHEDULE: If the user says to shift/move a task to another day 'at the same time' "
            "or says 'I can't finish this today' without a new date, inspect target task's existing start/end in existing_tasks; "
            "if target day is clear keep its exact clock time and duration and shift ONLY the date (set target_task_id and target_title); "
            "if no target day is clear set missing_fields=['start'] and ask one concise question. "
            "For 'edit': set target_task_id/target_title and only the changed fields (priority MUST be 'P0', 'P1', or 'P2' — map high/urgent->P0, medium->P1, low->P2), leave missing_fields=[]. "
            "For 'add': fixed tasks require title, start, end (or start + duration_minutes); flexible tasks require title, duration_minutes, deadline. "
            "task_type MUST be strictly 'fixed', 'flexible', or null — NEVER return any other value such as 'meeting', 'event', or 'task'. "
            "For 'complete', 'reopen', 'delete': require target_task_id or target_title with missing_fields=[]. "
            "For 'list': leave missing_fields=[] and question=null. "
            "NEVER invent or guess dates, times, or task names that aren't explicitly stated in the prompt, existing_tasks, or recent_conversation. "
            "If the user says something vague like 'schedule a meeting for me' without a date/time, set start=null, end=null, task_type='fixed', missing_fields=['start', 'end'], and ask one concise question for the date, time, and duration. "
            "When all required details are available, missing_fields must be an empty list and question must be null."
        )

        prompt_parts = []
        if existing_tasks:
            prompt_parts.append(
                "Existing tasks:\n" + json.dumps(existing_tasks[:20], ensure_ascii=False)
            )
        if recent_conversation:
            prompt_parts.append(
                "Recent conversation turns:\n" + json.dumps(recent_conversation[-6:], ensure_ascii=False)
            )
        prompt_parts.append("Current request:\n" + message)

        result = self._ai_provider.generate_text_sync(
            system_prompt=system_prompt,
            user_prompt="\n\n".join(prompt_parts),
            temperature=0.1,
        )
        data = _extract_json_object(result.text)

        start_iso = _parse_iso_datetime_or_none(data.get("start"))
        end_iso = _parse_iso_datetime_or_none(data.get("end"))
        deadline_iso = _parse_iso_datetime_or_none(data.get("deadline"))
        duration = _coerce_duration_minutes(data.get("duration_minutes"))

        raw_action = str(data.get("action") or "add").strip().lower()
        allowed_actions = ("add", "reschedule", "edit", "complete", "reopen", "delete", "list")
        action = raw_action if raw_action in allowed_actions else "add"

        raw_missing = data.get("missing_fields", [])
        missing_fields = (
            [str(item) for item in raw_missing if item is not None]
            if isinstance(raw_missing, list)
            else []
        )

        task_type = _normalize_task_type(
            data.get("task_type"),
            start=start_iso,
            end=end_iso,
            duration_minutes=duration,
            deadline=deadline_iso,
        )

        return {
            "action": action,
            "target_task_id": data.get("target_task_id"),
            "target_title": data.get("target_title") or data.get("title"),
            "title": data.get("title"),
            "priority": data.get("priority"),
            "note": data.get("note"),
            "start": start_iso,
            "end": end_iso,
            "duration_minutes": duration,
            "deadline": deadline_iso,
            "task_type": task_type,
            "missing_fields": missing_fields,
            "question": data.get("question"),
        }


class MokiRunRunner:
    """RunRunner connecting runs API to Moki orchestration and Pip/Sunny workflows."""

    def __init__(
        self,
        store: RunStore,
        extractor: TaskRequestExtractor | None = None,
        task_repository: TaskRepository | None = None,
        step_timeout_seconds: float = 45.0,
        google_api_key: str | None = None,
        ai_provider: AIProviderService | None = None,
        scout_agent: ScoutAgent | None = None,
        echo_agent: EchoAgent | None = None,
        sunny_runner: SunnyRunner | None = None,
        profile_store: ProfileStore | None = None,
        max_specialist_retries: int = 2,
        notification_callback: Callable[..., Awaitable[None]] | None = None,
        enable_orchestration: bool | None = None,
    ) -> None:
        self._store = store
        self._google_api_key = google_api_key
        self._ai_provider = ai_provider or AIProviderService(
            groq_api_key=os.getenv("GROQ_API_KEY"),
            google_api_key=google_api_key or os.getenv("GOOGLE_API_KEY"),
            timeout_seconds=min(step_timeout_seconds, 30.0),
        )
        self._extractor = extractor or GeminiTaskRequestExtractor(
            api_key=google_api_key,
            ai_provider=self._ai_provider,
        )
        self._tasks = task_repository or InMemoryTaskRepository()
        self._timeout = step_timeout_seconds
        self._scout_agent = scout_agent
        self._echo_agent = echo_agent
        self._sunny_runner = sunny_runner
        self._notify = notification_callback

        if enable_orchestration is None:
            # Preserve direct Pip execution when unit tests pass a custom extractor only.
            self._use_orchestration = not (
                extractor is not None
                and scout_agent is None
                and echo_agent is None
                and sunny_runner is None
            )
        else:
            self._use_orchestration = enable_orchestration

        self._coordinator: MokiCoordinator | None = (
            MokiCoordinator(
                store=self._store,
                ai_provider=self._ai_provider,
                scout_agent=self._scout_agent,
                echo_agent=self._echo_agent,
                pip_executor=self._execute_pip_for_orchestration,
                sunny_runner=self._sunny_runner,
                task_repository=self._tasks,
                profile_store=profile_store,
                max_retries=max_specialist_retries,
                step_timeout_seconds=step_timeout_seconds,
                notification_callback=self._notify,
            )
            if self._use_orchestration
            else None
        )

        self._background: set[asyncio.Task[None]] = set()
        self._run_tasks: dict[str, asyncio.Task[None]] = {}
        self._pending: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
        self._pending_lock = asyncio.Lock()
        self._conversations: dict[str, list[str]] = {}
        self._conversation_lock = asyncio.Lock()

    def set_notification_callback(
        self, callback: Callable[..., Awaitable[None]] | None
    ) -> None:
        """Attach or update the async notification callback."""
        self._notify = callback
        if self._coordinator is not None:
            self._coordinator._notify = callback

    async def start(self, run_id: str, message: str) -> None:
        async with self._conversation_lock:
            self._conversations[run_id] = [message]

        task = asyncio.create_task(
            self._execute(run_id, message),
            name=f"moki-run-{run_id}",
        )
        self._background.add(task)
        self._run_tasks[run_id] = task

        def _cleanup(done_task: asyncio.Task[None]) -> None:
            self._background.discard(done_task)
            if self._run_tasks.get(run_id) is done_task:
                self._run_tasks.pop(run_id, None)

        task.add_done_callback(_cleanup)

    def _validate_and_prepare_pip_request(self, request: dict[str, Any]) -> tuple[str, list[str]]:
        raw_missing = request.get("missing_fields")
        if raw_missing is None:
            missing_fields: list[str] = []
        elif isinstance(raw_missing, list):
            missing_fields = [str(item) for item in raw_missing if isinstance(item, str) and item.strip()]
        elif isinstance(raw_missing, str) and raw_missing.strip():
            missing_fields = [raw_missing.strip()]
        else:
            missing_fields = []

        duration_coerced = _coerce_duration_minutes(request.get("duration_minutes"))
        if duration_coerced is not None:
            request["duration_minutes"] = duration_coerced

        if request.get("start") is not None:
            parsed_start = _parse_iso_datetime_or_none(request.get("start"))
            request["start"] = parsed_start
        if request.get("end") is not None:
            parsed_end = _parse_iso_datetime_or_none(request.get("end"))
            request["end"] = parsed_end
        if request.get("deadline") is not None:
            parsed_deadline = _parse_iso_datetime_or_none(request.get("deadline"))
            request["deadline"] = parsed_deadline

        task_type = _normalize_task_type(
            request.get("task_type"),
            start=request.get("start"),
            end=request.get("end"),
            duration_minutes=request.get("duration_minutes"),
            deadline=request.get("deadline"),
        )
        request["task_type"] = task_type

        # If fixed task has a valid start and positive duration_minutes but no end, compute end safely.
        if (
            task_type == "fixed"
            and request.get("start")
            and not request.get("end")
            and isinstance(request.get("duration_minutes"), int)
            and not isinstance(request.get("duration_minutes"), bool)
            and 5 <= request["duration_minutes"] <= 720
        ):
            start_dt = datetime.fromisoformat(str(request["start"]).replace("Z", "+00:00"))
            request["end"] = (start_dt + timedelta(minutes=request["duration_minutes"])).isoformat()
            missing_fields = [f for f in missing_fields if f != "end"]

        required_fields = (
            ("title", "duration_minutes", "deadline")
            if task_type == "flexible"
            else ("title", "start", "end")
        )

        title = request.get("title")
        if not isinstance(title, str) or not title.strip():
            if "title" not in missing_fields:
                missing_fields.append("title")
        else:
            request["title"] = title.strip()

        for field in required_fields:
            if request.get(field) is None and field not in missing_fields:
                missing_fields.append(field)

        if task_type == "flexible":
            duration = request.get("duration_minutes")
            if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
                if "duration_minutes" not in missing_fields:
                    missing_fields.append("duration_minutes")

            deadline = request.get("deadline")
            if deadline is not None:
                try:
                    if not isinstance(deadline, str):
                        raise ValueError("Invalid deadline.")
                    datetime.fromisoformat(deadline.replace("Z", "+00:00"))
                except ValueError:
                    if "deadline" not in missing_fields:
                        missing_fields.append("deadline")

        return task_type, missing_fields

    @staticmethod
    def _match_existing_candidates(
        existing: list[dict[str, Any]],
        *,
        target_task_id: str | None,
        target_title: str | None,
        prefer_status: str | None = "pending",
    ) -> list[dict[str, Any]]:
        if prefer_status == "pending":
            pool = [t for t in existing if t.get("status") != "completed"] or existing
        elif prefer_status == "completed":
            pool = [t for t in existing if t.get("status") == "completed"] or existing
        else:
            pool = existing
        if target_task_id:
            by_id = [t for t in existing if t.get("id") == target_task_id]
            if by_id:
                return by_id[:1]
        if target_title:
            needle = target_title.strip().lower()
            exact = [t for t in pool if str(t.get("title", "")).strip().lower() == needle]
            if exact:
                return exact
            partial = [
                t
                for t in pool
                if needle in str(t.get("title", "")).strip().lower()
                or str(t.get("title", "")).strip().lower() in needle
            ]
            if partial:
                return partial
        return []

    @classmethod
    def _match_existing_task(
        cls,
        existing: list[dict[str, Any]],
        *,
        target_task_id: str | None,
        target_title: str | None,
    ) -> dict[str, Any] | None:
        matches = cls._match_existing_candidates(
            existing,
            target_task_id=target_task_id,
            target_title=target_title,
        )
        return matches[-1] if matches else None

    @staticmethod
    def _append_history(
        task: dict[str, Any],
        *,
        action: str,
        summary: str,
        source: str = "pip",
    ) -> list[dict[str, Any]]:
        history = list(task.get("change_history") or [])
        history.append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "action": action,
                "source": source,
                "summary": summary,
            }
        )
        return history[-20:]

    async def _call_extractor(
        self,
        message: str,
        *,
        existing_tasks: list[dict[str, Any]],
        recent_conversation: list[dict[str, Any]],
    ) -> dict[str, Any]:
        sig = inspect.signature(self._extractor.extract)
        kwargs: dict[str, Any] = {}
        if "existing_tasks" in sig.parameters:
            kwargs["existing_tasks"] = existing_tasks
        if "recent_conversation" in sig.parameters:
            kwargs["recent_conversation"] = recent_conversation
        return await asyncio.wait_for(
            asyncio.to_thread(self._extractor.extract, message, **kwargs),
            timeout=self._timeout,
        )

    async def _execute_pip_for_orchestration(
        self,
        run_id: str,
        owner_id: str,
        instruction: str,
        context: dict[str, Any],
    ) -> SpecialistResult:
        """Execute Pip's scheduling/modification engine inside an orchestrated Moki run."""
        existing = await self._tasks.list_for_user(owner_id)
        pending_ctx = [
            {
                "id": t.get("id"),
                "title": t.get("title"),
                "start": t.get("start"),
                "end": t.get("end"),
                "duration_minutes": t.get("duration_minutes"),
                "deadline": t.get("deadline"),
                "task_type": t.get("task_type"),
                "priority": t.get("priority"),
            }
            for t in existing
            if t.get("status") != "completed"
        ][:15]
        recent_conv = context.get("recent_conversation") if isinstance(context, dict) else []
        request = await self._call_extractor(
            instruction,
            existing_tasks=pending_ctx,
            recent_conversation=recent_conv if isinstance(recent_conv, list) else [],
        )

        action = str(request.get("action") or "add").strip().lower()

        if action == "list":
            pending_items = [t for t in existing if t.get("status") != "completed"]
            if not pending_items:
                return SpecialistResult(
                    agent="pip",
                    summary="No pending tasks remaining",
                    content="You have no incomplete tasks right now — everything on your list is caught up.",
                    scheduling={"pending_tasks": [], "applied": True},
                )
            lines = []
            for t in pending_items[:15]:
                when = t.get("start") or t.get("deadline") or t.get("due_label") or "Flexible"
                lines.append(
                    f"- **{t.get('title')}** · `{t.get('priority', 'P2')}` · {when} ({t.get('duration_minutes') or 60} min)"
                )
            return SpecialistResult(
                agent="pip",
                summary=f"Found {len(pending_items)} incomplete task(s)",
                content=f"Here are your **{len(pending_items)}** incomplete task(s):\n\n" + "\n".join(lines),
                scheduling={"pending_tasks": pending_items[:15], "applied": True},
            )

        if action in ("complete", "reopen", "delete", "edit"):
            prefer = "completed" if action == "reopen" else "pending"
            matches = self._match_existing_candidates(
                existing,
                target_task_id=request.get("target_task_id"),
                target_title=request.get("target_title") or request.get("title"),
                prefer_status=prefer,
            )
            if len(matches) > 1:
                options = ", ".join(f"\"{m.get('title')}\"" for m in matches[:5])
                question = f"I found multiple matching tasks ({options}). Which specific task should I update?"
                return SpecialistResult(
                    agent="pip",
                    summary="Multiple tasks match; need clarification",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["target_title"]},
                )
            target = matches[0] if matches else None
            if target is None:
                titles = ", ".join(f"\"{t.get('title')}\"" for t in pending_ctx[:5])
                question = (
                    f"Which task did you mean? Pending tasks: {titles}."
                    if titles
                    else "Which task did you want to update? I didn't find a matching task."
                )
                return SpecialistResult(
                    agent="pip",
                    summary="Need task clarification",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["target_title"]},
                )

            target_id = str(target["id"])
            target_name = str(target.get("title") or target_id)
            now_iso = datetime.now(UTC).isoformat()

            if action == "complete":
                patch = {
                    "id": target_id,
                    "status": "completed",
                    "completed_at": now_iso,
                    "updated_at": now_iso,
                    "change_history": self._append_history(
                        target, action="completed", summary=f"Marked '{target_name}' completed"
                    ),
                }
                await self._tasks.update_tasks_for_user(owner_id, [patch])
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Completed task '{target_name}'",
                    )
                return SpecialistResult(
                    agent="pip",
                    summary=f"Marked '{target_name}' as completed",
                    content=f"Marked **\"{target_name}\"** as completed.",
                    scheduling={"task": {**target, **patch}, "applied": True},
                )

            if action == "reopen":
                patch = {
                    "id": target_id,
                    "status": "pending",
                    "completed_at": None,
                    "updated_at": now_iso,
                    "manual_edited": True,
                    "change_history": self._append_history(
                        target, action="reopened", summary=f"Reopened '{target_name}'"
                    ),
                }
                await self._tasks.update_tasks_for_user(owner_id, [patch])
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Reopened task '{target_name}'",
                    )
                return SpecialistResult(
                    agent="pip",
                    summary=f"Reopened '{target_name}'",
                    content=f"Reopened **\"{target_name}\"** so it is back in your pending list.",
                    scheduling={"task": {**target, **patch}, "applied": True},
                )

            if action == "edit":
                prio_raw = str(request.get("priority") or "").strip().upper()
                prio_map = {"HIGH": "P0", "MEDIUM": "P1", "LOW": "P2", "P0": "P0", "P1": "P1", "P2": "P2"}
                new_prio = prio_map.get(prio_raw)
                new_title = request.get("title")
                new_note = request.get("note")
                new_dur = request.get("duration_minutes")
                new_deadline = request.get("deadline")
                if not any([new_prio, new_title and new_title != target_name, new_note, new_dur, new_deadline]):
                    question = f"What change would you like me to make to **\"{target_name}\"** (priority, title, duration, or deadline)?"
                    return SpecialistResult(
                        agent="pip",
                        summary=f"Need details to edit '{target_name}'",
                        content=question,
                        needs_clarification=True,
                        scheduling={"question": question, "task": request, "missing_fields": ["priority"]},
                    )
                patch: dict[str, Any] = {
                    "id": target_id,
                    "updated_at": now_iso,
                    "manual_edited": True,
                }
                changed_desc: list[str] = []
                if isinstance(new_title, str) and new_title.strip() and new_title.strip() != target_name:
                    patch["title"] = new_title.strip()
                    changed_desc.append(f"title='{patch['title']}'")
                if new_prio:
                    patch["priority"] = new_prio
                    changed_desc.append(f"priority={new_prio}")
                if isinstance(new_note, str) and new_note.strip():
                    patch["note"] = new_note.strip()
                    changed_desc.append("note")
                if isinstance(new_dur, int) and not isinstance(new_dur, bool) and 5 <= new_dur <= 720:
                    patch["duration_minutes"] = new_dur
                    changed_desc.append(f"duration={new_dur}m")
                if new_deadline:
                    patch["deadline"] = new_deadline
                    changed_desc.append(f"deadline={new_deadline}")

                summary_str = ", ".join(changed_desc)
                patch["change_history"] = self._append_history(
                    target, action="edited", summary=f"Edited {summary_str}"
                )
                await self._tasks.update_tasks_for_user(owner_id, [patch])
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Updated '{patch.get('title', target_name)}' ({summary_str})",
                    )
                return SpecialistResult(
                    agent="pip",
                    summary=f"Updated '{patch.get('title', target_name)}'",
                    content=f"Updated **\"{patch.get('title', target_name)}\"** ({summary_str}).",
                    scheduling={"task": {**target, **patch}, "applied": True},
                )

            if hasattr(self._tasks, "delete_for_user"):
                await self._tasks.delete_for_user(owner_id, target_id)
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Cancelled task '{target_name}'",
                    )
                return SpecialistResult(
                    agent="pip",
                    summary=f"Removed '{target_name}'",
                    content=f"Removed **\"{target_name}\"** from your task list.",
                    scheduling={"deleted_task_id": target_id, "applied": True},
                )

        if action == "reschedule":
            matches = self._match_existing_candidates(
                existing,
                target_task_id=request.get("target_task_id"),
                target_title=request.get("target_title") or request.get("title"),
                prefer_status="pending",
            )
            if len(matches) > 1:
                options = ", ".join(f"\"{m.get('title')}\"" for m in matches[:5])
                question = f"Multiple tasks match that description ({options}). Which one should I reschedule?"
                return SpecialistResult(
                    agent="pip",
                    summary="Multiple tasks match reschedule target",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["target_title"]},
                )
            target = matches[0] if matches else None
            if target is None:
                titles = ", ".join(f"\"{t.get('title')}\"" for t in pending_ctx[:5])
                question = (
                    f"Which task would you like to reschedule? Pending tasks: {titles}."
                    if titles
                    else "Which task would you like to reschedule? I couldn't find a matching task yet."
                )
                return SpecialistResult(
                    agent="pip",
                    summary="Need task clarification for reschedule",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["target_title"]},
                )

            target_id = str(target["id"])
            target_name = str(request.get("title") or target.get("title") or target_id)
            new_start = request.get("start")
            new_end = request.get("end")
            new_deadline = request.get("deadline") or target.get("deadline")
            orig_duration = int(target.get("duration_minutes") or 60)

            # Preserve original duration if extractor shifted start without explicit end.
            if new_start and not new_end:
                start_dt = datetime.fromisoformat(str(new_start).replace("Z", "+00:00"))
                if target.get("start") and target.get("end"):
                    try:
                        old_s = datetime.fromisoformat(str(target["start"]).replace("Z", "+00:00"))
                        old_e = datetime.fromisoformat(str(target["end"]).replace("Z", "+00:00"))
                        delta = old_e - old_s
                        if delta.total_seconds() > 0:
                            new_end = (start_dt + delta).isoformat()
                    except ValueError:
                        pass
                if not new_end:
                    new_end = (start_dt + timedelta(minutes=orig_duration)).isoformat()

            if not new_start and not new_deadline:
                question = request.get("question") or f"When should I move \"{target_name}\" to?"
                return SpecialistResult(
                    agent="pip",
                    summary=f"Need new time for '{target_name}'",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["start"]},
                )

            other_tasks = [t for t in existing if t.get("id") != target_id]
            if new_start and new_end:
                s_check = datetime.fromisoformat(str(new_start).replace("Z", "+00:00"))
                e_check = datetime.fromisoformat(str(new_end).replace("Z", "+00:00"))
                if e_check <= s_check:
                    question = f"Your new end time for **\"{target_name}\"** must be after its start time. What time window would you like?"
                    return SpecialistResult(
                        agent="pip",
                        summary=f"Invalid time range for '{target_name}'",
                        content=question,
                        needs_clarification=True,
                        scheduling={"question": question, "task": request, "missing_fields": ["end"]},
                    )
                scheduler = TaskScheduler(other_tasks)
                result = scheduler.add_task(
                    target_name,
                    new_start,
                    new_end,
                    new_deadline,
                )
                if result["status"] == "clash":
                    analysis = await asyncio.wait_for(
                        asyncio.to_thread(
                            resolve_clash_flow,
                            result["proposed_task"],
                            result["clashes"],
                            other_tasks,
                            api_key=self._google_api_key,
                            ai_provider=self._ai_provider,
                        ),
                        timeout=self._timeout,
                    )
                    proposal_id = f"proposal-{uuid4().hex}"
                    proposed_payload = {
                        **result["proposed_task"],
                        "_action": "reschedule",
                        "_target_task_id": target_id,
                    }
                    async with self._pending_lock:
                        self._pending[(run_id, proposal_id)] = (owner_id, proposed_payload)
                    clash_names = ", ".join(c.get("title", "another task") for c in result["clashes"])
                    return SpecialistResult(
                        agent="pip",
                        summary=f"Rescheduling '{target_name}' conflicts with {clash_names}; awaiting approval.",
                        content=(
                            f"Moving **\"{target_name}\"** to `{new_start}` conflicts with **{clash_names}**.\n\n"
                            f"**Impact:** {analysis['ripple_analysis']}\n\n"
                            f"**Options:**\n{analysis['tradeoff_options']}\n\n"
                            "Approve below to apply this reschedule anyway, or reject to keep your current time."
                        ),
                        requires_approval=True,
                        proposal_id=proposal_id,
                        scheduling={
                            "proposal_id": proposal_id,
                            "proposed_task": result["proposed_task"],
                            "clashes": result["clashes"],
                            "ripple_analysis": analysis["ripple_analysis"],
                            "options": analysis["tradeoff_options"],
                            "requires_approval": True,
                            "applied": False,
                        },
                    )

                updated_task = result["task"]
                now_iso = datetime.now(UTC).isoformat()
                patch = {
                    "id": target_id,
                    "title": target_name,
                    "start": updated_task["start"],
                    "end": updated_task["end"],
                    "duration_minutes": updated_task.get("duration_minutes") or orig_duration,
                    "deadline": updated_task.get("deadline"),
                    "priority": updated_task["priority"],
                    "task_type": "fixed",
                    "updated_at": now_iso,
                    "manual_edited": True,
                    "change_history": self._append_history(
                        target,
                        action="rescheduled",
                        summary=f"Moved to {updated_task['start']} - {updated_task['end']}",
                    ),
                }
                await self._tasks.update_tasks_for_user(owner_id, [patch])
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Rescheduled '{target_name}' to {patch['start']}",
                    )
                return SpecialistResult(
                    agent="pip",
                    summary=f"Rescheduled '{target_name}'",
                    content=(
                        f"Moved **\"{target_name}\"** to `{patch['start']}` – `{patch['end']}` "
                        f"(priority {patch['priority']})."
                    ),
                    scheduling={"task": {**target, **patch}, "clashes": [], "applied": True},
                )

            # Flexible task deadline/duration update
            scheduler = TaskScheduler()
            new_prio = scheduler.compute_priority(new_deadline) if new_deadline else target.get("priority", "P2")
            now_iso = datetime.now(UTC).isoformat()
            patch = {
                "id": target_id,
                "title": target_name,
                "deadline": new_deadline,
                "duration_minutes": request.get("duration_minutes") or orig_duration,
                "priority": new_prio,
                "updated_at": now_iso,
                "manual_edited": True,
                "change_history": self._append_history(
                    target,
                    action="rescheduled",
                    summary=f"Updated deadline to {new_deadline}",
                ),
            }
            await self._tasks.update_tasks_for_user(owner_id, [patch])
            if hasattr(self._tasks, "add_activity_for_user"):
                await self._tasks.add_activity_for_user(
                    owner_id,
                    agent="task",
                    text=f"Updated deadline for '{target_name}'",
                )
            return SpecialistResult(
                agent="pip",
                summary=f"Updated '{target_name}'",
                content=f"Updated **\"{target_name}\"** deadline to `{new_deadline}` (priority {new_prio}).",
                scheduling={"task": {**target, **patch}, "clashes": [], "applied": True},
            )

        task_type, missing_fields = self._validate_and_prepare_pip_request(request)

        if missing_fields:
            question = request.get("question") or (
                f"Could you provide the missing information: {', '.join(missing_fields)}?"
            )
            return SpecialistResult(
                agent="pip",
                summary=f"Need clarification for '{request.get('title') or 'task'}'",
                content=question,
                needs_clarification=True,
                scheduling={
                    "question": question,
                    "task": request,
                    "missing_fields": missing_fields,
                },
            )

        # Detect duplicates against existing pending tasks before creating
        needle = " ".join(request["title"].lower().split())
        target_day = str(request.get("start") or "")[:10] if request.get("start") else None
        duplicate = next(
            (
                t
                for t in existing
                if t.get("status") != "completed"
                and " ".join(str(t.get("title") or "").lower().split()) == needle
                and (not target_day or not t.get("start") or str(t.get("start"))[:10] == target_day)
            ),
            None,
        )
        if duplicate is not None:
            question = (
                f"You already have an active task **\"{duplicate.get('title')}\"** "
                f"({duplicate.get('start') or duplicate.get('deadline') or 'flexible'}). "
                "Would you like me to reschedule or edit that existing task instead?"
            )
            return SpecialistResult(
                agent="pip",
                summary=f"Duplicate task detected for '{request['title']}'",
                content=question,
                needs_clarification=True,
                scheduling={
                    "question": question,
                    "duplicate_task": duplicate,
                    "task": request,
                    "missing_fields": ["duplicate_confirmation"],
                },
            )

        if task_type == "flexible":
            scheduler = TaskScheduler()
            priority = scheduler.compute_priority(request["deadline"])
            now_iso = datetime.now(UTC).isoformat()
            task = {
                "id": f"task-{uuid4().hex}",
                "title": request["title"],
                "start": None,
                "end": None,
                "duration_minutes": request["duration_minutes"],
                "deadline": request["deadline"],
                "priority": priority,
                "task_type": "flexible",
                "status": "pending",
                "created_at": now_iso,
                "updated_at": now_iso,
                "change_history": [
                    {
                        "timestamp": now_iso,
                        "action": "created",
                        "source": "pip",
                        "summary": f"Scheduled flexible task '{request['title']}'",
                    }
                ],
            }
            result: dict[str, Any] = {"status": "added", "task": task, "clashes": []}
        else:
            s_add = datetime.fromisoformat(str(request["start"]).replace("Z", "+00:00"))
            e_add = datetime.fromisoformat(str(request["end"]).replace("Z", "+00:00"))
            if e_add <= s_add:
                question = f"The end time for **\"{request['title']}\"** must be after the start time. What window should I schedule?"
                return SpecialistResult(
                    agent="pip",
                    summary=f"Invalid time window for '{request['title']}'",
                    content=question,
                    needs_clarification=True,
                    scheduling={"question": question, "task": request, "missing_fields": ["end"]},
                )
            scheduler = TaskScheduler(existing)
            result = scheduler.add_task(
                request["title"],
                request["start"],
                request["end"],
                request.get("deadline"),
            )
            if result["status"] == "added":
                now_iso = datetime.now(UTC).isoformat()
                duration_mins = max(5, int((e_add - s_add).total_seconds() // 60))
                result["task"] = {
                    **result["task"],
                    "id": f"task-{uuid4().hex[:12]}",
                    "duration_minutes": duration_mins,
                    "task_type": "fixed",
                    "agent": "task",
                    "created_at": now_iso,
                    "updated_at": now_iso,
                    "change_history": [
                        {
                            "timestamp": now_iso,
                            "action": "created",
                            "source": "pip",
                            "summary": f"Scheduled '{request['title']}'",
                        }
                    ],
                }

        if result["status"] == "clash":
            analysis = await asyncio.wait_for(
                asyncio.to_thread(
                    resolve_clash_flow,
                    result["proposed_task"],
                    result["clashes"],
                    existing,
                    api_key=self._google_api_key,
                    ai_provider=self._ai_provider,
                ),
                timeout=self._timeout,
            )
            proposal_id = f"proposal-{uuid4().hex}"
            async with self._pending_lock:
                self._pending[(run_id, proposal_id)] = (
                    owner_id,
                    result["proposed_task"],
                )
            clash_names = ", ".join(c.get("title", "another task") for c in result["clashes"])
            return SpecialistResult(
                agent="pip",
                summary=f"Detected scheduling conflict for '{request['title']}' with {clash_names}; awaiting approval.",
                content=(
                    f"Scheduling **\"{request['title']}\"** conflicts with **{clash_names}**.\n\n"
                    f"**Impact:** {analysis['ripple_analysis']}\n\n"
                    f"**Options:**\n{analysis['tradeoff_options']}\n\n"
                    "Please approve below to force-schedule it anyway, or reject to keep your calendar unchanged."
                ),
                requires_approval=True,
                proposal_id=proposal_id,
                scheduling={
                    "proposal_id": proposal_id,
                    "proposed_task": result["proposed_task"],
                    "clashes": result["clashes"],
                    "ripple_analysis": analysis["ripple_analysis"],
                    "options": analysis["tradeoff_options"],
                    "requires_approval": True,
                    "applied": False,
                },
            )

        await self._tasks.add_for_user(owner_id, result["task"])
        if hasattr(self._tasks, "add_activity_for_user"):
            await self._tasks.add_activity_for_user(
                owner_id,
                agent="task",
                text=f"Scheduled '{result['task']['title']}'",
            )

        task_obj = result["task"]
        if task_type == "flexible":
            detail = (
                f"Scheduled flexible task **\"{task_obj['title']}\"** "
                f"({task_obj['duration_minutes']} min, priority {task_obj['priority']})."
            )
        else:
            detail = (
                f"Scheduled **\"{task_obj['title']}\"** from `{task_obj['start']}` to `{task_obj['end']}` "
                f"(priority {task_obj['priority']})."
            )
        return SpecialistResult(
            agent="pip",
            summary=f"Scheduled '{task_obj['title']}'",
            content=detail,
            scheduling={"task": task_obj, "clashes": [], "applied": True},
        )

    async def _execute_direct_pip(self, run_id: str, message: str) -> None:
        record = await self._store.get_run(run_id)
        if record is None:
            logger.error("Run record disappeared before execution: %s", run_id)
            return

        await self._store.update_run_status(run_id, "running")

        request = await asyncio.wait_for(
            asyncio.to_thread(self._extractor.extract, message),
            timeout=self._timeout,
        )

        task_type, missing_fields = self._validate_and_prepare_pip_request(request)

        if missing_fields:
            question = request.get("question") or (
                f"Could you provide the missing information: {', '.join(missing_fields)}?"
            )
            await self._store.append_event(
                run_id,
                "needs_clarification",
                {
                    "agent": "Pip / Scheduling",
                    "question": question,
                    "task": request,
                    "missing_fields": missing_fields,
                    "synthetic": False,
                },
            )
            return

        existing = await self._tasks.list_for_user(record.owner_id)

        if task_type == "flexible":
            scheduler = TaskScheduler()
            priority = scheduler.compute_priority(request["deadline"])
            task = {
                "id": f"task-{uuid4().hex}",
                "title": request["title"],
                "start": None,
                "end": None,
                "duration_minutes": request["duration_minutes"],
                "deadline": request["deadline"],
                "priority": priority,
                "task_type": "flexible",
                "status": "pending",
            }
            result = {"status": "added", "task": task, "clashes": []}
        else:
            scheduler = TaskScheduler(existing)
            result = scheduler.add_task(
                request["title"],
                request["start"],
                request["end"],
                request.get("deadline"),
            )
            if result["status"] == "added":
                s_dt = datetime.fromisoformat(str(request["start"]).replace("Z", "+00:00"))
                e_dt = datetime.fromisoformat(str(request["end"]).replace("Z", "+00:00"))
                result["task"]["id"] = f"task-{uuid4().hex[:12]}"
                result["task"]["task_type"] = "fixed"
                result["task"]["duration_minutes"] = max(5, int((e_dt - s_dt).total_seconds() // 60))

        await self._store.append_event(
            run_id,
            "change_understood",
            {
                "agent": "Pip / Scheduling",
                "summary": f"Understood a request to schedule '{request['title']}'.",
                "task": request,
                "synthetic": False,
            },
        )

        if result["status"] == "clash":
            analysis = await asyncio.wait_for(
                asyncio.to_thread(
                    resolve_clash_flow,
                    result["proposed_task"],
                    result["clashes"],
                    existing,
                    api_key=self._google_api_key,
                    ai_provider=self._ai_provider,
                ),
                timeout=self._timeout,
            )

            proposal_id = f"proposal-{uuid4().hex}"

            async with self._pending_lock:
                self._pending[(run_id, proposal_id)] = (
                    record.owner_id,
                    result["proposed_task"],
                )

            await self._store.append_event(
                run_id,
                "conflict_found",
                {
                    "agent": "Pip / Scheduling",
                    "clashes": result["clashes"],
                    "ripple_analysis": analysis["ripple_analysis"],
                    "synthetic": False,
                },
            )

            await self._store.append_event(
                run_id,
                "proposal_ready",
                {
                    "agent": "Pip / Scheduling",
                    "proposal_id": proposal_id,
                    "proposal": result["proposed_task"],
                    "options": analysis["tradeoff_options"],
                    "requires_approval": True,
                    "applied": False,
                    "synthetic": False,
                },
            )
            return

        await self._tasks.add_for_user(record.owner_id, result["task"])
        if hasattr(self._tasks, "add_activity_for_user"):
            await self._tasks.add_activity_for_user(
                record.owner_id,
                agent="task",
                text=f"Scheduled '{result['task']['title']}'",
            )

        await self._store.append_event(
            run_id,
            "plan_saved",
            {
                "agent": "Pip / Scheduling",
                "task": result["task"],
                "message": "Task added to the current in-memory schedule.",
                "synthetic": False,
            },
        )

    async def _execute(self, run_id: str, message: str) -> None:
        record = await self._store.get_run(run_id)
        if record is None:
            logger.error("Run record disappeared before execution: %s", run_id)
            return

        try:
            if self._use_orchestration and self._coordinator is not None:
                await self._coordinator.execute_run(
                    run_id=run_id,
                    owner_id=record.owner_id,
                    message=message,
                )
            else:
                await self._execute_direct_pip(run_id, message)

        except asyncio.CancelledError:
            raise

        except Exception as exc:
            logger.exception("MOKI workflow failed for run_id=%s", run_id)

            safe_message = sanitize_user_facing_error(exc)

            try:
                await self._store.append_event(
                    run_id,
                    "run_failed",
                    {
                        "agent": "Moki" if self._use_orchestration else "Pip / Scheduling",
                        "reason": safe_message,
                        "synthetic": False,
                    },
                )
            except Exception:
                logger.exception(
                    "Could not record workflow failure for run_id=%s",
                    run_id,
                )

    async def handle_reply(self, run_id: str, message: str) -> None:
        async with self._conversation_lock:
            if run_id not in self._conversations:
                record = await self._store.get_run(run_id)
                if record is None or record.status in ("completed", "failed", "cancelled"):
                    raise ValueError("No pending clarification conversation found.")
                self._conversations[run_id] = [record.message]

            self._conversations[run_id].append(message)
            conversation = "\n".join(self._conversations[run_id])

            task = asyncio.create_task(
                self._execute(run_id, conversation),
                name=f"moki-reply-{run_id}",
            )
            self._background.add(task)
            self._run_tasks[run_id] = task

            def _cleanup(done_task: asyncio.Task[None]) -> None:
                self._background.discard(done_task)
                if self._run_tasks.get(run_id) is done_task:
                    self._run_tasks.pop(run_id, None)

            task.add_done_callback(_cleanup)

    async def handle_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        approval_claim_generation: int | None = None,
    ) -> None:
        try:
            # Handle Sunny weekly-plan proposals triggered inside an orchestrated Moki run.
            if proposal_id.startswith("sunny-") and self._sunny_runner is not None:
                record = await self._store.get_run(run_id)
                if record is None:
                    raise ApprovalConflictError(f"Run {run_id!r} was not found.")
                try:
                    sunny_res = await self._sunny_runner.handle_approval(
                        owner_id=record.owner_id,
                        proposal_id=proposal_id,
                        decision=decision,
                    )
                except ValueError as exc:
                    raise ApprovalConflictError(
                        "The weekly plan proposal is no longer available in this backend process. Please create a new request."
                    ) from exc

                if decision == "approve":
                    await self._store.append_event(
                        run_id,
                        "applying_changes",
                        {
                            "agent": "Sunny / Planner",
                            "proposal_id": proposal_id,
                            "summary": "Applying your approved schedule proposal...",
                        },
                        approval_claim_generation=approval_claim_generation,
                    )
                    updated_count = sunny_res.get("updated_tasks", 0)
                    await self._store.append_event(
                        run_id,
                        "plan_saved",
                        {
                            "agent": "Sunny / Planner",
                            "proposal_id": proposal_id,
                            "decision": "approve",
                            "updated_tasks": updated_count,
                            "summary": f"Weekly plan approved and applied ({updated_count} task(s) scheduled).",
                            "synthetic": False,
                        },
                        approval_claim_generation=approval_claim_generation,
                    )
                else:
                    await self._store.append_event(
                        run_id,
                        "run_failed",
                        {
                            "agent": "Sunny / Planner",
                            "proposal_id": proposal_id,
                            "decision": "reject",
                            "reason": "Weekly plan rejected; no schedule changes were applied.",
                            "synthetic": False,
                        },
                        approval_claim_generation=approval_claim_generation,
                    )
                return

            async with self._pending_lock:
                pending = self._pending.get((run_id, proposal_id))
            if pending is None and hasattr(self._store, "get_run") and hasattr(self._store, "list_events"):
                # Reconstruct pending Pip proposal from persisted RunStore events (supports restarts / multi-instance)
                run_rec = await self._store.get_run(run_id)
                if run_rec is not None:
                    evts = await self._store.list_events(run_id)
                    for evt in reversed(evts):
                        if evt.type == "proposal_ready" and evt.data.get("proposal_id") == proposal_id:
                            persisted_prop = evt.data.get("proposal")
                            if isinstance(persisted_prop, dict) and persisted_prop.get("start"):
                                pending = (run_rec.owner_id, persisted_prop)
                            break
            if pending is None:
                raise ApprovalConflictError(
                    "The proposal is no longer available in this backend process. Please create a new request."
                )
            owner_id, proposed_task = pending
            if decision == "approve":
                await self._store.append_event(
                    run_id,
                    "applying_changes",
                    {
                        "agent": "Pip / Scheduling",
                        "proposal_id": proposal_id,
                        "summary": "Applying your approved task change...",
                    },
                    approval_claim_generation=approval_claim_generation,
                )
                existing = await self._tasks.list_for_user(owner_id)
                is_reschedule = proposed_task.get("_action") == "reschedule" and proposed_task.get("_target_task_id")
                target_id = str(proposed_task.get("_target_task_id")) if is_reschedule else None
                check_tasks = [t for t in existing if t.get("id") != target_id] if is_reschedule else existing
                scheduler = TaskScheduler(check_tasks)
                result = scheduler.add_task(
                    proposed_task["title"],
                    proposed_task["start"],
                    proposed_task["end"],
                    proposed_task.get("deadline"),
                    force_on_clash=True,
                )
                if is_reschedule and target_id:
                    updated_fields = {
                        "id": target_id,
                        "title": proposed_task["title"],
                        "start": result["task"]["start"],
                        "end": result["task"]["end"],
                        "deadline": result["task"].get("deadline"),
                        "priority": result["task"]["priority"],
                        "task_type": "fixed",
                    }
                    await self._tasks.update_tasks_for_user(owner_id, [updated_fields])
                    saved_task = {**result["task"], "id": target_id}
                    action_verb = "Approved reschedule for"
                    saved_msg = "The task reschedule was applied after your approval."
                else:
                    saved_task = {
                        **result["task"],
                        "id": f"task-{uuid4().hex[:12]}",
                        "task_type": "fixed",
                    }
                    await self._tasks.add_for_user(owner_id, saved_task)
                    action_verb = "Approved and scheduled"
                    saved_msg = "The proposed task was added after your approval."

                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"{action_verb} '{saved_task['title']}'",
                    )
                await self._store.append_event(
                    run_id,
                    "plan_saved",
                    {
                        "agent": "Pip / Scheduling",
                        "proposal_id": proposal_id,
                        "task": saved_task,
                        "decision": "approve",
                        "message": saved_msg,
                        "synthetic": False,
                    },
                    approval_claim_generation=approval_claim_generation,
                )
                if self._notify is not None:
                    await self._notify(
                        user_id=owner_id,
                        notif_type="schedule_updated",
                        title="Schedule updated",
                        message=f"{action_verb} '{saved_task['title']}' in your schedule.",
                        related_run_id=run_id,
                        related_task_id=saved_task.get("id"),
                        dedupe_key=f"schedule_updated:{run_id}:{proposal_id}",
                    )
            else:
                await self._store.append_event(
                    run_id,
                    "run_failed",
                    {
                        "agent": "Pip / Scheduling",
                        "proposal_id": proposal_id,
                        "decision": "reject",
                        "reason": "Proposal rejected; no schedule changes were applied.",
                        "synthetic": False,
                    },
                    approval_claim_generation=approval_claim_generation,
                )
            async with self._pending_lock:
                self._pending.pop((run_id, proposal_id), None)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("MOKI approval handling failed for run_id=%s", run_id)
            raise

    async def cancel(self, run_id: str) -> bool:
        """Cancel an active run and emit a run_cancelled terminal event."""
        record = await self._store.get_run(run_id)
        if record is None or record.status in ("completed", "failed", "cancelled"):
            return False

        if self._coordinator is not None:
            self._coordinator.mark_cancelled(run_id)

        task = self._run_tasks.pop(run_id, None)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        latest = await self._store.get_run(run_id)
        if latest is not None and latest.status not in ("completed", "failed", "cancelled"):
            await self._store.append_event(
                run_id,
                "run_cancelled",
                {
                    "agent": "moki",
                    "reason": "Run cancelled by user.",
                    "summary": "Stopped the run at your request.",
                    "synthetic": False,
                },
            )
            return True
        return False

    async def shutdown(self) -> None:
        tasks = list(self._background)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
