"""API routes for creating workflow runs and streaming run events over SSE."""

from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.api.deps import get_current_principal, get_runner, get_settings, get_store
from app.api.runner import RunRunner
from app.api.schemas import (
    TERMINAL_RUN_STATUSES,
    ApprovalRequest,
    ApprovalResponse,
    CancelRunResponse,
    CreateRunRequest,
    CreateRunResponse,
    ErrorResponse,
    ReplyRunRequest,
    RunDetailResponse,
    RunEvent,
    RunEventRecord,
    RunListResponse,
    RunSummaryItem,
)
from app.config import Settings
from app.security import Principal
from app.storage.interfaces import ApprovalConflictError, RunNotFoundError, RunStore

router = APIRouter(prefix="/runs", tags=["runs"])


_REPLAY_TERMINAL_EVENTS: frozenset[str] = frozenset(
    {
        "plan_saved",
        "final_response_ready",
        "run_failed",
        "run_cancelled",
        "needs_clarification",
    }
)

_LIVE_TERMINAL_EVENTS: frozenset[str] = frozenset(
    {
        *_REPLAY_TERMINAL_EVENTS,
        "proposal_ready",
    }
)


def _parse_last_event_id(raw_value: str | None) -> int:
    if raw_value is None or raw_value.strip() == "":
        return 0
    cleaned = raw_value.strip()
    if not cleaned.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Last-Event-ID header must be a non-negative integer.",
        )
    return int(cleaned)


def _format_sse_event(event: RunEvent) -> str:
    return f"id: {event.seq}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CreateRunResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def create_run(
    payload: CreateRunRequest,
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
    runner: RunRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
) -> CreateRunResponse:
    """Create a workflow run owned by the caller and start execution."""
    if len(payload.message) > settings.max_message_length:
        raise HTTPException(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            detail=f"message exceeds maximum length of {settings.max_message_length} characters.",
        )

    record = await store.create_run(owner_id=principal.user_id, message=payload.message)
    await runner.start(record.run_id, record.message)
    return CreateRunResponse(
        run_id=record.run_id,
        status=record.status,
        created_at=record.created_at,
    )


@router.get(
    "",
    response_model=RunListResponse,
    responses={401: {"model": ErrorResponse}},
)
async def list_runs(
    limit: int = Query(default=15, ge=1, le=50),
    include_events: bool = Query(default=False),
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
) -> RunListResponse:
    """List recent runs owned by the authenticated principal (newest first)."""
    records = await store.list_runs(principal.user_id, limit=limit)
    items: list[RunSummaryItem] = []
    for rec in records:
        events_out: list[RunEventRecord] = []
        if include_events:
            raw_events = await store.list_events(rec.run_id, after_seq=0)
            events_out = [
                RunEventRecord(
                    run_id=ev.run_id,
                    seq=ev.seq,
                    type=ev.type,
                    data=ev.data,
                )
                for ev in raw_events
            ]
        items.append(
            RunSummaryItem(
                run_id=rec.run_id,
                message=rec.message,
                status=rec.status,
                created_at=rec.created_at,
                updated_at=rec.updated_at,
                last_seq=rec.last_seq,
                current_proposal_id=rec.current_proposal_id,
                approved_proposal_id=rec.approved_proposal_id,
                approval_decision=rec.approval_decision,
                events=events_out,
            )
        )
    return RunListResponse(runs=items)


@router.get(
    "/{run_id}",
    response_model=RunDetailResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
async def get_run_detail(
    run_id: str,
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
) -> RunDetailResponse:
    """Fetch a single run owned by the caller along with its persisted events."""
    existing = await store.get_run(run_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' was not found.",
        )
    if existing.owner_id != principal.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this run.",
        )
    raw_events = await store.list_events(run_id, after_seq=0)
    events_out = [
        RunEventRecord(run_id=ev.run_id, seq=ev.seq, type=ev.type, data=ev.data)
        for ev in raw_events
    ]
    summary = RunSummaryItem(
        run_id=existing.run_id,
        message=existing.message,
        status=existing.status,
        created_at=existing.created_at,
        updated_at=existing.updated_at,
        last_seq=existing.last_seq,
        current_proposal_id=existing.current_proposal_id,
        approved_proposal_id=existing.approved_proposal_id,
        approval_decision=existing.approval_decision,
        events=events_out,
    )
    return RunDetailResponse(run=summary, events=events_out)

@router.post(
    "/{run_id}/reply",
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_reply(
    run_id: str,
    payload: ReplyRunRequest,
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
    runner: RunRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Submit a user's reply to a pending clarification."""
    if len(payload.message) > settings.max_message_length:
        raise HTTPException(
            status_code=422,
            detail="Reply exceeds the maximum message length.",
        )

    existing = await store.get_run(run_id)

    if existing is None:
        raise HTTPException(
            status_code=404,
            detail=f"Run '{run_id}' was not found.",
        )

    if existing.owner_id != principal.user_id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to access this run.",
        )

    try:
        await runner.handle_reply(run_id, payload.message)
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return {
        "run_id": run_id,
        "message": "Reply received.",
    }


@router.post(
    "/{run_id}/cancel",
    status_code=status.HTTP_200_OK,
    response_model=CancelRunResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def cancel_run(
    run_id: str,
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
    runner: RunRunner = Depends(get_runner),
) -> CancelRunResponse:
    """Cancel an in-flight workflow run owned by the caller."""
    existing = await store.get_run(run_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' was not found.",
        )

    if existing.owner_id != principal.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this run.",
        )

    cancelled = False
    if hasattr(runner, "cancel"):
        cancelled = await runner.cancel(run_id)

    latest = await store.get_run(run_id)
    final_status = latest.status if latest is not None else existing.status
    return CancelRunResponse(
        run_id=run_id,
        status=final_status,
        cancelled=cancelled,
    )
@router.post(
    "/{run_id}/approval",
    status_code=status.HTTP_200_OK,
    response_model=ApprovalResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def submit_approval(
    run_id: str,
    payload: ApprovalRequest,
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
    runner: RunRunner = Depends(get_runner),
) -> ApprovalResponse:
    """Approve or reject a pending proposal for ``run_id`` idempotently."""
    existing = await store.get_run(run_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' was not found.",
        )

    if existing.owner_id != principal.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this run.",
        )

    try:
        updated, idempotent_replay = await store.record_approval(
            run_id,
            proposal_id=payload.proposal_id,
            decision=payload.decision,
        )
    except RunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' was not found.",
        ) from exc
    except ApprovalConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    final_status = updated.status
    if not idempotent_replay:
        await runner.handle_approval(
            run_id,
            proposal_id=payload.proposal_id,
            decision=payload.decision,
            approval_claim_generation=updated.approval_claim_generation,
        )
        latest = await store.get_run(run_id)
        if latest is not None:
            final_status = latest.status

    return ApprovalResponse(
        run_id=run_id,
        proposal_id=payload.proposal_id,
        decision=payload.decision,
        status=final_status,
        idempotent_replay=idempotent_replay,
    )


@router.get(
    "/{run_id}/events",
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def stream_run_events(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    principal: Principal = Depends(get_current_principal),
    store: RunStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Stream ordered SSE events for ``run_id``, replaying missed events on reconnect."""
    after_seq = _parse_last_event_id(last_event_id)

    try:
        record, missed_events, subscriber = await store.subscribe(
            run_id, after_seq=after_seq
        )
    except RunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' was not found.",
        ) from exc

    if record.owner_id != principal.user_id:
        await store.unsubscribe(run_id, subscriber)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this run.",
        )

    async def event_stream() -> AsyncIterator[str]:
        last_sent_seq = after_seq
        try:
            for event in missed_events:
                if event.seq > last_sent_seq:
                    yield _format_sse_event(event)
                    last_sent_seq = event.seq
                    if event.type in _REPLAY_TERMINAL_EVENTS:
                        return

            if record.status in TERMINAL_RUN_STATUSES:
                return

            while not await request.is_disconnected():
                if subscriber.overflowed:
                    subscriber.clear_overflow()
                    resynced = await store.list_events(run_id, after_seq=last_sent_seq)
                    for event in resynced:
                        if event.seq > last_sent_seq:
                            yield _format_sse_event(event)
                            last_sent_seq = event.seq

                next_event = await subscriber.wait_next(
                    timeout=settings.sse_keepalive_seconds
                )
                if next_event is not None:
                    if next_event.seq > last_sent_seq:
                        yield _format_sse_event(next_event)
                        last_sent_seq = next_event.seq
                        if next_event.type in _LIVE_TERMINAL_EVENTS:
                            return
                else:
                    current = await store.get_run(run_id)
                    if current is not None and current.status in TERMINAL_RUN_STATUSES:
                        trailing = await store.list_events(
                            run_id, after_seq=last_sent_seq
                        )
                        for event in trailing:
                            if event.seq > last_sent_seq:
                                yield _format_sse_event(event)
                                last_sent_seq = event.seq
                        return
                    if await request.is_disconnected():
                        return
                    yield ": keepalive\n\n"
        finally:
            await store.unsubscribe(run_id, subscriber)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
