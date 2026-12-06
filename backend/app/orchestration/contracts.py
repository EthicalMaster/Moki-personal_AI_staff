"""Typed contracts and validation for Moki orchestration plans, specialist tasks, and reviews."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SpecialistAgentId = Literal["scout", "echo", "pip", "sunny"]

ALLOWED_SPECIALIST_AGENTS: frozenset[str] = frozenset({"scout", "echo", "pip", "sunny"})

SpecialistTaskStatus = Literal[
    "pending",
    "assigned",
    "running",
    "completed",
    "failed",
    "under_review",
    "revision_requested",
    "accepted",
    "cancelled",
]


class PlanValidationError(ValueError):
    """Raised when an execution plan fails structural, allowlist, or DAG validation."""


class PlannedTask(BaseModel):
    """A single validated specialist task inside Moki's execution plan."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(..., min_length=1, max_length=64)
    assigned_agent: SpecialistAgentId
    instruction: str = Field(..., min_length=1, max_length=2000)
    depends_on: list[str] = Field(default_factory=list)
    expected_output: str = Field(..., min_length=1, max_length=500)
    status: SpecialistTaskStatus = "pending"


class MokiExecutionPlan(BaseModel):
    """Structured execution plan produced by Moki's planner and validated by backend rules."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Field(..., min_length=1, max_length=500)
    needs_clarification: bool = False
    clarification_question: str | None = None
    direct_response: str | None = None
    required_agents: list[SpecialistAgentId] = Field(default_factory=list)
    tasks: list[PlannedTask] = Field(default_factory=list)


class SpecialistResult(BaseModel):
    """Structured specialist output returned to Moki for review and synthesis."""

    agent: SpecialistAgentId
    summary: str
    content: str
    purpose: str | None = None
    sources: list[dict[str, str]] = Field(default_factory=list)
    scheduling: dict[str, Any] | None = None
    requires_approval: bool = False
    needs_clarification: bool = False
    proposal_id: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class ReviewDecision(BaseModel):
    """Structured evaluation returned by Moki's review stage."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    quality_score: float = Field(..., ge=0.0, le=10.0)
    issues: list[str] = Field(default_factory=list)
    revision_instructions: list[str] = Field(default_factory=list)
    user_attention_required: bool = False
    review_summary: str = Field(..., min_length=1, max_length=1000)

    @model_validator(mode="after")
    def ensure_concrete_issues_when_rejected(self) -> "ReviewDecision":
        cleaned_issues = [item.strip() for item in self.issues if isinstance(item, str) and item.strip()]
        cleaned_revisions = [
            item.strip() for item in self.revision_instructions if isinstance(item, str) and item.strip()
        ]
        self.issues = cleaned_issues
        self.revision_instructions = cleaned_revisions

        # A low score alone must not reject work without concrete issues.
        if not self.approved and not self.issues:
            self.approved = True
        if not self.approved and not self.revision_instructions:
            self.revision_instructions = [
                f"Address the following issue(s): {'; '.join(self.issues)}"
            ]
        return self


class SpecialistAttempt(BaseModel):
    """Preserved record of a single specialist execution attempt and Moki's review."""

    attempt_number: int = Field(..., ge=1)
    instruction: str
    result: SpecialistResult | None = None
    error: str | None = None
    review: ReviewDecision | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SpecialistTaskRecord(BaseModel):
    """Backend-owned lifecycle record for a delegated specialist task."""

    task_id: str
    run_id: str
    user_id: str
    assigned_agent: SpecialistAgentId
    instruction: str
    relevant_context: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    attempt_number: int = 1
    status: SpecialistTaskStatus = "pending"
    result: SpecialistResult | None = None
    error: str | None = None
    passed_review: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    attempt_history: list[SpecialistAttempt] = Field(default_factory=list)


def validate_execution_plan(
    raw_plan: dict[str, Any],
    *,
    max_tasks: int = 8,
) -> MokiExecutionPlan:
    """Validate raw planner output against allowlists, dependencies, and cycle freedom."""
    if not isinstance(raw_plan, dict):
        raise PlanValidationError("Execution plan must be a JSON object.")

    goal = str(raw_plan.get("goal") or "").strip()
    if not goal:
        raise PlanValidationError("Execution plan must include a non-empty goal.")

    needs_clarification = bool(raw_plan.get("needs_clarification", False))
    raw_question = raw_plan.get("clarification_question")
    clarification_question = (
        raw_question.strip() if isinstance(raw_question, str) and raw_question.strip() else None
    )
    if needs_clarification and not clarification_question:
        raise PlanValidationError(
            "Plan marked needs_clarification=true must include a clarification_question."
        )

    raw_direct = raw_plan.get("direct_response")
    direct_response = (
        raw_direct.strip() if isinstance(raw_direct, str) and raw_direct.strip() else None
    )

    raw_required = raw_plan.get("required_agents", [])
    if not isinstance(raw_required, list):
        raise PlanValidationError("required_agents must be a list.")

    required_agents: list[SpecialistAgentId] = []
    for agent in raw_required:
        if not isinstance(agent, str):
            raise PlanValidationError(f"Unsupported agent entry {agent!r} in required_agents.")
        normalized_agent = agent.strip().lower()
        if normalized_agent not in ALLOWED_SPECIALIST_AGENTS:
            raise PlanValidationError(
                f"Unknown specialist agent {agent!r}. Allowed: {sorted(ALLOWED_SPECIALIST_AGENTS)}."
            )
        if normalized_agent not in required_agents:
            required_agents.append(normalized_agent)  # type: ignore[arg-type]

    raw_tasks = raw_plan.get("tasks", [])
    if not isinstance(raw_tasks, list):
        raise PlanValidationError("tasks must be a list.")
    if len(raw_tasks) > max_tasks:
        raise PlanValidationError(f"Plan exceeds maximum allowed task count ({max_tasks}).")

    seen_ids: set[str] = set()
    validated_tasks: list[PlannedTask] = []

    for item in raw_tasks:
        if not isinstance(item, dict):
            raise PlanValidationError("Each task in the plan must be an object.")

        task_id = str(item.get("task_id") or "").strip()
        if not task_id:
            raise PlanValidationError("Every planned task must include a non-empty task_id.")
        if task_id in seen_ids:
            raise PlanValidationError(f"Duplicate task_id {task_id!r} in execution plan.")
        seen_ids.add(task_id)

        raw_agent = item.get("assigned_agent")
        if not isinstance(raw_agent, str):
            raise PlanValidationError(f"Task {task_id!r} is missing a valid assigned_agent.")
        agent_name = raw_agent.strip().lower()
        if agent_name not in ALLOWED_SPECIALIST_AGENTS:
            raise PlanValidationError(
                f"Task {task_id!r} references unknown specialist {raw_agent!r}."
            )

        instruction = str(item.get("instruction") or "").strip()
        if not instruction:
            raise PlanValidationError(f"Task {task_id!r} must include a non-empty instruction.")

        expected_output = str(
            item.get("expected_output") or "Structured specialist output addressing the instruction."
        ).strip()

        raw_deps = item.get("depends_on", [])
        if not isinstance(raw_deps, list):
            raise PlanValidationError(f"Task {task_id!r} depends_on must be a list.")
        deps: list[str] = []
        for dep in raw_deps:
            if not isinstance(dep, str) or not dep.strip():
                raise PlanValidationError(f"Task {task_id!r} has an invalid dependency entry {dep!r}.")
            cleaned_dep = dep.strip()
            if cleaned_dep == task_id:
                raise PlanValidationError(f"Task {task_id!r} cannot depend on itself.")
            if cleaned_dep not in deps:
                deps.append(cleaned_dep)

        validated_tasks.append(
            PlannedTask(
                task_id=task_id,
                assigned_agent=agent_name,  # type: ignore[arg-type]
                instruction=instruction,
                depends_on=deps,
                expected_output=expected_output,
                status="pending",
            )
        )

    # Validate dependency targets exist and check for cycles (Kahn's topological sort).
    task_map = {t.task_id: t for t in validated_tasks}
    in_degree: dict[str, int] = {t.task_id: 0 for t in validated_tasks}
    dependents: dict[str, list[str]] = {t.task_id: [] for t in validated_tasks}

    for task in validated_tasks:
        for dep in task.depends_on:
            if dep not in task_map:
                raise PlanValidationError(
                    f"Task {task.task_id!r} depends on unknown task_id {dep!r}."
                )
            in_degree[task.task_id] += 1
            dependents[dep].append(task.task_id)

    queue = [tid for tid, deg in in_degree.items() if deg == 0]
    visited = 0
    while queue:
        current = queue.pop(0)
        visited += 1
        for child in dependents[current]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                queue.append(child)

    if visited != len(validated_tasks):
        raise PlanValidationError("Execution plan contains a dependency cycle.")

    # Align required_agents with the tasks actually scheduled.
    task_agents: list[SpecialistAgentId] = []
    for task in validated_tasks:
        if task.assigned_agent not in task_agents:
            task_agents.append(task.assigned_agent)

    if not needs_clarification and not validated_tasks and not direct_response:
        raise PlanValidationError(
            "Plan must either ask a clarification question, include specialist tasks, or provide a direct_response."
        )

    return MokiExecutionPlan(
        goal=goal,
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
        direct_response=direct_response,
        required_agents=task_agents if task_agents else required_agents,
        tasks=validated_tasks,
    )
