"""Google Calendar / Apple Calendar .ics import compatibility regression tests."""
from datetime import datetime

import pandas as pd
import pytest

from ai_calendar_core import schedule_to_ics
from calendar_export import merge_calendar_events


def _df(title="Weekly team meeting, planning", start="2026-07-03 09:00", end="2026-07-03 10:00", **changes):
    row = {
        "title": title,
        "start": pd.Timestamp(start),
        "end": pd.Timestamp(end),
        "location": "Campus; East Wing",
        "notes": "Bring notebook, phone; follow up\nwith everyone",
        "block_type": "flexible_task",
    }
    row.update(changes)
    return pd.DataFrame([row])


def _unfold(contents: str) -> str:
    return contents.replace("\r\n ", "")


def test_ics_utc_timezone_summer_and_winter():
    summer = _unfold(schedule_to_ics(_df(), timezone_name="America/New_York"))
    winter = _unfold(
        schedule_to_ics(
            _df(start="2026-12-03 09:00", end="2026-12-03 10:00"),
            timezone_name="America/New_York",
        )
    )
    assert "DTSTART:20260703T130000Z" in summer
    assert "DTEND:20260703T140000Z" in summer
    assert "DTSTART:20261203T140000Z" in winter
    assert "DTEND:20261203T150000Z" in winter
    assert "X-WR-TIMEZONE:America/New_York" in summer
    assert "CALSCALE:GREGORIAN" in summer
    assert "METHOD:PUBLISH" in summer


def test_ics_reminders_and_safe_text_escaping():
    ics = schedule_to_ics(_df(), reminder_minutes=[15, 60, 1440])
    unfolded = _unfold(ics)
    assert "BEGIN:VALARM" in unfolded
    assert unfolded.count("BEGIN:VALARM") == 3
    assert "TRIGGER:-PT15M" in unfolded
    assert "TRIGGER:-PT1H" in unfolded
    assert "TRIGGER:-P1D" in unfolded
    assert "SUMMARY:Weekly team meeting\\, planning" in unfolded
    assert "LOCATION:Campus\\; East Wing" in unfolded
    assert "DESCRIPTION:Bring notebook\\, phone\\; follow up\\nwith everyone" in unfolded
    assert unfolded.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert unfolded.endswith("END:VCALENDAR\r\n")
    assert "BEGIN:VEVENT\r\n" in unfolded


def test_lines_fold_at_utf8_octet_boundary_and_uid_is_stable():
    title = "研究讨论 with more details; " * 20
    df = _df(title=title)
    first = schedule_to_ics(df, timezone_name="Asia/Shanghai")
    again = schedule_to_ics(df, timezone_name="Asia/Shanghai")
    for line in first.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75
    uid_first = next(line for line in first.split("\r\n") if line.startswith("UID:"))
    uid_again = next(line for line in again.split("\r\n") if line.startswith("UID:"))
    assert uid_first == uid_again
    assert "DTSTART:20260703T010000Z" in first
    assert title.replace(";", "\\;") not in first  # line folding must happen
    assert first.count("\r\n ") > 0


def test_manual_blocks_are_debuffered_and_deduplicated():
    optimized = _df(
        title="Dentist appointment",
        start="2026-07-03 08:50",
        end="2026-07-03 10:10",
        block_type="fixed_event",
        notes="includes 10+10 min buffer",
    )
    manual = _df(
        title="Dentist appointment",
        start="2026-07-03 09:00",
        end="2026-07-03 10:00",
        block_type="manual_event",
        notes="manual calendar entry",
        material="coral",
    )
    merged = merge_calendar_events(optimized, manual)
    assert len(merged) == 1
    assert merged.iloc[0]["start"] == pd.Timestamp("2026-07-03 09:00")
    assert merged.iloc[0]["end"] == pd.Timestamp("2026-07-03 10:00")
    assert merged.iloc[0]["material"] == "coral"
    ics = schedule_to_ics(merged, timezone_name="America/New_York")
    assert ics.count("BEGIN:VEVENT") == 1
    assert "DTSTART:20260703T130000Z" in ics


def test_fixed_from_voice_buffers_trimmed_and_commute_not_exported():
    schedule = pd.concat(
        [
            _df(title="Morning class", block_type="fixed_event", start="2026-07-03 08:45", end="2026-07-03 10:15", notes="fixed from speech; includes 15+15 min buffer"),
            _df(title="Commute", block_type="commute_buffer", start="2026-07-03 08:00", end="2026-07-03 08:30"),
        ],
        ignore_index=True,
    )
    output = merge_calendar_events(schedule)
    assert len(output) == 1
    assert output.iloc[0]["start"] == pd.Timestamp("2026-07-03 09:00")
    assert output.iloc[0]["end"] == pd.Timestamp("2026-07-03 10:00")


def test_manual_only_works_no_ai_schedule():
    manual = _df(block_type="manual_event", title="Haircut")
    merged = merge_calendar_events(pd.DataFrame(), manual)
    assert len(merged) == 1
    assert "SUMMARY:Haircut" in schedule_to_ics(merged)


def test_export_empty_alarm_set_does_not_invent_reminders():
    assert "BEGIN:VALARM" not in schedule_to_ics(_df(), reminder_minutes=[])


def test_nonexistent_dst_clock_time_is_rejected():
    event = _df(start="2026-03-08 02:30", end="2026-03-08 03:30")
    with pytest.raises(ValueError, match="does not exist"):
        schedule_to_ics(event, timezone_name="America/New_York")


def test_invalid_end_and_timezone_rejected():
    with pytest.raises(ValueError, match="Invalid start/end"):
        schedule_to_ics(_df(start="2026-07-03 10:00", end="2026-07-03 09:00"))
    with pytest.raises(ValueError, match="Unsupported calendar timezone"):
        schedule_to_ics(_df(), timezone_name="Fake/NotARealPlace")


def test_reminders_none_selected_matches_zero_export_alarms():
    from ai_calendar_core import build_reminders
    sample = _df()
    reminder_table = build_reminders(
        sample, now=datetime(2026, 6, 1, 9, 0), lead_minutes=[]
    )
    assert reminder_table.empty
    assert list(reminder_table.columns) == [
        "reminder_time", "event_start", "lead_min", "title", "message"
    ]
    assert "BEGIN:VALARM" not in schedule_to_ics(sample, reminder_minutes=[])


def test_parse_ics_roundtrip_and_formats():
    from calendar_export import parse_ics

    exported = schedule_to_ics(_df(), timezone_name="America/New_York", reminder_minutes=[15])
    (event,) = parse_ics(exported, "America/New_York")
    assert event["title"] == "Weekly team meeting, planning"
    assert event["location"] == "Campus; East Wing"
    assert event["start"] == datetime(2026, 7, 3, 9, 0)
    assert event["end"] == datetime(2026, 7, 3, 10, 0)

    other = (
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Tokyo call\r\n"
        "DTSTART;TZID=Asia/Tokyo:20260704T090000\r\nDURATION:PT30M\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nSUMMARY:Holiday\r\nDTSTART;VALUE=DATE:20260705\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    tokyo, holiday = parse_ics(other, "UTC")
    assert tokyo["start"] == datetime(2026, 7, 4, 0, 0)
    assert tokyo["end"] == datetime(2026, 7, 4, 0, 30)
    assert holiday["start"] == datetime(2026, 7, 5) and holiday["end"] == datetime(2026, 7, 6)
