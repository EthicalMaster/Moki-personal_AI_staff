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
MemoryBucket = Literal["profile", "knowledge", "experience", "conversation"]
MemorySourceType = Literal[
    "user_explicit",
    "uploaded_doc",
    "task_outcome",
    "conversation_summary",
    "ai_inferred",
]
MemoryConfidence = Literal["confirmed", "inferred"]
MemoryAgentId = Literal["moki", "scout", "sunny", "pip", "echo", "sage"]
TaskStatus = Literal["pending", "completed"]


def _validate_iso_datetime(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 datetime string.") from exc
    return cleaned


def _find_duplicate_pending_task(
    tasks: list[dict[str, Any]],
    *,
    title: str,
    start: str | None = None,
    exclude_task_id: str | None = None,
) -> dict[str, Any] | None:
    needle = " ".join(title.lower().split())
    if not needle:
        return None
    target_day = start[:10] if isinstance(start, str) and len(start) >= 10 else None
    for item in tasks:
        if item.get("status") == "completed":
            continue
        if exclude_task_id and item.get("id") == exclude_task_id:
            continue
        existing_title = " ".join(str(item.get("title") or "").lower().split())
        if existing_title != needle:
            continue
        if target_day and isinstance(item.get("start"), str) and item["start"][:10] != target_day:
            continue
        return item
    return None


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
    allow_duplicate: bool = False

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("deadline", "start", "end")
    @classmethod
    def validate_dates(cls, value: str | None, info: Any) -> str | None:
        return _validate_iso_datetime(value, str(info.field_name))


class UpdateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    priority: Literal["P0", "P1", "P2", "high", "medium", "low"] | None = None
    due_label: str | None = Field(default=None, max_length=100)
    deadline: str | None = None
    start: str | None = None
    end: str | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=720)
    task_type: Literal["fixed", "flexible"] | None = None
    note: str | None = Field(default=None, max_length=500)
    allow_overlap: bool = False

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("deadline", "start", "end")
    @classmethod
    def validate_dates(cls, value: str | None, info: Any) -> str | None:
        return _validate_iso_datetime(value, str(info.field_name))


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
    text: str = Field(..., min_length=1, max_length=2000)
    memory_category: MemoryBucket = "profile"
    title: str | None = Field(default=None, max_length=160)
    source_type: MemorySourceType = "user_explicit"
    source_label: str | None = Field(default=None, max_length=160)
    confidence: MemoryConfidence = "confirmed"
    agent_access: list[MemoryAgentId] = Field(
        default_factory=lambda: ["moki", "scout", "sunny", "pip", "echo", "sage"]
    )

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text must not be blank")
        return cleaned


class UpdateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory | None = None
    memory_category: MemoryBucket | None = None
    title: str | None = Field(default=None, max_length=160)
    text: str | None = Field(default=None, min_length=1, max_length=20000)
    confidence: MemoryConfidence | None = None
    agent_access: list[MemoryAgentId] | None = None

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text must not be blank")
        return cleaned


class UploadKnowledgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=160)
    content: str = Field(..., min_length=1, max_length=20000)
    source_label: str | None = Field(default=None, max_length=160)
    agent_access: list[MemoryAgentId] = Field(
        default_factory=lambda: ["moki", "sage", "scout", "echo"]
    )

    @field_validator("title", "content")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("field must not be blank")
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
    if payload.start and payload.end:
        start_dt = datetime.fromisoformat(payload.start.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(payload.end.replace("Z", "+00:00"))
        if end_dt <= start_dt:
            raise HTTPException(
                status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
                detail="Task end time must be after start time.",
            )

    existing_tasks = await repo.list_for_user(principal.user_id)
    if not payload.allow_duplicate:
        duplicate = _find_duplicate_pending_task(
            existing_tasks,
            title=payload.title,
            start=payload.start,
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate pending task '{duplicate.get('title')}' already exists (id: {duplicate.get('id')}).",
            )

    task_id = f"task-{uuid4().hex[:10]}"
    now_iso = datetime.now(UTC).isoformat()
    priority = _normalize_priority(payload.priority, payload.deadline)
    computed_duration = payload.duration_minutes or 60
    if payload.start and payload.end:
        s_dt = datetime.fromisoformat(payload.start.replace("Z", "+00:00"))
        e_dt = datetime.fromisoformat(payload.end.replace("Z", "+00:00"))
        computed_duration = max(5, int((e_dt - s_dt).total_seconds() // 60))

    task: dict[str, Any] = {
        "id": task_id,
        "title": payload.title,
        "note": payload.note,
        "start": payload.start,
        "end": payload.end,
        "duration_minutes": computed_duration,
        "deadline": payload.deadline,
        "due_label": payload.due_label,
        "priority": priority,
        "task_type": "fixed" if payload.start and payload.end else payload.task_type,
        "agent": payload.agent,
        "status": "pending",
        "created_at": now_iso,
        "updated_at": now_iso,
        "manual_edited": False,
        "change_history": [
            {
                "timestamp": now_iso,
                "action": "created",
                "source": "user",
                "summary": f"Created task '{payload.title}'",
            }
        ],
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
    """Update task details, schedule window, priority, duration, note, or status."""
    before_tasks = await repo.list_for_user(principal.user_id)
    before_task = next((t for t in before_tasks if t.get("id") == task_id), None)
    if before_task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task '{task_id}' was not found.",
        )
    was_completed = before_task.get("status") == "completed"

    fields_set = payload.model_fields_set
    now_iso = datetime.now(UTC).isoformat()
    updates: dict[str, Any] = {"id": task_id, "updated_at": now_iso}
    changed_fields: list[str] = []

    if "status" in fields_set and payload.status is not None:
        updates["status"] = payload.status
        updates["completed_at"] = now_iso if payload.status == "completed" else None
        changed_fields.append(f"status={payload.status}")

    if "title" in fields_set and payload.title is not None:
        updates["title"] = payload.title
        changed_fields.append("title")

    if "note" in fields_set:
        updates["note"] = payload.note.strip() if isinstance(payload.note, str) and payload.note.strip() else None
        changed_fields.append("note")

    if "due_label" in fields_set:
        updates["due_label"] = (
            payload.due_label.strip() if isinstance(payload.due_label, str) and payload.due_label.strip() else None
        )
        changed_fields.append("due_label")

    if "deadline" in fields_set:
        updates["deadline"] = payload.deadline
        changed_fields.append("deadline")

    new_start = payload.start if "start" in fields_set else before_task.get("start")
    new_end = payload.end if "end" in fields_set else before_task.get("end")
    if "start" in fields_set:
        updates["start"] = payload.start
        changed_fields.append("start")
    if "end" in fields_set:
        updates["end"] = payload.end
        changed_fields.append("end")

    if new_start and new_end:
        start_dt = datetime.fromisoformat(str(new_start).replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(str(new_end).replace("Z", "+00:00"))
        if end_dt <= start_dt:
            raise HTTPException(
                status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
                detail="Task end time must be after start time.",
            )
        if ("start" in fields_set or "end" in fields_set) and not payload.allow_overlap:
            other_tasks = [t for t in before_tasks if t.get("id") != task_id]
            clash_check = TaskScheduler(other_tasks).add_task(
                str(updates.get("title") or before_task.get("title") or "Task"),
                str(new_start),
                str(new_end),
                updates.get("deadline", before_task.get("deadline")),
            )
            if clash_check["status"] == "clash":
                clash_names = ", ".join(c.get("title", "another task") for c in clash_check["clashes"])
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Updated time overlaps with {clash_names}. Choose another slot or confirm overlap.",
                )
        updates["duration_minutes"] = (
            payload.duration_minutes
            if "duration_minutes" in fields_set and payload.duration_minutes is not None
            else max(5, int((end_dt - start_dt).total_seconds() // 60))
        )
        updates["task_type"] = "fixed"
    elif "task_type" in fields_set and payload.task_type is not None:
        updates["task_type"] = payload.task_type
        changed_fields.append("task_type")

    if "duration_minutes" in fields_set and payload.duration_minutes is not None and not (new_start and new_end):
        updates["duration_minutes"] = payload.duration_minutes
        changed_fields.append("duration_minutes")

    if "priority" in fields_set and payload.priority is not None:
        updates["priority"] = _normalize_priority(payload.priority, updates.get("deadline"))
        changed_fields.append(f"priority={updates['priority']}")

    if any(k in fields_set for k in ("title", "priority", "deadline", "start", "end", "duration_minutes", "note", "due_label")):
        updates["manual_edited"] = True
        updates["needs_review_reason"] = None

    history = list(before_task.get("change_history") or [])
    if changed_fields:
        history.append(
            {
                "timestamp": now_iso,
                "action": "updated",
                "source": "user",
                "summary": f"Updated {', '.join(changed_fields)}",
            }
        )
        updates["change_history"] = history[-20:]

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
    elif changed_fields:
        await repo.add_activity_for_user(
            principal.user_id,
            agent=updated.get("agent", "task"),
            text=f"Edited task '{updated.get('title', task_id)}' ({', '.join(changed_fields)})",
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
    """Save a user-scoped memory across Profile, Knowledge, Experience, or Conversation."""
    memory = await repo.add_memory_for_user(
        principal.user_id,
        {
            "category": payload.category,
            "memory_category": payload.memory_category,
            "title": payload.title.strip() if payload.title else None,
            "text": payload.text,
            "source_type": payload.source_type,
            "source_label": payload.source_label,
            "confidence": payload.confidence,
            "agent_access": payload.agent_access,
        },
    )
    return {"memory": memory}


@router.post("/memories/knowledge/upload", status_code=status.HTTP_201_CREATED)
async def upload_knowledge_material(
    payload: UploadKnowledgeRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Upload study material or reference document text into Knowledge Memory."""
    memory = await repo.add_memory_for_user(
        principal.user_id,
        {
            "category": "Goals",
            "memory_category": "knowledge",
            "title": payload.title,
            "text": payload.content,
            "source_type": "uploaded_doc",
            "source_label": payload.source_label or payload.title,
            "confidence": "confirmed",
            "agent_access": payload.agent_access,
        },
    )
    await repo.add_activity_for_user(
        principal.user_id,
        agent="research",
        text=f"Uploaded study/knowledge document '{payload.title}'",
    )
    return {"memory": memory}


@router.patch("/memories/{memory_id}")
async def update_memory(
    memory_id: str,
    payload: UpdateMemoryRequest,
    principal: Principal = Depends(get_current_principal),
    repo: TaskRepository = Depends(get_task_repository),
) -> dict[str, Any]:
    """Edit memory text, category, confidence ('confirmed'/'inferred'), or agent access."""
    updates: dict[str, Any] = {}
    if payload.category is not None:
        updates["category"] = payload.category
    if payload.memory_category is not None:
        updates["memory_category"] = payload.memory_category
    if payload.title is not None:
        updates["title"] = payload.title.strip() or None
    if payload.text is not None:
        updates["text"] = payload.text
    if payload.confidence is not None:
        updates["confidence"] = payload.confidence
    if payload.agent_access is not None:
        updates["agent_access"] = payload.agent_access

    if not hasattr(repo, "update_memory_for_user"):
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Memory updates are not supported by the active repository.",
        )

    updated = await repo.update_memory_for_user(principal.user_id, memory_id, updates)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Memory '{memory_id}' was not found.",
        )
    return {"memory": updated}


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
