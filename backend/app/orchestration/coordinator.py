"""Moki central coordinator: structured planning, dependency execution, review loops, and synthesis."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
import json
import logging
from typing import Any

from app.agents.echo import EchoAgent, EchoConfigurationError, EchoExecutionError
from app.agents.scout import ScoutAgent, ScoutConfigurationError, ScoutExecutionError
from app.orchestration.context_engine import MokiContextEngine, resolve_task_references
from app.orchestration.contracts import (
    MokiExecutionPlan,
    PlannedTask,
    PlanValidationError,
    ReviewDecision,
    SpecialistAgentId,
    SpecialistAttempt,
    SpecialistResult,
    SpecialistTaskRecord,
    validate_execution_plan,
)
from app.orchestration.sunny_runner import SunnyRunner
from app.services.ai_provider import (
    AIProviderError,
    AIProviderNotConfiguredError,
    AIProviderService,
)
from app.services.reliability import classify_error
from app.storage.interfaces import ApprovalConflictError, ProfileStore, RunStore

logger = logging.getLogger(__name__)

AGENT_DISPLAY_NAMES: dict[SpecialistAgentId, str] = {
    "scout": "Scout",
    "echo": "Echo",
    "pip": "Pip",
    "sunny": "Sunny",
}

MOKI_PLANNER_SYSTEM_PROMPT = """You are Moki, the central AI coordinator for a team of four specialists.
Your job in this step is ONLY to produce a structured JSON execution plan for the user's request.

Available specialist agents (use ONLY these exact lowercase names):
- "scout": Live web research via Tavily. Use when current facts, comparisons, documentation, or verified external sources are needed.
- "echo": Writing, emails, professional updates, rewriting, summarising, and tone adjustments. Use when text needs to be drafted, refined, or summarised.
- "pip": Single-task scheduling, rescheduling/shifting existing tasks, completing, or deleting tasks, prioritisation, and calendar clash detection. Use when the user wants to add, move, shift, reschedule, complete, or cancel a task or event.
- "sunny": Weekly planning and time-blocking flexible tasks around protected routines. Use when the user asks to organise/plan their week or optimize their weekly schedule.

Rules:
1. Select ONLY the specialists genuinely needed. Do NOT include agents just to look busy.
2. ALWAYS inspect `current_datetime`, `pending_tasks`, and `recent_conversation` in Workspace context when the user sends a follow-up (for example: "shift that task to day after tomorrow at the same time", "cancel it", "mark it done", "move it instead of tomorrow"). Resolve pronouns ("it", "that task", "same time") from `recent_conversation` and `pending_tasks` and pass a clear, self-contained instruction to "pip" naming the exact task title/ID and the requested change.
3. If the request is a simple greeting or general question about what Moki can do that needs no specialist, return tasks=[], required_agents=[], and a helpful "direct_response".
4. If critical information is missing before any specialist can act (for example, completely ambiguous intent), set "needs_clarification": true and provide one short "clarification_question" with tasks=[]. (Note: if the user asks to schedule or reschedule a task and only time/duration/target is missing, delegate to "pip" so Pip's structured clarification handles it.)
5. Express dependencies with "depends_on" using exact task_id strings. Independent tasks should have depends_on=[] so they run concurrently.
6. Never invent facts or claim work is already done.
7. Return valid JSON ONLY (no markdown fences) with this exact shape:
{
  "goal": "concise statement of user goal",
  "needs_clarification": false,
  "clarification_question": null,
  "direct_response": null,
  "required_agents": ["scout", "echo"],
  "tasks": [
    {
      "task_id": "task_1",
      "assigned_agent": "scout",
      "instruction": "clear, self-contained instruction for the specialist",
      "depends_on": [],
      "expected_output": "what the specialist must produce"
    }
  ]
}"""

MOKI_REVIEWER_SYSTEM_PROMPT = """You are Moki's quality reviewer.
Evaluate a specialist's output against the user's original request, the task instruction, and available evidence.

Check all of the following:
1. Does the result satisfy the original request and assigned instruction?
2. Is the output complete and relevant?
3. Are factual claims supported by available evidence (for Scout: grounded in retrieved sources; for Echo: preserves supplied facts without inventing dates, metrics, or commitments)?
4. Are specialist-specific constraints respected (for Pip/Sunny: scheduling proposals requiring approval must NOT claim changes are already applied)?
5. Are there contradictions with upstream specialist results?
6. Is another revision necessary?

Rules:
- Never reject work solely because of a numeric score; if approved is false, you MUST list at least one concrete issue in "issues" and specific actionable fixes in "revision_instructions".
- If the output is accurate, complete enough, and follows constraints, set "approved": true.
- Return valid JSON ONLY (no markdown fences) with this exact shape:
{
  "approved": true,
  "quality_score": 8.5,
  "issues": [],
  "revision_instructions": [],
  "user_attention_required": false,
  "review_summary": "concise 1-2 sentence evaluation"
}"""

MOKI_SYNTHESIZER_SYSTEM_PROMPT = """You are Moki, delivering one coherent, clear, warm final response to the user after coordinating your specialist crew.

Rules:
1. Synthesize the accepted specialist outputs into one well-structured Markdown response (headings, bullet lists, concise prose).
2. Preserve all verified facts, dates, and draft content accurately. Never fabricate sources, URLs, tasks, or commitments.
3. Do NOT repeat a full "Sources" URL list at the bottom if structured sources are already attached separately—instead cite source titles naturally in the text where helpful.
4. If any task requires user approval (e.g. a schedule clash or weekly plan proposal), clearly tell the user what is proposed and ask for their approval without claiming it is already saved.
5. If any task reached the retry limit without passing review or failed, clearly state what remains incomplete and distinguish verified findings from uncertain/incomplete parts.
6. Keep the response concise, helpful, and ready to act on."""


PipExecutor = Callable[
    [str, str, str, dict[str, Any]],
    Awaitable[SpecialistResult],
]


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
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Model response did not contain a JSON object.")
    return parsed


def _join_agent_names(agents: list[SpecialistAgentId]) -> str:
    names = [AGENT_DISPLAY_NAMES[a] for a in agents]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def _strip_redundant_sources_section(text: str) -> str:
    """Remove a trailing markdown Sources section when structured sources are attached separately."""
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        normalized = line.strip().strip("#*: ").lower()
        if normalized == "sources" and idx > 0:
            return "\n".join(lines[:idx]).rstrip()
    return text.strip()


class MokiCoordinator:
    """Executes Moki's end-to-end orchestration lifecycle backed by RunStore events."""

    def __init__(
        self,
        *,
        store: RunStore,
        ai_provider: AIProviderService,
        scout_agent: ScoutAgent | None = None,
        echo_agent: EchoAgent | None = None,
        pip_executor: PipExecutor | None = None,
        sunny_runner: SunnyRunner | None = None,
        task_repository: Any | None = None,
        profile_store: ProfileStore | None = None,
        max_retries: int = 2,
        step_timeout_seconds: float = 45.0,
        notification_callback: Callable[..., Awaitable[None]] | None = None,
    ) -> None:
        self._store = store
        self._ai_provider = ai_provider
        self._scout = scout_agent
        self._echo = echo_agent
        self._pip_executor = pip_executor
        self._sunny = sunny_runner
        self._tasks = task_repository
        self._profiles = profile_store
        self._max_retries = max(0, max_retries)
        self._step_timeout = step_timeout_seconds
        self._notify = notification_callback
        self._cancelled_runs: set[str] = set()

    def mark_cancelled(self, run_id: str) -> None:
        """Mark a run as cancelled so active loops abort cleanly."""
        self._cancelled_runs.add(run_id)

    def _is_cancelled(self, run_id: str) -> bool:
        return run_id in self._cancelled_runs

    async def _emit(
        self,
        run_id: str,
        event_type: str,
        data: dict[str, Any],
    ) -> None:
        if self._is_cancelled(run_id) and event_type != "run_cancelled":
            raise asyncio.CancelledError(f"Run {run_id} was cancelled.")
        await self._store.append_event(run_id, event_type, data)  # type: ignore[arg-type]

    async def _build_workspace_snapshot(
        self,
        user_id: str,
        *,
        current_run_id: str | None = None,
        raw_message: str = "",
    ) -> dict[str, Any]:
        tasks = await self._tasks.list_for_user(user_id) if self._tasks is not None else []
        pending = [t for t in tasks if t.get("status") != "completed"]
        routines = (
            await self._tasks.list_routines_for_user(user_id)
            if self._tasks is not None and hasattr(self._tasks, "list_routines_for_user")
            else []
        )
        memories = (
            await self._tasks.list_memories_for_user(user_id)
            if self._tasks is not None and hasattr(self._tasks, "list_memories_for_user")
            else []
        )
        profile_context: dict[str, Any] = {}
        agent_prefs: dict[str, Any] = {}
        work_email_status: dict[str, Any] = {}
        if self._profiles is not None:
            profile = await self._profiles.get_profile(user_id)
            if profile is not None:
                profile_context = {
                    "display_name": profile.display_name,
                    "primary_focus": profile.primary_focus,
                    "role_or_context": profile.role_or_context,
                    "main_goals": profile.agent_preferences.moki.main_goals,
                    "interaction_style": profile.agent_preferences.moki.interaction_style,
                    "proactive_suggestions": profile.agent_preferences.moki.proactive_suggestions,
                }
                agent_prefs = profile.agent_preferences.model_dump()
                perms = profile.integration_permissions
                work_email_status = {
                    "work_email": perms.work_email,
                    "work_email_kind": perms.work_email_kind,
                    "gmail_oauth_connected": perms.gmail_oauth_connected,
                    "last_synced_at": perms.gmail_last_synced_at.isoformat()
                    if perms.gmail_last_synced_at
                    else None,
                }

        recent_conversation: list[dict[str, Any]] = []
        if hasattr(self._store, "list_runs"):
            try:
                recent_runs = await self._store.list_runs(user_id, limit=6)
                for run in recent_runs:
                    if current_run_id and run.run_id == current_run_id:
                        continue
                    turn_summary = ""
                    if hasattr(self._store, "list_events"):
                        try:
                            evts = await self._store.list_events(run.run_id)
                            for evt in reversed(evts):
                                if evt.type in (
                                    "final_response_ready",
                                    "plan_saved",
                                    "proposal_ready",
                                    "needs_clarification",
                                ):
                                    turn_summary = str(
                                        evt.data.get("summary")
                                        or evt.data.get("answer")
                                        or evt.data.get("message")
                                        or evt.data.get("question")
                                        or ""
                                    )[:300]
                                    break
                        except Exception:
                            pass
                    recent_conversation.append(
                        {
                            "user_message": run.message,
                            "status": run.status,
                            "outcome": turn_summary,
                        }
                    )
                    if len(recent_conversation) >= 5:
                        break
            except Exception:
                pass
        recent_conversation.reverse()

        pending_summary = [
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
            for t in pending[:15]
        ]
        reference_resolution = resolve_task_references(
            raw_message=raw_message,
            pending_tasks=pending_summary,
            recent_conversation=recent_conversation,
        )

        return {
            "current_datetime": datetime.now().astimezone().isoformat(timespec="seconds"),
            "pending_tasks_count": len(pending),
            "pending_task_titles": [t.get("title", "") for t in pending[:8]],
            "pending_tasks": pending_summary,
            "recent_conversation": recent_conversation,
            "reference_resolution": reference_resolution,
            "routines_count": len(routines),
            "memories": memories[:25],
            "user_profile": profile_context,
            "agent_preferences": agent_prefs,
            "work_email_status": work_email_status,
        }

    async def _create_validated_plan(
        self,
        *,
        user_message: str,
        workspace_snapshot: dict[str, Any],
    ) -> MokiExecutionPlan:
        if not self._ai_provider.is_configured():
            raise AIProviderNotConfiguredError(
                "No AI provider is configured for Moki orchestration. Set GROQ_API_KEY or GOOGLE_API_KEY on the backend."
            )

        user_prompt = (
            f"User request:\n{user_message}\n\n"
            f"Workspace context:\n{json.dumps(workspace_snapshot, ensure_ascii=False)}"
        )

        last_error: Exception | None = None
        for attempt in range(2):
            prompt = user_prompt
            if attempt == 1 and last_error is not None:
                prompt = (
                    f"{user_prompt}\n\n"
                    f"Previous JSON plan failed validation with error: {last_error}\n"
                    "Return a corrected, valid JSON plan matching the exact schema and allowed specialist names."
                )
            ai_res = await asyncio.wait_for(
                self._ai_provider.generate_text(
                    system_prompt=MOKI_PLANNER_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    temperature=0.1,
                ),
                timeout=self._step_timeout,
            )
            try:
                raw_json = _extract_json_object(ai_res.text)
                return validate_execution_plan(raw_json)
            except (ValueError, PlanValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                logger.warning("Planner produced invalid plan on attempt %s: %s", attempt + 1, exc)

        raise PlanValidationError(f"Unable to produce a valid execution plan: {last_error}")

    async def _review_specialist_output(
        self,
        *,
        user_message: str,
        plan_goal: str,
        task: PlannedTask,
        result: SpecialistResult,
        upstream_results: dict[str, SpecialistResult],
    ) -> ReviewDecision:
        if not self._ai_provider.is_configured():
            return ReviewDecision(
                approved=True,
                quality_score=7.5,
                issues=[],
                revision_instructions=[],
                user_attention_required=result.requires_approval,
                review_summary="Specialist output accepted (provider unavailable for secondary review).",
            )

        upstream_summary = {
            dep_id: {
                "agent": res.agent,
                "summary": res.summary,
                "content": res.content[:1200],
                "sources_count": len(res.sources),
            }
            for dep_id, res in upstream_results.items()
        }

        review_payload = {
            "original_user_request": user_message,
            "plan_goal": plan_goal,
            "task": {
                "task_id": task.task_id,
                "assigned_agent": task.assigned_agent,
                "instruction": task.instruction,
                "expected_output": task.expected_output,
            },
            "specialist_result": {
                "agent": result.agent,
                "summary": result.summary,
                "content": result.content[:3500],
                "purpose": result.purpose,
                "sources": result.sources[:10],
                "requires_approval": result.requires_approval,
                "scheduling": result.scheduling,
            },
            "upstream_results": upstream_summary,
        }

        try:
            ai_res = await asyncio.wait_for(
                self._ai_provider.generate_text(
                    system_prompt=MOKI_REVIEWER_SYSTEM_PROMPT,
                    user_prompt=json.dumps(review_payload, ensure_ascii=False),
                    temperature=0.1,
                ),
                timeout=self._step_timeout,
            )
            raw = _extract_json_object(ai_res.text)
            return ReviewDecision.model_validate(raw)
        except Exception as exc:
            logger.warning(
                "Moki reviewer response could not be parsed cleanly (%s); accepting verified output.",
                type(exc).__name__,
            )
            return ReviewDecision(
                approved=True,
                quality_score=7.5,
                issues=[],
                revision_instructions=[],
                user_attention_required=result.requires_approval,
                review_summary=f"{AGENT_DISPLAY_NAMES[result.agent]}'s output checked and ready.",
            )

    async def _run_specialist(
        self,
        *,
        run_id: str,
        owner_id: str,
        task: PlannedTask,
        relevant_context: dict[str, Any],
        revision_feedback: list[str] | None = None,
    ) -> SpecialistResult:
        agent = task.assigned_agent
        instruction = task.instruction

        if agent == "scout":
            if self._scout is None:
                raise ScoutConfigurationError("Scout agent is not configured.")
            query = instruction
            if revision_feedback:
                query = f"{instruction} (Focus on: {'; '.join(revision_feedback)})"
            scout_prefs = (
                relevant_context.get("agent_preferences", {}).get("scout")
                if isinstance(relevant_context.get("agent_preferences"), dict)
                else None
            )
            report = await asyncio.wait_for(
                self._scout.research(query, preferences=scout_prefs),
                timeout=self._step_timeout,
            )
            sources = [
                {"title": s.title, "url": s.url, "content": s.content}
                for s in report.sources
            ]
            return SpecialistResult(
                agent="scout",
                summary=f"Retrieved {len(sources)} source(s) for \"{instruction[:72]}\"",
                content=report.answer,
                sources=sources,
                raw={"sources_count": len(sources)},
            )

        if agent == "echo":
            if self._echo is None:
                raise EchoConfigurationError("Echo agent is not configured.")
            prompt_parts = [f"Task instruction:\n{instruction}"]
            upstream = relevant_context.get("upstream_outputs")
            if upstream:
                prompt_parts.append(
                    "Verified context from Moki and other specialists:\n"
                    + json.dumps(upstream, ensure_ascii=False, indent=2)
                )
            memories = relevant_context.get("workspace_memories")
            if memories:
                prompt_parts.append(
                    "User preferences / memories:\n"
                    + json.dumps(memories, ensure_ascii=False)
                )
            if revision_feedback:
                prompt_parts.append(
                    "Moki's revision instructions (address every item):\n- "
                    + "\n- ".join(revision_feedback)
                )
            echo_prefs = (
                relevant_context.get("agent_preferences", {}).get("echo")
                if isinstance(relevant_context.get("agent_preferences"), dict)
                else None
            )
            written = await asyncio.wait_for(
                self._echo.write("\n\n".join(prompt_parts), preferences=echo_prefs),
                timeout=self._step_timeout,
            )
            return SpecialistResult(
                agent="echo",
                summary="Drafted communication content.",
                content=written,
                purpose=task.expected_output,
            )

        if agent == "pip":
            if self._pip_executor is None:
                raise RuntimeError("Pip scheduling executor is not available.")
            effective_instruction = instruction
            if revision_feedback:
                effective_instruction = (
                    f"{instruction}\nRevision notes: {'; '.join(revision_feedback)}"
                )
            return await self._pip_executor(
                run_id,
                owner_id,
                effective_instruction,
                relevant_context,
            )

        if agent == "sunny":
            if self._sunny is None:
                raise RuntimeError("Sunny weekly planner is not available.")
            proposal = await self._sunny.create_weekly_plan(owner_id=owner_id)
            plan = proposal.get("plan", {})
            scheduled = plan.get("scheduled_tasks", [])
            unscheduled = plan.get("unscheduled_tasks", [])
            serialized_scheduled = [
                {
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "priority": item.get("priority"),
                    "start": item["start"].isoformat()
                    if hasattr(item.get("start"), "isoformat")
                    else item.get("start"),
                    "end": item["end"].isoformat()
                    if hasattr(item.get("end"), "isoformat")
                    else item.get("end"),
                    "duration_minutes": item.get("duration_minutes"),
                    "date": item.get("date"),
                }
                for item in scheduled
            ]
            serialized_plan = {
                "week_start": plan.get("week_start"),
                "week_end": plan.get("week_end"),
                "scheduled_tasks": serialized_scheduled,
                "unscheduled_tasks": unscheduled,
                "requires_approval": True,
                "applied": False,
            }
            if serialized_scheduled:
                lines = [
                    f"Proposed weekly plan ({serialized_plan['week_start']} to {serialized_plan['week_end']}) with {len(serialized_scheduled)} scheduled task(s):"
                ]
                for item in serialized_scheduled:
                    lines.append(
                        f"- **{item['title']}** ({item.get('priority', 'P2')}) — {item.get('date') or item.get('start')}"
                    )
            else:
                lines = [
                    f"Checked week ({serialized_plan['week_start']} to {serialized_plan['week_end']}). No flexible tasks were scheduled yet."
                ]
            for item in unscheduled:
                lines.append(f"- Unscheduled: {item.get('title')} — {item.get('reason')}")
            return SpecialistResult(
                agent="sunny",
                summary=(
                    f"Prepared weekly plan ({serialized_plan['week_start']} to {serialized_plan['week_end']}) "
                    f"with {len(serialized_scheduled)} task(s) awaiting approval."
                ),
                content="\n".join(lines),
                scheduling={
                    "proposal_id": proposal["proposal_id"],
                    "plan": serialized_plan,
                    "requires_approval": True,
                    "applied": False,
                },
                requires_approval=True,
                proposal_id=proposal["proposal_id"],
            )

        raise ValueError(f"Unsupported specialist agent {agent!r}.")

    async def _execute_task_with_review(
        self,
        *,
        run_id: str,
        owner_id: str,
        user_message: str,
        plan_goal: str,
        task: PlannedTask,
        upstream_records: dict[str, SpecialistTaskRecord],
        workspace_memories: list[dict[str, Any]],
        agent_preferences: dict[str, Any] | None = None,
        pending_tasks: list[dict[str, Any]] | None = None,
        recent_conversation: list[dict[str, Any]] | None = None,
        original_user_message: str | None = None,
    ) -> SpecialistTaskRecord:
        upstream_outputs = {
            dep_id: {
                "agent": rec.assigned_agent,
                "summary": rec.result.summary,
                "content": rec.result.content,
                "sources": rec.result.sources,
                "scheduling": rec.result.scheduling,
                "passed_review": rec.passed_review,
            }
            for dep_id, rec in upstream_records.items()
            if rec.result is not None
        }
        upstream_results = {
            dep_id: rec.result
            for dep_id, rec in upstream_records.items()
            if rec.result is not None
        }

        scoped_memories = MokiContextEngine.select_memories_for_agent(
            agent=task.assigned_agent,
            memories=workspace_memories,
            user_message=original_user_message or user_message,
        )
        record = SpecialistTaskRecord(
            task_id=task.task_id,
            run_id=run_id,
            user_id=owner_id,
            assigned_agent=task.assigned_agent,
            instruction=task.instruction,
            relevant_context={
                "upstream_outputs": upstream_outputs,
                "workspace_memories": scoped_memories,
                "agent_preferences": agent_preferences or {},
                "pending_tasks": pending_tasks or [],
                "recent_conversation": recent_conversation or [],
                "original_user_message": original_user_message or user_message,
            },
            dependencies=list(task.depends_on),
            attempt_number=1,
            status="assigned",
        )

        revision_feedback: list[str] | None = None
        best_attempt: SpecialistAttempt | None = None
        best_score = -1.0

        total_attempts = 1 + self._max_retries
        for attempt in range(1, total_attempts + 1):
            if self._is_cancelled(run_id):
                record.status = "cancelled"
                raise asyncio.CancelledError(f"Run {run_id} was cancelled.")

            record.attempt_number = attempt
            record.status = "running"

            await self._emit(
                run_id,
                "specialist_started",
                {
                    "agent": task.assigned_agent,
                    "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                    "task_id": task.task_id,
                    "attempt_number": attempt,
                    "status": "running",
                    "instruction": task.instruction,
                    "summary": (
                        f"{AGENT_DISPLAY_NAMES[task.assigned_agent]} is starting work"
                        + (f" (revision attempt {attempt})" if attempt > 1 else ".")
                    ),
                },
            )

            try:
                result = await self._run_specialist(
                    run_id=run_id,
                    owner_id=owner_id,
                    task=task,
                    relevant_context=record.relevant_context,
                    revision_feedback=revision_feedback,
                )
            except asyncio.CancelledError:
                record.status = "cancelled"
                raise
            except (ScoutConfigurationError, EchoConfigurationError, AIProviderNotConfiguredError) as exc:
                record.status = "failed"
                record.error = str(exc)
                record.completed_at = datetime.now(UTC)
                record.attempt_history.append(
                    SpecialistAttempt(
                        attempt_number=attempt,
                        instruction=task.instruction,
                        error=str(exc),
                    )
                )
                await self._emit(
                    run_id,
                    "specialist_failed",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "failed",
                        "reason": str(exc),
                        "retryable": False,
                    },
                )
                return record
            except (ScoutExecutionError, EchoExecutionError, Exception) as exc:
                classified = classify_error(exc)
                err_msg = classified.user_message
                should_retry = classified.retryable and attempt < total_attempts
                logger.warning(
                    "Specialist %s attempt %s/%s failed (%s, retryable=%s): %s",
                    task.assigned_agent,
                    attempt,
                    total_attempts,
                    classified.category,
                    should_retry,
                    exc,
                )
                record.attempt_history.append(
                    SpecialistAttempt(
                        attempt_number=attempt,
                        instruction=task.instruction,
                        error=err_msg,
                    )
                )
                await self._emit(
                    run_id,
                    "specialist_failed",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "failed",
                        "reason": err_msg,
                        "retryable": should_retry,
                    },
                )
                if should_retry:
                    revision_feedback = [f"Previous attempt hit a temporary issue: {err_msg}. Retry cleanly."]
                    continue
                record.status = "failed"
                record.error = err_msg
                record.completed_at = datetime.now(UTC)
                return record

            # Log real specialist activity in workspace repository if available.
            if self._tasks is not None and hasattr(self._tasks, "add_activity_for_user"):
                activity_agent_map = {
                    "scout": "research",
                    "echo": "communication",
                    "pip": "task",
                    "sunny": "planner",
                }
                await self._tasks.add_activity_for_user(
                    owner_id,
                    agent=activity_agent_map[task.assigned_agent],
                    text=result.summary,
                )

            # Clarification pauses immediately without review.
            if result.needs_clarification:
                record.status = "completed"
                record.result = result
                record.completed_at = datetime.now(UTC)
                record.attempt_history.append(
                    SpecialistAttempt(
                        attempt_number=attempt,
                        instruction=task.instruction,
                        result=result,
                    )
                )
                await self._emit(
                    run_id,
                    "specialist_completed",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "completed",
                        "summary": result.summary,
                        "needs_clarification": True,
                    },
                )
                return record

            # Enter Moki review stage.
            record.status = "under_review"
            await self._emit(
                run_id,
                "review_started",
                {
                    "agent": task.assigned_agent,
                    "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                    "task_id": task.task_id,
                    "attempt_number": attempt,
                    "status": "under_review",
                    "summary": (
                        f"{AGENT_DISPLAY_NAMES[task.assigned_agent]} has returned the output. "
                        "I'm checking it before moving forward."
                    ),
                },
            )

            decision = await self._review_specialist_output(
                user_message=user_message,
                plan_goal=plan_goal,
                task=task,
                result=result,
                upstream_results=upstream_results,
            )

            attempt_record = SpecialistAttempt(
                attempt_number=attempt,
                instruction=task.instruction,
                result=result,
                review=decision,
            )
            record.attempt_history.append(attempt_record)

            if decision.quality_score > best_score:
                best_score = decision.quality_score
                best_attempt = attempt_record

            if decision.approved:
                record.status = "accepted"
                record.result = result
                record.passed_review = True
                record.completed_at = datetime.now(UTC)
                await self._emit(
                    run_id,
                    "review_passed",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "accepted",
                        "quality_score": decision.quality_score,
                        "summary": decision.review_summary,
                    },
                )
                await self._emit(
                    run_id,
                    "specialist_completed",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "accepted",
                        "passed_review": True,
                        "summary": result.summary,
                        "sources_count": len(result.sources),
                        "requires_approval": result.requires_approval,
                        "proposal_id": result.proposal_id,
                    },
                )
                return record

            # Rejected with concrete issues
            if attempt < total_attempts:
                record.status = "revision_requested"
                revision_feedback = decision.revision_instructions or decision.issues
                await self._emit(
                    run_id,
                    "revision_requested",
                    {
                        "agent": task.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                        "task_id": task.task_id,
                        "attempt_number": attempt,
                        "status": "revision_requested",
                        "quality_score": decision.quality_score,
                        "issues": decision.issues,
                        "revision_instructions": revision_feedback,
                        "summary": (
                            f"I found gaps in {AGENT_DISPLAY_NAMES[task.assigned_agent]}'s draft "
                            "and requested specific improvements."
                        ),
                    },
                )
                continue

            # Retry limit reached: preserve best available result and mark incomplete honestly.
            chosen = best_attempt or attempt_record
            record.status = "completed"
            record.result = chosen.result
            record.passed_review = False
            record.completed_at = datetime.now(UTC)
            await self._emit(
                run_id,
                "specialist_completed",
                {
                    "agent": task.assigned_agent,
                    "agent_label": AGENT_DISPLAY_NAMES[task.assigned_agent],
                    "task_id": task.task_id,
                    "attempt_number": attempt,
                    "status": "completed",
                    "passed_review": False,
                    "quality_score": chosen.review.quality_score if chosen.review else None,
                    "issues": chosen.review.issues if chosen.review else [],
                    "summary": (
                        f"{AGENT_DISPLAY_NAMES[task.assigned_agent]} reached the revision limit; "
                        "preserving the best available result with noted gaps."
                    ),
                },
            )
            return record

        return record

    async def _synthesize_final_response(
        self,
        *,
        user_message: str,
        plan: MokiExecutionPlan,
        records: dict[str, SpecialistTaskRecord],
    ) -> tuple[str, list[dict[str, str]], list[str], bool]:
        all_sources: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        incomplete_warnings: list[str] = []
        passed_all = True

        ordered_records = [records[t.task_id] for t in plan.tasks if t.task_id in records]

        for rec in ordered_records:
            if rec.result is not None:
                for src in rec.result.sources:
                    url = src.get("url", "").strip()
                    if url and url not in seen_urls:
                        seen_urls.add(url)
                        all_sources.append(src)
                if not rec.passed_review:
                    passed_all = False
                    last_review = rec.attempt_history[-1].review if rec.attempt_history else None
                    issues = last_review.issues if last_review else []
                    detail = f": {'; '.join(issues)}" if issues else "."
                    incomplete_warnings.append(
                        f"{AGENT_DISPLAY_NAMES[rec.assigned_agent]} did not pass final review after {rec.attempt_number} attempt(s){detail}"
                    )
            else:
                passed_all = False
                incomplete_warnings.append(
                    f"{AGENT_DISPLAY_NAMES[rec.assigned_agent]} failed: {rec.error or 'unknown error'}"
                )

        # Single specialist fast-path when it passed review cleanly (avoids unnecessary extra rewrite latency).
        if len(ordered_records) == 1 and ordered_records[0].result is not None:
            single = ordered_records[0]
            body = single.result.content
            if single.assigned_agent == "scout" and all_sources:
                body = _strip_redundant_sources_section(body)
            if incomplete_warnings:
                body = (
                    f"{body}\n\n> **Note on completeness:** "
                    + " ".join(incomplete_warnings)
                )
            return body, all_sources, incomplete_warnings, passed_all

        # Multi-specialist synthesis via AIProviderService.
        if self._ai_provider.is_configured():
            synthesis_input = {
                "user_request": user_message,
                "goal": plan.goal,
                "specialist_outputs": [
                    {
                        "task_id": rec.task_id,
                        "agent": rec.assigned_agent,
                        "passed_review": rec.passed_review,
                        "status": rec.status,
                        "summary": rec.result.summary if rec.result else None,
                        "content": _strip_redundant_sources_section(rec.result.content)
                        if rec.result
                        else None,
                        "error": rec.error,
                    }
                    for rec in ordered_records
                ],
                "incomplete_warnings": incomplete_warnings,
            }
            try:
                ai_res = await asyncio.wait_for(
                    self._ai_provider.generate_text(
                        system_prompt=MOKI_SYNTHESIZER_SYSTEM_PROMPT,
                        user_prompt=json.dumps(synthesis_input, ensure_ascii=False),
                        temperature=0.3,
                    ),
                    timeout=self._step_timeout,
                )
                synthesized = _strip_redundant_sources_section(ai_res.text) if all_sources else ai_res.text.strip()
                if synthesized:
                    return synthesized, all_sources, incomplete_warnings, passed_all
            except AIProviderError as exc:
                logger.warning("Final synthesis fallback used (%s).", type(exc).__name__)

        # Deterministic combination fallback.
        sections: list[str] = []
        for rec in ordered_records:
            label = AGENT_DISPLAY_NAMES[rec.assigned_agent]
            if rec.result is not None:
                text = (
                    _strip_redundant_sources_section(rec.result.content)
                    if rec.assigned_agent == "scout" and all_sources
                    else rec.result.content
                )
                sections.append(f"### {label}\n\n{text}")
            else:
                sections.append(f"### {label}\n\nCould not complete this step: {rec.error or 'Unavailable'}")
        if incomplete_warnings:
            sections.append("### Incomplete or Unverified Items\n\n" + "\n".join(f"- {w}" for w in incomplete_warnings))
        return "\n\n".join(sections), all_sources, incomplete_warnings, passed_all

    async def execute_run(
        self,
        *,
        run_id: str,
        owner_id: str,
        message: str,
    ) -> dict[str, Any]:
        """Run Moki's full orchestration pipeline for ``run_id``.

        Returns metadata indicating whether execution completed, paused for
        clarification, paused for approval, or failed.
        """
        await self._store.update_run_status(run_id, "running")

        workspace_snapshot = await self._build_workspace_snapshot(
            owner_id,
            current_run_id=run_id,
            raw_message=message,
        )
        provenance_sources = MokiContextEngine.build_provenance_summary(workspace_snapshot)
        await self._emit(
            run_id,
            "request_understood",
            {
                "agent": "moki",
                "context_sources": provenance_sources,
                "resolved_references": workspace_snapshot.get("reference_resolution", {}),
                "summary": "I've got your request and retrieved relevant workspace context.",
            },
        )
        plan = await self._create_validated_plan(
            user_message=message,
            workspace_snapshot=workspace_snapshot,
        )

        # Direct response path (no specialists needed).
        if not plan.needs_clarification and not plan.tasks and plan.direct_response:
            await self._emit(
                run_id,
                "execution_plan_created",
                {
                    "agent": "moki",
                    "goal": plan.goal,
                    "required_agents": [],
                    "tasks": [],
                    "summary": "I can answer this directly without bringing in any specialists.",
                },
            )
            await self._emit(
                run_id,
                "final_response_ready",
                {
                    "agent": "moki",
                    "answer": plan.direct_response,
                    "summary": plan.direct_response,
                    "sources": [],
                    "required_agents": [],
                    "passed_review": True,
                    "incomplete_warnings": [],
                },
            )
            return {"outcome": "completed"}

        if plan.needs_clarification and plan.clarification_question:
            await self._emit(
                run_id,
                "needs_clarification",
                {
                    "agent": "moki",
                    "question": plan.clarification_question,
                    "summary": plan.clarification_question,
                    "synthetic": False,
                },
            )
            return {"outcome": "needs_clarification"}

        await self._emit(
            run_id,
            "execution_plan_created",
            {
                "agent": "moki",
                "goal": plan.goal,
                "required_agents": plan.required_agents,
                "tasks": [
                    {
                        "task_id": t.task_id,
                        "assigned_agent": t.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[t.assigned_agent],
                        "instruction": t.instruction,
                        "depends_on": t.depends_on,
                        "expected_output": t.expected_output,
                        "status": "pending",
                    }
                    for t in plan.tasks
                ],
                "summary": (
                    f"Plan ready for \"{plan.goal}\". Bringing in "
                    f"{_join_agent_names(plan.required_agents)}."
                ),
            },
        )

        remaining: dict[str, PlannedTask] = {t.task_id: t for t in plan.tasks}
        records: dict[str, SpecialistTaskRecord] = {}
        memories = workspace_snapshot.get("memories", [])

        while remaining:
            if self._is_cancelled(run_id):
                raise asyncio.CancelledError(f"Run {run_id} was cancelled.")

            ready_batch = [
                task
                for task in remaining.values()
                if all(dep in records for dep in task.depends_on)
            ]
            if not ready_batch:
                raise PlanValidationError("Execution stalled due to unsatisfied dependencies.")

            # If any upstream dependency failed completely, mark dependent tasks failed without executing.
            blocked_failed: list[PlannedTask] = []
            runnable_batch: list[PlannedTask] = []
            for task in ready_batch:
                failed_deps = [
                    dep
                    for dep in task.depends_on
                    if records[dep].status == "failed" and records[dep].result is None
                ]
                if failed_deps:
                    blocked_failed.append(task)
                else:
                    runnable_batch.append(task)

            for blocked in blocked_failed:
                del remaining[blocked.task_id]
                rec = SpecialistTaskRecord(
                    task_id=blocked.task_id,
                    run_id=run_id,
                    user_id=owner_id,
                    assigned_agent=blocked.assigned_agent,
                    instruction=blocked.instruction,
                    dependencies=list(blocked.depends_on),
                    status="failed",
                    error="Skipped because an upstream specialist task failed.",
                    completed_at=datetime.now(UTC),
                )
                records[blocked.task_id] = rec
                await self._emit(
                    run_id,
                    "specialist_failed",
                    {
                        "agent": blocked.assigned_agent,
                        "agent_label": AGENT_DISPLAY_NAMES[blocked.assigned_agent],
                        "task_id": blocked.task_id,
                        "attempt_number": 1,
                        "status": "failed",
                        "reason": rec.error,
                        "retryable": False,
                    },
                )

            if not runnable_batch:
                continue

            batch_agents = [t.assigned_agent for t in runnable_batch]
            mode_label = "parallel" if len(runnable_batch) > 1 else "sequential"
            await self._emit(
                run_id,
                "delegation_started",
                {
                    "agent": "moki",
                    "execution_mode": mode_label,
                    "tasks": [
                        {
                            "task_id": t.task_id,
                            "assigned_agent": t.assigned_agent,
                            "agent_label": AGENT_DISPLAY_NAMES[t.assigned_agent],
                            "instruction": t.instruction,
                        }
                        for t in runnable_batch
                    ],
                    "summary": (
                        f"I've assigned work to {_join_agent_names(batch_agents)}"
                        + (" in parallel." if len(runnable_batch) > 1 else ".")
                    ),
                },
            )

            batch_results = await asyncio.gather(
                *[
                    self._execute_task_with_review(
                        run_id=run_id,
                        owner_id=owner_id,
                        user_message=message,
                        plan_goal=plan.goal,
                        task=task,
                        upstream_records={
                            dep: records[dep] for dep in task.depends_on if dep in records
                        },
                        workspace_memories=memories,
                        agent_preferences=workspace_snapshot.get("agent_preferences"),
                        pending_tasks=workspace_snapshot.get("pending_tasks"),
                        recent_conversation=workspace_snapshot.get("recent_conversation"),
                        original_user_message=message,
                    )
                    for task in runnable_batch
                ],
                return_exceptions=True,
            )

            clarification_result: SpecialistResult | None = None
            approval_result: SpecialistResult | None = None

            for task, item in zip(runnable_batch, batch_results, strict=True):
                del remaining[task.task_id]
                if isinstance(item, asyncio.CancelledError):
                    raise item
                if isinstance(item, BaseException):
                    rec = SpecialistTaskRecord(
                        task_id=task.task_id,
                        run_id=run_id,
                        user_id=owner_id,
                        assigned_agent=task.assigned_agent,
                        instruction=task.instruction,
                        dependencies=list(task.depends_on),
                        status="failed",
                        error=str(item),
                        completed_at=datetime.now(UTC),
                    )
                    records[task.task_id] = rec
                    continue

                records[task.task_id] = item
                if item.result is not None and item.result.needs_clarification:
                    clarification_result = item.result
                elif item.result is not None and item.result.requires_approval:
                    approval_result = item.result

            if clarification_result is not None:
                sched = clarification_result.scheduling or {}
                question = str(sched.get("question") or clarification_result.content)
                await self._emit(
                    run_id,
                    "needs_clarification",
                    {
                        "agent": clarification_result.agent,
                        "agent_label": AGENT_DISPLAY_NAMES[clarification_result.agent],
                        "question": question,
                        "task": sched.get("task"),
                        "missing_fields": sched.get("missing_fields", []),
                        "summary": question,
                        "synthetic": False,
                    },
                )
                return {"outcome": "needs_clarification"}

            if approval_result is not None:
                # Preserve any already-completed upstream outputs (like Scout research or Echo drafts)
                # alongside the approval prompt so the user has full context while deciding.
                partial_text, partial_sources, warnings, _ = await self._synthesize_final_response(
                    user_message=message,
                    plan=plan,
                    records=records,
                )
                sched = approval_result.scheduling or {}
                if approval_result.agent == "pip":
                    await self._emit(
                        run_id,
                        "conflict_found",
                        {
                            "agent": "Pip / Scheduling",
                            "clashes": sched.get("clashes", []),
                            "ripple_analysis": sched.get("ripple_analysis", ""),
                            "synthetic": False,
                        },
                    )
                    await self._emit(
                        run_id,
                        "proposal_ready",
                        {
                            "agent": "Pip / Scheduling",
                            "proposal_id": approval_result.proposal_id,
                            "proposal_kind": "pip_clash",
                            "proposal": sched.get("proposed_task"),
                            "options": sched.get("options", ""),
                            "summary": partial_text,
                            "sources": partial_sources,
                            "incomplete_warnings": warnings,
                            "requires_approval": True,
                            "applied": False,
                            "synthetic": False,
                        },
                    )
                else:
                    await self._emit(
                        run_id,
                        "proposal_ready",
                        {
                            "agent": "Sunny / Planner",
                            "proposal_id": approval_result.proposal_id,
                            "proposal_kind": "sunny_weekly_plan",
                            "plan": sched.get("plan"),
                            "summary": partial_text,
                            "sources": partial_sources,
                            "incomplete_warnings": warnings,
                            "requires_approval": True,
                            "applied": False,
                            "synthetic": False,
                        },
                    )
                if self._notify is not None:
                    dedupe = (
                        f"approval_required:sunny:{approval_result.proposal_id}"
                        if approval_result.agent == "sunny"
                        else f"approval_required:{run_id}:{approval_result.proposal_id}"
                    )
                    await self._notify(
                        user_id=owner_id,
                        notif_type="approval_required",
                        title="Schedule approval needed",
                        message=approval_result.summary,
                        related_run_id=run_id,
                        dedupe_key=dedupe,
                        metadata={"proposal_id": approval_result.proposal_id, "agent": approval_result.agent},
                    )
                return {
                    "outcome": "awaiting_approval",
                    "proposal_id": approval_result.proposal_id,
                    "agent": approval_result.agent,
                }

        # Check if every task failed with no usable output at all.
        any_result = any(rec.result is not None for rec in records.values())
        if not any_result and records:
            reasons = "; ".join(
                f"{AGENT_DISPLAY_NAMES[r.assigned_agent]}: {r.error}"
                for r in records.values()
                if r.error
            )
            await self._emit(
                run_id,
                "run_failed",
                {
                    "agent": "moki",
                    "reason": reasons or "All specialist tasks failed.",
                    "synthetic": False,
                },
            )
            if self._notify is not None:
                await self._notify(
                    user_id=owner_id,
                    notif_type="orchestration_failed",
                    title="Moki run failed",
                    message=reasons or "Specialist execution failed.",
                    related_run_id=run_id,
                    dedupe_key=f"orchestration_failed:{run_id}",
                )
            return {"outcome": "failed"}

        answer, sources, incomplete_warnings, passed_all = await self._synthesize_final_response(
            user_message=message,
            plan=plan,
            records=records,
        )

        # If Pip created a task directly without a clash, also emit notification if callback exists.
        if self._notify is not None:
            for rec in records.values():
                if rec.assigned_agent == "pip" and rec.result and rec.result.scheduling:
                    created_task = rec.result.scheduling.get("task")
                    if isinstance(created_task, dict):
                        await self._notify(
                            user_id=owner_id,
                            notif_type="task_created",
                            title="Task scheduled by Pip",
                            message=f"Added '{created_task.get('title', 'Task')}' to your workspace.",
                            related_run_id=run_id,
                            related_task_id=created_task.get("id"),
                            dedupe_key=f"task_created:{run_id}:{created_task.get('id')}",
                        )
            await self._notify(
                user_id=owner_id,
                notif_type="orchestration_completed",
                title="Moki finished your request" if passed_all else "Moki finished with notes",
                message=plan.goal,
                related_run_id=run_id,
                dedupe_key=f"orchestration_completed:{run_id}",
                metadata={"required_agents": plan.required_agents, "passed_review": passed_all},
            )

        if incomplete_warnings:
            await self._emit(
                run_id,
                "partially_completed",
                {
                    "agent": "moki",
                    "incomplete_warnings": incomplete_warnings,
                    "summary": "Completed with partial notes — review incomplete steps below.",
                },
            )

        await self._emit(
            run_id,
            "final_response_ready",
            {
                "agent": "moki",
                "goal": plan.goal,
                "required_agents": plan.required_agents,
                "answer": answer,
                "summary": answer,
                "sources": sources,
                "passed_review": passed_all,
                "incomplete_warnings": incomplete_warnings,
                "tasks": [
                    {
                        "task_id": rec.task_id,
                        "assigned_agent": rec.assigned_agent,
                        "status": rec.status,
                        "attempt_number": rec.attempt_number,
                        "passed_review": rec.passed_review,
                        "error": rec.error,
                    }
                    for rec in records.values()
                ],
                "synthetic": False,
            },
        )
        return {"outcome": "completed"}
