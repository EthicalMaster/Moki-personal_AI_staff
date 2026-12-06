"""Injectable workflow runner boundary and deterministic local synthetic stub."""

import asyncio
import logging
from typing import Protocol

from app.api.schemas import ApprovalDecision
from app.storage.interfaces import ApprovalConflictError, RunStore

logger = logging.getLogger(__name__)


class RunRunner(Protocol):
    """Boundary between the HTTP/SSE API and workflow orchestration.

    Taher's ``backend/app/orchestration/`` implementation will replace the
    synthetic stub behind this interface.
    """

    async def start(self, run_id: str, message: str) -> None:
        """Schedule or start execution for ``run_id``."""

    async def handle_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        approval_claim_generation: int | None = None,
    ) -> None:
        """Process an approval or rejection decision for a pending proposal."""
    async def handle_reply(self, run_id: str, message: str) -> None:
        """Process a user's reply to a clarification question."""

    async def cancel(self, run_id: str) -> bool:
        """Cancel an in-flight run if active in this process."""

    async def handle_reply(self, run_id: str, message: str) -> None:
        """Synthetic demo stub does not use multi-turn clarification."""
        raise ValueError("No pending clarification conversation found.")

    async def cancel(self, run_id: str) -> bool:
        """Cancel a synthetic run if not already terminal."""
        record = await self._store.get_run(run_id)
        if record is None or record.status in ("completed", "failed", "cancelled"):
            return False
        await self._store.append_event(
            run_id,
            "run_cancelled",
            {"synthetic": True, "label": "synthetic-stub", "reason": "Run cancelled by user."},
        )
        return True

    async def shutdown(self) -> None:
        """Cancel and await any background tasks during server shutdown."""


class SyntheticDemoRunner:
    """Deterministic local stub emitting synthetic docs/demo-flow.md events."""

    def __init__(self, store: RunStore, step_delay_seconds: float = 0.0) -> None:
        self._store = store
        self._step_delay_seconds = step_delay_seconds
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self, run_id: str, message: str) -> None:
        task = asyncio.create_task(
            self._execute(run_id=run_id, message=message),
            name=f"moki-synthetic-run-{run_id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _pause(self) -> None:
        if self._step_delay_seconds > 0:
            await asyncio.sleep(self._step_delay_seconds)
        else:
            await asyncio.sleep(0)

    async def _execute(self, run_id: str, message: str) -> None:
        try:
            await self._store.update_run_status(run_id, "running")
            await self._pause()

            await self._store.append_event(
                run_id,
                "change_understood",
                {
                    "synthetic": True,
                    "label": "synthetic-stub",
                    "summary": (
                        "Review moved from Friday to Thursday at 10:00 (Asia/Kolkata); "
                        "linked preparation task identified."
                    ),
                    "input_message": message,
                    "target_task_id": "prep-01",
                },
            )
            await self._pause()

            await self._store.append_event(
                run_id,
                "conflict_found",
                {
                    "synthetic": True,
                    "label": "synthetic-stub",
                    "task_id": "prep-01",
                    "reason": "Preparation starts after the review.",
                },
            )
            await self._pause()

            await self._store.append_event(
                run_id,
                "proposal_ready",
                {
                    "synthetic": True,
                    "label": "synthetic-stub",
                    "proposal_id": "prop-01",
                    "task_id": "prep-01",
                    "proposed_slot": {
                        "timezone": "Asia/Kolkata",
                        "day": "Wednesday",
                        "start": "17:00",
                        "duration_minutes": 60,
                    },
                    "requires_approval": True,
                },
            )
        except asyncio.CancelledError:
            raise
        except ApprovalConflictError:
            logger.warning("Stale or conflicting approval write ignored for run_id=%s", run_id)
            return
        except Exception:
            logger.exception("Synthetic runner failed for run_id=%s", run_id)
            try:
                await self._store.append_event(
                    run_id,
                    "run_failed",
                    {
                        "synthetic": True,
                        "label": "synthetic-stub",
                        "reason": "Run execution failed.",
                    },
                )
                await self._store.update_run_status(run_id, "failed")
            except Exception:
                logger.exception("Failed to record run_failed for run_id=%s", run_id)

    async def handle_approval(
        self,
        run_id: str,
        *,
        proposal_id: str,
        decision: ApprovalDecision,
        approval_claim_generation: int | None = None,
    ) -> None:
        try:
            await self._pause()
            if decision == "approve":
                await self._store.append_event(
                    run_id,
                    "plan_saved",
                    {
                        "synthetic": True,
                        "label": "synthetic-stub",
                        "proposal_id": proposal_id,
                        "task_id": "prep-01",
                        "saved_slot": {
                            "timezone": "Asia/Kolkata",
                            "day": "Wednesday",
                            "start": "17:00",
                            "duration_minutes": 60,
                        },
                        "summary": (
                            "Synthetic preview confirmed: preparation session moved to "
                            "Wednesday at 17:00 (Asia/Kolkata). No real calendar changes were made."
                        ),
                    },
                    approval_claim_generation=approval_claim_generation,
                )
            else:
                await self._store.append_event(
                    run_id,
                    "run_failed",
                    {
                        "synthetic": True,
                        "label": "synthetic-stub",
                        "proposal_id": proposal_id,
                        "task_id": "prep-01",
                        "decision": "reject",
                        "reason": "Proposal rejected by user; no calendar changes made.",
                    },
                    approval_claim_generation=approval_claim_generation,
                )
        except asyncio.CancelledError:
            raise
        except ApprovalConflictError:
            logger.warning("Stale or conflicting approval write ignored for run_id=%s", run_id)
            return
        except Exception:
            logger.exception("Synthetic approval handling failed for run_id=%s", run_id)
            try:
                await self._store.append_event(
                    run_id,
                    "run_failed",
                    {
                        "synthetic": True,
                        "label": "synthetic-stub",
                        "proposal_id": proposal_id,
                        "reason": "Approval processing failed.",
                    },
                    approval_claim_generation=approval_claim_generation,
                )
            except Exception:
                logger.exception("Failed to record run_failed for run_id=%s", run_id)

    async def handle_reply(self, run_id: str, message: str) -> None:
        """Synthetic demo stub does not use multi-turn clarification."""
        raise ValueError("No pending clarification conversation found.")

    async def cancel(self, run_id: str) -> bool:
        """Cancel a synthetic run if not already terminal."""
        record = await self._store.get_run(run_id)
        if record is None or record.status in ("completed", "failed", "cancelled"):
            return False
        await self._store.append_event(
            run_id,
            "run_cancelled",
            {"synthetic": True, "label": "synthetic-stub", "reason": "Run cancelled by user."},
        )
        return True

    async def shutdown(self) -> None:
        if not self._tasks:
            return
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
