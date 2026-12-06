"""Authenticated workspace APIs for tasks, routines, memories, and live activity."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.scheduling import TaskScheduler
from app.api.deps import get_current_principal
from app.security import Principal
from app.services.notifications import NotificationService
from app.storage.interfaces import TaskRepository

router = APIRouter(tags=["workspace"])

MemoryCategory = Literal["Preferences", "People", "Goals", "Routines"]
TaskStatus = Literal["pending", "completed"]


class CreateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=300)
    priority: Literal["P0", "P1", "P2", "high", "medium", "low"] | None = None
    due_label: str | None = Field(default=None, max_length=100)
    deadline: str | None = None
    start: str | None = None
    end: str | None = None
    duration_minutes: int | None = Field(default=60, ge=5, le=720)
    task_type: Literal["fixed", "flexible"] = "flexible"
    agent: Literal["research", "planner", "task", "communication"] = "task"
    note: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned


class UpdateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)


class CreateRoutineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    days: list[str] = Field(..., min_length=1)
    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned


class CreateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory = "Preferences"
    text: str = Field(..., min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text must not be blank")
        return cleaned


def get_task_repository(request: Request) -> TaskRepository:
    return request.app.state.task_repository


def get_notification_service(request: Request) -> NotificationService | None:
    return getattr(request.app.state, "notification_service", None)


def get_progression_service(request: Request) -> Any:
    return getattr(request.app.state, "progression_service", None)


def _normalize_priority(raw: str | None, deadline: str | None) -> str:
    mapping = {
        "P0": "P0",
        "P1": "P1",
        "P2": "P2",
        "high": "P0",
        "medium": "P1",
        "low": "P2",
    }
    if raw and raw in mapping:
        return mapping[raw]
    if deadline:
        try:
            return TaskScheduler().compute_priority(deadline)
        except ValueError:
            pass
    return "P2"


@router.get("/workspace/state")
async def get_workspace_state(
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Return all live tasks, routines, memories, and crew activity for the caller."""
    tasks = await repo.list_for_user(principal.user_id)
    routines = await repo.list_routines_for_user(principal.user_id)
    memories = await repo.list_memories_for_user(principal.user_id)
    activities = await repo.list_activities_for_user(principal.user_id)
    return {
        "user_id": principal.user_id,
        "tasks": tasks,
        "routines": routines,
        "memories": memories,
        "activities": activities,
    }


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: CreateTaskRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
    notifier: NotificationService | None = Depends(get_notification_service),
) -> dict[str, Any]:
    """Create a task in the shared backend repository used by Pip and Sunny."""
    task_id = f"task-{uuid4().hex[:10]}"
    priority = _normalize_priority(payload.priority, payload.deadline)
    task: dict[str, Any] = {
        "id": task_id,
        "title": payload.title,
        "note": payload.note,
        "start": payload.start,
        "end": payload.end,
        "duration_minutes": payload.duration_minutes or 60,
        "deadline": payload.deadline,
        "due_label": payload.due_label,
        "priority": priority,
        "task_type": "fixed" if payload.start and payload.end else payload.task_type,
        "agent": payload.agent,
        "status": "pending",
        "created_at": datetime.now(UTC).isoformat(),
    }
    await repo.add_for_user(principal.user_id, task)
    await repo.add_activity_for_user(
        principal.user_id,
        agent=payload.agent,
        text=f"Added task '{payload.title}'",
    )
    if notifier is not None:
        await notifier.notify(
            user_id=principal.user_id,
            notif_type="task_created",
            title="Task created",
            message=f"Added '{payload.title}' to your tasks.",
            related_task_id=task_id,
            dedupe_key=f"task_created:workspace:{task_id}",
        )
    return {"task": task}


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: str,
    payload: UpdateTaskRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
    notifier: NotificationService | None = Depends(get_notification_service),
    progression_service: Any = Depends(get_progression_service),
) -> dict[str, Any]:
    """Update a task's completion status or title."""
    before_tasks = await repo.list_for_user(principal.user_id)
    before_task = next((t for t in before_tasks if t.get("id") == task_id), None)
    was_completed = before_task is not None and before_task.get("status") == "completed"

    updates: dict[str, Any] = {"id": task_id}
    if payload.status is not None:
        updates["status"] = payload.status
        updates["completed_at"] = (
            datetime.now(UTC).isoformat() if payload.status == "completed" else None
        )
    if payload.title is not None:
        updates["title"] = payload.title.strip()

    try:
        await repo.update_tasks_for_user(principal.user_id, [updates])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    tasks = await repo.list_for_user(principal.user_id)
    updated = next((t for t in tasks if t.get("id") == task_id), None)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task '{task_id}' was not found.",
        )
    if payload.status is not None:
        verb = "Completed" if payload.status == "completed" else "Reopened"
        await repo.add_activity_for_user(
            principal.user_id,
            agent=updated.get("agent", "task"),
            text=f"{verb} task '{updated.get('title', task_id)}'",
        )
        if payload.status == "completed" and notifier is not None:
            await notifier.notify(
                user_id=principal.user_id,
                notif_type="task_completed",
                title="Task completed",
                message=f"Marked '{updated.get('title', task_id)}' as done.",
                related_task_id=task_id,
            )
        if payload.status == "completed" and not was_completed and progression_service is not None:
            await progression_service.record_task_completed(
                principal.user_id,
                str(updated.get("title", task_id)),
            )
    return {"task": updated}


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: str,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Delete a task from the shared backend repository."""
    deleted = await repo.delete_for_user(principal.user_id, task_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task '{task_id}' was not found.",
        )
    return {"deleted": True, "id": task_id}


@router.post("/routines", status_code=status.HTTP_201_CREATED)
async def create_routine(
    payload: CreateRoutineRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Add a protected routine block for Sunny's weekly planner."""
    routine = {
        "id": f"routine-{uuid4().hex[:10]}",
        "title": payload.title,
        "days": payload.days,
        "start_time": payload.start_time,
        "end_time": payload.end_time,
    }
    await repo.add_routine_for_user(principal.user_id, routine)
    await repo.add_activity_for_user(
        principal.user_id,
        agent="planner",
        text=f"Protected routine '{payload.title}' ({payload.start_time}-{payload.end_time})",
    )
    return {"routine": routine}


@router.delete("/routines/{routine_id}")
async def delete_routine(
    routine_id: str,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Delete a protected routine block."""
    deleted = await repo.delete_routine_for_user(principal.user_id, routine_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Routine '{routine_id}' was not found.",
        )
    return {"deleted": True, "id": routine_id}


@router.post("/memories", status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: CreateMemoryRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Save a user preference or context memory."""
    memory = await repo.add_memory_for_user(
        principal.user_id,
        {"category": payload.category, "text": payload.text},
    )
    return {"memory": memory}


@router.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Forget a saved memory."""
    deleted = await repo.delete_memory_for_user(principal.user_id, memory_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Memory '{memory_id}' was not found.",
        )
    return {"deleted": True, "id": memory_id}
