import asyncio
from app.storage.tasks import InMemoryTaskRepository


async def test():
    repo = InMemoryTaskRepository()

    await repo.add_for_user("user1", {
        "id": "T001",
        "title": "Assignment",
        "status": "pending",
    })

    await repo.update_tasks_for_user("user1", [{
        "id": "T001",
        "start": "2026-12-07T10:00:00+05:30",
        "end": "2026-12-07T11:00:00+05:30",
    }])

    print(await repo.list_for_user("user1"))


asyncio.run(test())