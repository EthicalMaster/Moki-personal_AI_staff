
"""Weekly planning logic for the Sunny agent."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


class WeeklyPlanner:
    """Builds proposed weekly plans using tasks and personal routines."""

    def __init__(
        self,
        planning_start: str = "06:00",
        planning_end: str = "22:30",
        timezone_name: str = "Asia/Kolkata",
    ) -> None:
        self._days = 7
        self.planning_start = planning_start
        self.planning_end = planning_end
        self.timezone = ZoneInfo(timezone_name)
        self._validate_planning_window()

    # ---------------------------------------------------------
    # BASIC CONFIGURATION
    # ---------------------------------------------------------

    def _validate_planning_window(self) -> None:
        try:
            start = datetime.strptime(
                self.planning_start, "%H:%M"
            ).time()
            end = datetime.strptime(
                self.planning_end, "%H:%M"
            ).time()
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "Planning hours must use HH:MM format."
            ) from exc

        if end <= start:
            raise ValueError(
                "Planning end must be later than planning start."
            )

    def _parse_datetime(self, value) -> datetime | None:
        """Convert supported date/time values into planner timezone."""

        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, date):
            parsed = datetime.combine(value, time.max)
        elif isinstance(value, str):
            try:
                if len(value) == 10:
                    parsed = datetime.combine(
                        date.fromisoformat(value), time.max
                    )
                else:
                    parsed = datetime.fromisoformat(
                        value.replace("Z", "+00:00")
                    )
            except ValueError:
                return None
        else:
            return None

        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=self.timezone)

        return parsed.astimezone(self.timezone)

    def get_day_window(
        self,
        planning_date: date,
    ) -> tuple[datetime, datetime]:
        """Return the start and end of a day's planning window."""

        start_time = datetime.strptime(
            self.planning_start, "%H:%M"
        ).time()
        end_time = datetime.strptime(
            self.planning_end, "%H:%M"
        ).time()

        start = datetime.combine(
            planning_date, start_time, tzinfo=self.timezone
        )
        end = datetime.combine(
            planning_date, end_time, tzinfo=self.timezone
        )

        return start, end

    def get_week_dates(
        self,
        start_date: date | None = None,
        *,
        horizon_days: int = 7,
        rolling: bool = False,
    ) -> list[date]:
        """Return dates for planning: rolling forward from anchor or Monday-to-Sunday."""
        days = max(1, min(int(horizon_days), 31))
        anchor = start_date or datetime.now(self.timezone).date()
        base = anchor if rolling else (anchor - timedelta(days=anchor.weekday()))

        return [
            base + timedelta(days=offset)
            for offset in range(days)
        ]

    # ---------------------------------------------------------
    # ROUTINES AND FIXED TASKS
    # ---------------------------------------------------------

    def get_routine_blocks(
        self,
        planning_date: date,
        routines: list[dict],
    ) -> list[dict]:
        """Return protected routine blocks overlapping a planning day."""

        day_start, day_end = self.get_day_window(planning_date)
        routine_blocks = []

        for routine in routines:
            routine_days = routine.get("days", [])

            if not isinstance(routine_days, list):
                continue

            try:
                start_time = datetime.strptime(
                    routine["start_time"], "%H:%M"
                ).time()
                end_time = datetime.strptime(
                    routine["end_time"], "%H:%M"
                ).time()
            except (KeyError, ValueError, TypeError):
                continue

            for offset in (0, 1):
                routine_date = planning_date - timedelta(days=offset)

                if routine_date.strftime("%A").lower() not in [
                    str(day).lower() for day in routine_days
                ]:
                    continue

                routine_start = datetime.combine(
                    routine_date,
                    start_time,
                    tzinfo=self.timezone,
                )

                routine_end_date = (
                    routine_date + timedelta(days=1)
                    if end_time <= start_time
                    else routine_date
                )

                routine_end = datetime.combine(
                    routine_end_date,
                    end_time,
                    tzinfo=self.timezone,
                )

                overlap_start = max(routine_start, day_start)
                overlap_end = min(routine_end, day_end)

                if overlap_start < overlap_end:
                    routine_blocks.append({
                        "id": routine.get("id"),
                        "title": routine.get("title", "Routine"),
                        "start": overlap_start,
                        "end": overlap_end,
                        "type": "routine",
                    })

        return routine_blocks

    def get_fixed_task_blocks(
        self,
        planning_date: date,
        tasks: list[dict],
    ) -> list[dict]:
        """Return fixed tasks overlapping a planning day."""

        day_start, day_end = self.get_day_window(planning_date)
        task_blocks = []

        for task in tasks:
            if task.get("task_type", "fixed") != "fixed":
                continue

            if task.get("status") in ("completed", "cancelled"):
                continue

            task_start = self._parse_datetime(task.get("start"))
            task_end = self._parse_datetime(task.get("end"))

            if task_start is None or task_end is None:
                continue

            if task_end <= task_start:
                continue

            overlap_start = max(task_start, day_start)
            overlap_end = min(task_end, day_end)

            if overlap_start < overlap_end:
                task_blocks.append({
                    "id": task.get("id"),
                    "title": task.get("title", "Untitled task"),
                    "start": overlap_start,
                    "end": overlap_end,
                    "type": "fixed_task",
                })

        return task_blocks

    def get_day_blocks(
        self,
        planning_date: date,
        tasks: list[dict],
        routines: list[dict],
    ) -> list[dict]:
        """Combine and sort all protected blocks for a day."""

        blocks = self.get_routine_blocks(planning_date, routines)
        blocks.extend(
            self.get_fixed_task_blocks(planning_date, tasks)
        )

        return sorted(blocks, key=lambda block: block["start"])

    # ---------------------------------------------------------
    # AVAILABLE TIME
    # ---------------------------------------------------------

    def get_available_slots(
        self,
        planning_date: date,
        tasks: list[dict],
        routines: list[dict],
    ) -> list[dict]:
        """Return genuinely available time slots for a day."""

        day_start, day_end = self.get_day_window(planning_date)

        blocks = self.get_day_blocks(
            planning_date, tasks, routines
        )

        available_slots = []
        current_time = day_start

        for block in blocks:
            block_start = max(block["start"], day_start)
            block_end = min(block["end"], day_end)

            if block_end <= current_time:
                continue

            if block_start > current_time:
                available_slots.append({
                    "start": current_time,
                    "end": block_start,
                    "duration_minutes": int(
                        (block_start - current_time).total_seconds() / 60
                    ),
                })

            current_time = max(current_time, block_end)

        if current_time < day_end:
            available_slots.append({
                "start": current_time,
                "end": day_end,
                "duration_minutes": int(
                    (day_end - current_time).total_seconds() / 60
                ),
            })

        return available_slots

    # ---------------------------------------------------------
    # CONFLICT DETECTION
    # ---------------------------------------------------------

    def get_conflicts(
        self,
        planning_date: date,
        tasks: list[dict],
        routines: list[dict],
    ) -> list[dict]:
        """Identify overlapping fixed tasks and protected routines."""

        blocks = self.get_day_blocks(
            planning_date, tasks, routines
        )

        conflicts = []

        for index, first in enumerate(blocks):
            for second in blocks[index + 1:]:
                overlap_start = max(
                    first["start"], second["start"]
                )
                overlap_end = min(
                    first["end"], second["end"]
                )

                if overlap_start < overlap_end:
                    conflicts.append({
                        "date": planning_date.isoformat(),
                        "first": first["title"],
                        "second": second["title"],
                        "overlap_start": overlap_start,
                        "overlap_end": overlap_end,
                        "reason": (
                            f"{first['title']} overlaps with "
                            f"{second['title']}."
                        ),
                    })

        return conflicts

    # ---------------------------------------------------------
    # PRIORITY AND DEADLINE HANDLING
    # ---------------------------------------------------------

    def _priority_rank(self, task: dict) -> int:
        """Return scheduling rank: P0 first, then P1, then P2."""

        priority = str(task.get("priority", "P2")).upper()

        return {
            "P0": 0,
            "P1": 1,
            "P2": 2,
        }.get(priority, 3)

    def _get_deadline(self, task: dict) -> datetime | None:
        """Read a task deadline without inventing one."""

        deadline = task.get("deadline")

        if deadline is None:
            return None

        return self._parse_datetime(deadline)

    # ---------------------------------------------------------
    # WEEKLY PLAN GENERATION
    # ---------------------------------------------------------

    def build_week_plan(
        self,
        tasks: list[dict],
        routines: list[dict],
        start_date: date | None = None,
        *,
        horizon_days: int = 7,
        rolling: bool = False,
    ) -> dict:
        """Build a schedule proposal without applying any changes."""

        week_dates = self.get_week_dates(
            start_date,
            horizon_days=horizon_days,
            rolling=rolling,
        )

        working_tasks = [
            dict(task) for task in tasks
        ]

        flexible_tasks = [
            (index, task)
            for index, task in enumerate(tasks)
            if task.get("task_type") == "flexible"
            and task.get("status") not in ("completed", "cancelled")
        ]

        flexible_tasks.sort(
            key=lambda item: (
                self._priority_rank(item[1]),
                self._get_deadline(item[1]) or datetime.max.replace(
                    tzinfo=self.timezone
                ),
                item[0],
            )
        )

        scheduled_tasks = []
        unscheduled_tasks = []

        for _, task in flexible_tasks:
            task_id = task.get("id")
            title = task.get("title", "Untitled task")

            try:
                duration = int(task.get("duration_minutes", 0))
            except (ValueError, TypeError):
                duration = 0

            if duration <= 0:
                unscheduled_tasks.append({
                    "id": task_id,
                    "title": title,
                    "reason": "Task has an invalid or missing duration.",
                })
                continue

            raw_deadline = task.get("deadline")
            deadline = self._get_deadline(task)

            if raw_deadline is not None and deadline is None:
                unscheduled_tasks.append({
                    "id": task_id,
                    "title": title,
                    "reason": "Task deadline has an invalid format.",
                })
                continue

            if deadline is None:
                deadline = self.get_day_window(week_dates[-1])[1]

            week_start = self.get_day_window(week_dates[0])[0]

            if deadline < week_start:
                unscheduled_tasks.append({
                    "id": task_id,
                    "title": title,
                    "reason": "Task deadline is before this planning week.",
                })
                continue

            placed = False

            for planning_date in week_dates:
                day_start, _ = self.get_day_window(planning_date)

                if day_start > deadline:
                    continue

                available_slots = self.get_available_slots(
                    planning_date,
                    working_tasks,
                    routines,
                )

                for slot in available_slots:
                    slot_start = slot["start"]
                    slot_end = min(slot["end"], deadline)

                    required_end = slot_start + timedelta(
                        minutes=duration
                    )

                    if required_end > slot_end:
                        continue

                    scheduled_task = {
                        "id": task_id,
                        "title": title,
                        "priority": task.get("priority", "P2"),
                        "task_type": "flexible",
                        "status": "proposed",
                        "start": slot_start,
                        "end": required_end,
                        "duration_minutes": duration,
                        "deadline": raw_deadline,
                        "date": planning_date.isoformat(),
                    }

                    scheduled_tasks.append(scheduled_task)

                    # Reserve this proposed time so the next task
                    # cannot be placed in the same slot.
                    working_tasks.append({
                        "id": task_id,
                        "title": title,
                        "task_type": "fixed",
                        "status": "pending",
                        "start": slot_start.isoformat(),
                        "end": required_end.isoformat(),
                    })

                    placed = True
                    break

                if placed:
                    break

            if not placed:
                unscheduled_tasks.append({
                    "id": task_id,
                    "title": title,
                    "reason": (
                        f"No available slot of {duration} minutes "
                        "was found before the deadline."
                    ),
                })

        # Build the final daily view.
        daily_plans = []

        for planning_date in week_dates:
            daily_plans.append({
                "date": planning_date.isoformat(),
                "blocks": self.get_day_blocks(
                    planning_date,
                    working_tasks,
                    routines,
                ),
                "available_slots": self.get_available_slots(
                    planning_date,
                    working_tasks,
                    routines,
                ),
                "scheduled_tasks": [
                    task for task in scheduled_tasks
                    if task["date"] == planning_date.isoformat()
                ],
                "conflicts": self.get_conflicts(
                    planning_date,
                    tasks,
                    routines,
                ),
            })

        return {
            "week_start": week_dates[0].isoformat(),
            "week_end": week_dates[-1].isoformat(),
            "days": daily_plans,
            "scheduled_tasks": scheduled_tasks,
            "unscheduled_tasks": unscheduled_tasks,
            "requires_approval": True,
            "applied": False,
        }
