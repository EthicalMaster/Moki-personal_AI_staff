
import asyncio
from datetime import date

from app.orchestration.sunny_runner import SunnyRunner
from app.storage.tasks import InMemoryTaskRepository


async def main():
    repository = InMemoryTaskRepository()

    # Add sample flexible tasks.
    await repository.add_for_user("user-1", {
        "id": "T001",
        "title": "Urgent Assignment",
        "task_type": "flexible",
        "status": "pending",
        "duration_minutes": 90,
        "priority": "P0",
        "deadline": "2026-12-08T22:00:00+05:30",
    })

    await repository.add_for_user("user-1", {
        "id": "T002",
        "title": "Read Documentation",
        "task_type": "flexible",
        "status": "pending",
        "duration_minutes": 60,
        "priority": "P2",
        "deadline": "2026-12-08T22:00:00+05:30",
    })

    # Add a protected college routine.
    await repository.add_routine_for_user("user-1", {
        "id": "R001",
        "title": "College",
        "days": ["Monday"],
        "start_time": "09:00",
        "end_time": "15:00",
    })

    sunny = SunnyRunner(repository)

    # Generate proposal.
    proposal = await sunny.create_weekly_plan(
        owner_id="user-1",
        start_date=date(2026, 12, 7),
    )

    print("\n--- GENERATED WEEKLY PLAN ---")
    print("Proposal ID:", proposal["proposal_id"])
    print("Approval required:", proposal["requires_approval"])
    print("Applied before approval:", proposal["applied"])

    for task in proposal["plan"]["scheduled_tasks"]:
        print(
            task["title"],
            "|",
            task["priority"],
            "|",
            task["start"].strftime("%a %H:%M"),
            "-",
            task["end"].strftime("%H:%M"),
        )

    print("\n--- TASKS BEFORE APPROVAL ---")
    print(await repository.list_for_user("user-1"))

    # Approve proposal.
    result = await sunny.handle_approval(
        owner_id="user-1",
        proposal_id=proposal["proposal_id"],
        decision="approve",
    )

    print("\n--- APPROVAL RESULT ---")
    print(result)

    print("\n--- TASKS AFTER APPROVAL ---")
    print(await repository.list_for_user("user-1"))


asyncio.run(main())
