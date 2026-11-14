from datetime import datetime

from ai_calendar_core import (
    blocks_to_dataframe,
    build_reminders,
    optimize_calendar,
    parse_spoken_todo,
    schedule_to_ics,
)


def test_parser_and_optimizer_smoke():
    now = datetime(2026, 8, 23, 7, 0)
    text = (
        "Today attend calculus class at 9:00 AM at school for 1 hour. "
        "Tomorrow after 5pm buy groceries at grocery store for 45 minutes. "
        "This Sunday evening write a research paper about AI calendars for 2 hours at library."
    )
    tasks = parse_spoken_todo(text, now=now)
    assert len(tasks) == 3
    blocks, unscheduled = optimize_calendar(tasks)
    df = blocks_to_dataframe(blocks)
    assert not df.empty
    assert "title" in df.columns
    assert isinstance(unscheduled, list)


def test_reminders_and_ics():
    now = datetime(2026, 8, 23, 7, 0)
    tasks = parse_spoken_todo("Tomorrow morning gym workout at gym for 1 hour.", now=now)
    blocks, _ = optimize_calendar(tasks)
    df = blocks_to_dataframe(blocks)
    reminders = build_reminders(df, now=now, lead_minutes=[60, 15])
    assert not reminders.empty
    ics = schedule_to_ics(df)
    assert "BEGIN:VCALENDAR" in ics
    assert "END:VCALENDAR" in ics
