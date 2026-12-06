"""MOKI RunRunner connecting the runs API to Moki orchestration and Pip/Sunny scheduling."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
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
from app.storage.interfaces import ApprovalConflictError, ProfileStore, RunStore
from app.storage.tasks import InMemoryTaskRepository

logger = logging.getLogger(__name__)


class TaskRequestExtractor(Protocol):
    def extract(self, message: str) -> dict[str, Any]: ...


class TaskRepository(Protocol):
    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]: ...
    async def add_for_user(self, user_id: str, task: dict[str, Any]) -> None: ...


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

    def extract(self, message: str) -> dict[str, Any]:
        if not self._ai_provider.is_configured():
            raise RuntimeError(
                "No AI provider is configured for task extraction. Set GROQ_API_KEY or GOOGLE_API_KEY."
            )

        current_datetime = datetime.now().astimezone().isoformat(timespec="seconds")

        system_prompt = (
            "Extract exactly one task scheduling request from the conversation. "
            "Return JSON only (no markdown fences) with these exact fields: title, start, end, "
            "duration_minutes, deadline, task_type, missing_fields, question. "
            "Use ISO-8601 datetime strings with timezone offsets for start, end, and deadline. "
            f"Current datetime: {current_datetime}. "
            "User timezone: Asia/Kolkata (IST, UTC+05:30). "
            "Resolve relative dates using the current datetime. "
            "There are two task types: fixed and flexible. "
            "A fixed task has a user-specified start time and duration or end time. "
            "A flexible task has a duration and deadline but no specific start time. "
            "For fixed tasks, calculate end if start and duration are provided. "
            "For flexible tasks, leave start and end null. "
            "Required fields for fixed tasks are title, start, and end. "
            "Required fields for flexible tasks are title, duration_minutes, and deadline. "
            "If required information is missing or ambiguous, return known details, "
            "list missing fields, and ask one short, specific question. "
            "Never invent dates, times, durations, or task details. "
            "Use task_type='fixed' or task_type='flexible'. "
            "When all required details are available, missing_fields must be an empty list "
            "and question must be null."
        )

        result = self._ai_provider.generate_text_sync(
            system_prompt=system_prompt,
            user_prompt="Conversation:\n" + message,
            temperature=0.1,
        )
        data = _extract_json_object(result.text)

        for key in ("start", "end", "deadline"):
            if data.get(key) is not None:
                datetime.fromisoformat(str(data[key]).replace("Z", "+00:00"))

        return {
            "title": data.get("title"),
            "start": data.get("start"),
            "end": data.get("end"),
            "duration_minutes": data.get("duration_minutes"),
            "deadline": data.get("deadline"),
            "task_type": data.get("task_type"),
            "missing_fields": data.get("missing_fields", []),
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
        missing_fields = request.get("missing_fields") or []
        if not isinstance(missing_fields, list):
            raise ValueError("Extractor returned invalid missing_fields data.")

        task_type = request.get("task_type") or "fixed"
        if task_type not in ("fixed", "flexible"):
            raise ValueError("Task type must be fixed or flexible.")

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

    async def _execute_pip_for_orchestration(
        self,
        run_id: str,
        owner_id: str,
        instruction: str,
        _context: dict[str, Any],
    ) -> SpecialistResult:
        """Execute Pip's scheduling engine inside an orchestrated Moki run."""
        request = await asyncio.wait_for(
            asyncio.to_thread(self._extractor.extract, instruction),
            timeout=self._timeout,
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

        existing = await self._tasks.list_for_user(owner_id)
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
            result: dict[str, Any] = {"status": "added", "task": task, "clashes": []}
        else:
            scheduler = TaskScheduler(existing)
            result = scheduler.add_task(
                request["title"],
                request["start"],
                request["end"],
                request.get("deadline"),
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

            safe_message = (
                str(exc)
                if isinstance(exc, (ValueError, RuntimeError, TimeoutError))
                else "The workflow execution failed."
            )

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
                raise ValueError("No pending clarification conversation found.")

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
            if pending is None:
                raise ApprovalConflictError(
                    "The proposal is no longer available in this backend process. Please create a new request."
                )
            owner_id, proposed_task = pending
            if decision == "approve":
                existing = await self._tasks.list_for_user(owner_id)
                scheduler = TaskScheduler(existing)
                result = scheduler.add_task(
                    proposed_task["title"],
                    proposed_task["start"],
                    proposed_task["end"],
                    proposed_task.get("deadline"),
                    force_on_clash=True,
                )
                await self._tasks.add_for_user(owner_id, result["task"])
                if hasattr(self._tasks, "add_activity_for_user"):
                    await self._tasks.add_activity_for_user(
                        owner_id,
                        agent="task",
                        text=f"Approved and scheduled '{result['task']['title']}'",
                    )
                await self._store.append_event(
                    run_id,
                    "plan_saved",
                    {
                        "agent": "Pip / Scheduling",
                        "proposal_id": proposal_id,
                        "task": result["task"],
                        "decision": "approve",
                        "message": "The proposed task was added after your approval.",
                        "synthetic": False,
                    },
                    approval_claim_generation=approval_claim_generation,
                )
                if self._notify is not None:
                    await self._notify(
                        user_id=owner_id,
                        notif_type="schedule_updated",
                        title="Scheduled task approved",
                        message=f"Added '{result['task']['title']}' to your schedule.",
                        related_run_id=run_id,
                        related_task_id=result["task"].get("id"),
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
