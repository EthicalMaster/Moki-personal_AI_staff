from datetime import datetime
import pytest

from app.agents.scheduling import TaskScheduler, resolve_clash_flow


def test_priority_windows_are_preserved():
    scheduler = TaskScheduler()
    now = datetime.fromisoformat("2026-12-02T20:00:00")
    assert scheduler.compute_priority("2026-12-03T19:00:00", now) == "P0"
    assert scheduler.compute_priority("2026-12-05T20:00:00", now) == "P1"
    assert scheduler.compute_priority("2026-12-08T20:00:00", now) == "P2"
    assert scheduler.compute_priority(None, now) == "P2"


def test_back_to_back_tasks_do_not_clash_and_overlap_does():
    scheduler = TaskScheduler([{"id": "T001", "title": "Study", "start": "2026-12-03T09:00:00",
                                "end": "2026-12-03T10:00:00", "priority": "P1"}])
    assert scheduler.find_clashes("2026-12-03T10:00:00", "2026-12-03T11:00:00") == []
    assert scheduler.find_clashes("2026-12-03T09:30:00", "2026-12-03T10:30:00")[0]["task_id"] == "T001"


def test_completed_tasks_are_ignored():
    scheduler = TaskScheduler([{"id": "T001", "title": "Done", "start": "2026-12-03T09:00:00",
                                "end": "2026-12-03T10:00:00", "status": "completed"}])
    assert scheduler.find_clashes("2026-12-03T09:30:00", "2026-12-03T10:30:00") == []


def test_invalid_windows_and_blank_titles_are_rejected():
    scheduler = TaskScheduler()
    with pytest.raises(ValueError):
        scheduler.add_task("", "2026-12-03T10:00:00", "2026-12-03T09:00:00")
    with pytest.raises(ValueError):
        scheduler.find_clashes("2026-12-03T10:00:00", "2026-12-03T09:00:00")


def test_clash_does_not_add_task_until_forced():
    scheduler = TaskScheduler([{"id": "T001", "title": "P0 deadline", "start": "2026-12-03T09:00:00",
                                "end": "2026-12-03T10:00:00", "priority": "P0"}])
    result = scheduler.add_task("New task", "2026-12-03T09:30:00", "2026-12-03T10:30:00")
    assert result["status"] == "clash"
    assert len(scheduler.list_tasks()) == 1


def test_fallback_protects_p0_and_does_not_claim_slot_is_free():
    result = resolve_clash_flow(
        {"title": "New", "priority": "P1"},
        [{"title": "Exam", "priority": "P0"}],
        [{"title": "Exam", "priority": "P0"}],
        api_key=None,
    )
    assert "P0" in result["ripple_analysis"]
    assert "No schedule changes have been applied" in result["tradeoff_options"]
