"""API routes for direct specialist agent execution (Scout and Echo)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.agents.echo import EchoAgent, EchoConfigurationError, EchoExecutionError
from app.agents.sage import SageAgent, SageAgentError
from app.agents.scout import ScoutAgent, ScoutConfigurationError, ScoutExecutionError
from app.api.deps import get_current_principal, get_settings
from app.api.schemas import (
    AgentExecuteRequest,
    AgentExecuteResponse,
    AgentSource,
    ErrorResponse,
)
from app.config import Settings
from app.security import Principal
from app.storage.interfaces import ProfileStore, ProgressionStore, TaskRepository

router = APIRouter(prefix="/agents", tags=["agents"])


def get_scout_agent(request: Request) -> ScoutAgent:
    """Return ScoutAgent stored on application state."""
    return request.app.state.scout_agent


def get_echo_agent(request: Request) -> EchoAgent:
    """Return EchoAgent stored on application state."""
    return request.app.state.echo_agent


def get_task_repository(request: Request) -> TaskRepository:
    """Return shared TaskRepository stored on application state."""
    return request.app.state.task_repository


def get_profile_store(request: Request) -> ProfileStore | None:
    """Return ProfileStore stored on application state if available."""
    return getattr(request.app.state, "profile_store", None)


def get_sage_agent(request: Request) -> SageAgent | None:
    return getattr(request.app.state, "sage_agent", None)


def get_progression_store(request: Request) -> ProgressionStore | None:
    return getattr(request.app.state, "progression_store", None)


@router.post(
    "/execute",
    status_code=status.HTTP_200_OK,
    response_model=AgentExecuteResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def execute_agent(
    payload: AgentExecuteRequest,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    scout_agent: ScoutAgent = Depends(get_scout_agent),
    echo_agent: EchoAgent = Depends(get_echo_agent),
    task_repository: TaskRepository = Depends(get_task_repository),
    profile_store: ProfileStore | None = Depends(get_profile_store),
    sage_agent: SageAgent | None = Depends(get_sage_agent),
    progression_store: ProgressionStore | None = Depends(get_progression_store),
) -> AgentExecuteResponse:
    """Execute a direct specialist request for Scout or Echo."""
    if len(payload.message) > settings.max_message_length:
        raise HTTPException(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            detail=f"message exceeds maximum length of {settings.max_message_length} characters.",
        )

    profile = (
        await profile_store.get_profile(principal.user_id)
        if profile_store is not None
        else None
    )

    try:
        if payload.agent == "scout":
            scout_prefs = (
                profile.agent_preferences.scout.model_dump()
                if profile is not None
                else None
            )
            report = await scout_agent.research(payload.message, preferences=scout_prefs)
            await task_repository.add_activity_for_user(
                principal.user_id,
                agent="research",
                text=f"Researched \"{payload.message[:80]}\" ({len(report.sources)} source(s))",
            )
            return AgentExecuteResponse(
                agent="scout",
                answer=report.answer,
                sources=[
                    AgentSource(title=s.title, url=s.url, content=s.content)
                    for s in report.sources
                ],
            )

        if payload.agent == "sage":
            if progression_store is not None:
                prog = await progression_store.get_or_create_progression(principal.user_id)
                if not prog.sage_unlocked:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Sage is locked. Reach 500 Moki Coins and a 5-day streak to unlock Sage.",
                    )
            if sage_agent is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Sage agent is not configured.",
                )
            all_memories = await task_repository.list_memories_for_user(principal.user_id)
            knowledge_docs = [
                m
                for m in all_memories
                if m.get("memory_category") == "knowledge" or m.get("source_type") == "uploaded_doc"
            ]
            pending_tasks = [
                t
                for t in await task_repository.list_for_user(principal.user_id)
                if t.get("status") != "completed"
            ]
            sage_res = await sage_agent.answer(
                payload.message,
                profile=profile,
                mode=payload.mode,
                difficulty=payload.difficulty,
                knowledge_docs=knowledge_docs,
                study_tasks=pending_tasks,
            )
            await task_repository.add_activity_for_user(
                principal.user_id,
                agent="research",
                text=f"Studied ({payload.mode}) \"{payload.message[:65]}\" with Sage",
            )
            return AgentExecuteResponse(
                agent="sage",
                answer=sage_res["answer"],
                sources=[],
                referenced_docs=sage_res.get("referenced_docs") or [],
                suggested_study_tasks=sage_res.get("suggested_study_tasks") or [],
            )

        echo_prefs = (
            profile.agent_preferences.echo.model_dump()
            if profile is not None
            else None
        )
        answer = await echo_agent.write(payload.message, preferences=echo_prefs)
        await task_repository.add_activity_for_user(
            principal.user_id,
            agent="communication",
            text=f"Drafted writing response for \"{payload.message[:80]}\"",
        )
        return AgentExecuteResponse(
            agent="echo",
            answer=answer,
            sources=[],
        )
    except (ScoutConfigurationError, EchoConfigurationError, SageAgentError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (ScoutExecutionError, EchoExecutionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
