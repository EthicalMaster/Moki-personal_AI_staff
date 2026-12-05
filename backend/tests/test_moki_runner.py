from app.agents.scheduling import TaskScheduler
from datetime import datetime, timezone, timedelta
from app.orchestration.moki_runner import MokiRunRunner, InMemoryTaskRepository
import asyncio

from app.orchestration.moki_runner import MokiRunRunner, InMemoryTaskRepository
from app.storage.memory import InMemoryRunStore

from app.orchestration.moki_runner import MokiRunRunner
from app.storage.memory import InMemoryRunStore


class FakeExtractor:
    def extract(self, message):
        return {
            "title": "Complete Python assignment",
            "start": "2030-01-02T10:00:00+05:30",
            "end": "2030-01-02T11:00:00+05:30",
            "deadline": None,
        }


def test_pip_extracts_and_saves_task():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Schedule my Python assignment",
        )

        runner = MokiRunRunner(
            store=store,
            extractor=FakeExtractor(),
        )

        await runner._execute(
            record.run_id,
            record.message,
        )

        events = await store.list_events(record.run_id)
        updated_run = await store.get_run(record.run_id)

        assert updated_run.status == "completed"
        assert [event.type for event in events] == [
            "change_understood",
            "plan_saved",
        ]

        assert events[-1].data["task"]["title"] == "Complete Python assignment"

        await runner.shutdown()

    asyncio.run(run_test())
def test_pip_detects_clash_and_waits_for_approval():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Schedule a team meeting",
        )

        repository = InMemoryTaskRepository()

        await repository.add_for_user("user-a", {
            "id": "T001",
            "title": "Study Python",
            "start": "2030-01-02T10:00:00+05:30",
            "end": "2030-01-02T11:00:00+05:30",
            "deadline": None,
            "priority": "P2",
            "status": "pending",
        })

        class ClashExtractor:
            def extract(self, message):
                return {
                    "title": "Team meeting",
                    "start": "2030-01-02T10:30:00+05:30",
                    "end": "2030-01-02T11:30:00+05:30",
                    "deadline": None,
                }

        runner = MokiRunRunner(
            store=store,
            extractor=ClashExtractor(),
            task_repository=repository,
        )

        await runner._execute(record.run_id, record.message)

        events = await store.list_events(record.run_id)
        updated_run = await store.get_run(record.run_id)
        tasks = await repository.list_for_user("user-a")

        assert [event.type for event in events] == [
            "change_understood",
            "conflict_found",
            "proposal_ready",
        ]

        assert updated_run.status == "awaiting_approval"
        assert len(tasks) == 1
        assert tasks[0]["title"] == "Study Python"

        await runner.shutdown()

    asyncio.run(run_test())
def test_pip_saves_task_after_approval():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Schedule a team meeting",
        )

        repository = InMemoryTaskRepository()

        await repository.add_for_user("user-a", {
            "id": "T001",
            "title": "Study Python",
            "start": "2030-01-02T10:00:00+05:30",
            "end": "2030-01-02T11:00:00+05:30",
            "deadline": None,
            "priority": "P2",
            "status": "pending",
        })

        class ClashExtractor:
            def extract(self, message):
                return {
                    "title": "Team meeting",
                    "start": "2030-01-02T10:30:00+05:30",
                    "end": "2030-01-02T11:30:00+05:30",
                    "deadline": None,
                }

        runner = MokiRunRunner(
            store=store,
            extractor=ClashExtractor(),
            task_repository=repository,
        )

        await runner._execute(record.run_id, record.message)

        events = await store.list_events(record.run_id)
        proposal_id = events[-1].data["proposal_id"]

        approval_record, already_processed = await store.record_approval(
            record.run_id,
            proposal_id=proposal_id,
            decision="approve",
        )

        assert already_processed is False

        await runner.handle_approval(
            record.run_id,
            proposal_id=proposal_id,
            decision="approve",
            approval_claim_generation=approval_record.approval_claim_generation,
        )

        tasks = await repository.list_for_user("user-a")
        updated_run = await store.get_run(record.run_id)
        final_events = await store.list_events(record.run_id)

        assert len(tasks) == 2
        assert any(task["title"] == "Team meeting" for task in tasks)
        assert updated_run.status == "completed"
        assert final_events[-1].type == "plan_saved"

        await runner.shutdown()

    asyncio.run(run_test())

def test_pip_saves_flexible_task():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Study Python for 2 hours before Friday",
        )

        class FlexibleExtractor:
            def extract(self, message):
                return {
                    "title": "Study Python",
                    "start": None,
                    "end": None,
                    "duration_minutes": 120,
                    "deadline": "2030-01-04T23:59:00+05:30",
                    "task_type": "flexible",
                    "missing_fields": [],
                    "question": None,
                }

        repository = InMemoryTaskRepository()

        runner = MokiRunRunner(
            store=store,
            extractor=FlexibleExtractor(),
            task_repository=repository,
        )

        await runner._execute(record.run_id, record.message)

        tasks = await repository.list_for_user("user-a")
        events = await store.list_events(record.run_id)
        updated_run = await store.get_run(record.run_id)

        assert updated_run.status == "completed"
        assert len(tasks) == 1
        assert tasks[0]["title"] == "Study Python"
        assert tasks[0]["duration_minutes"] == 120
        assert tasks[0]["start"] is None
        assert tasks[0]["end"] is None
        assert tasks[0]["task_type"] == "flexible"
        assert events[-1].type == "plan_saved"

        await runner.shutdown()

    asyncio.run(run_test())

from datetime import datetime, timezone, timedelta

def test_task_priority_calculation():
    scheduler = TaskScheduler()
    now = datetime(2030, 1, 1, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))

    assert scheduler.compute_priority(
        "2030-01-02T09:00:00+05:30", now
    ) == "P0"

    assert scheduler.compute_priority(
        "2030-01-03T09:00:00+05:30", now
    ) == "P1"

    assert scheduler.compute_priority(
        "2030-01-05T09:00:00+05:30", now
    ) == "P2"

def test_pip_rejects_negative_duration():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Study Python",
        )

        class InvalidDurationExtractor:
            def extract(self, message):
                return {
                    "title": "Study Python",
                    "start": None,
                    "end": None,
                    "duration_minutes": -30,
                    "deadline": "2030-01-04T23:59:00+05:30",
                    "task_type": "flexible",
                    "missing_fields": [],
                    "question": None,
                }

        repository = InMemoryTaskRepository()

        runner = MokiRunRunner(
            store=store,
            extractor=InvalidDurationExtractor(),
            task_repository=repository,
        )

        await runner._execute(record.run_id, record.message)

        tasks = await repository.list_for_user("user-a")
        events = await store.list_events(record.run_id)

        assert len(tasks) == 0
        assert events[-1].type == "needs_clarification"
        assert "duration_minutes" in events[-1].data["missing_fields"]

        await runner.shutdown()

    asyncio.run(run_test())

def test_pip_rejects_zero_duration():
    async def run_test():
        store = InMemoryRunStore()
        record = await store.create_run(
            owner_id="user-a",
            message="Study Python",
        )

        class ZeroDurationExtractor:
            def extract(self, message):
                return {
                    "title": "Study Python",
                    "start": None,
                    "end": None,
                    "duration_minutes": 0,
                    "deadline": "2030-01-04T23:59:00+05:30",
                    "task_type": "flexible",
                    "missing_fields": [],
                    "question": None,
                }

        repository = InMemoryTaskRepository()

        runner = MokiRunRunner(
            store=store,
            extractor=ZeroDurationExtractor(),
            task_repository=repository,
        )

        await runner._execute(record.run_id, record.message)

        tasks = await repository.list_for_user("user-a")
        events = await store.list_events(record.run_id)

        assert len(tasks) == 0
        assert events[-1].type == "needs_clarification"
        assert "duration_minutes" in events[-1].data["missing_fields"]

        await runner.shutdown()

    asyncio.run(run_test())
