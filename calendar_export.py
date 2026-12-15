"""iCalendar (RFC 5545) export tools for AI Calendar Organizer.

Author: Qi Huang
Advisor: Dr. Qingyang Xiao

Importable UTC event timestamps and optional VALARM notifications work without
an API key. The export is a snapshot, not a live Google/Apple sync service.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd


VALID_EVENT_TYPES = frozenset({"fixed_event", "flexible_task", "manual_event"})
_BUFFER_RE = re.compile(r"includes\s+(\d+)\s*\+\s*(\d+)\s+min\s+buffer", re.IGNORECASE)


def _normal_string(value: object) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (ValueError, TypeError):
        pass
    return str(value).strip()


def merge_calendar_events(
    optimized: pd.DataFrame | None,
    manual: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Merge scheduled and manually entered appointments for display/export.

    The historical optimizer records fixed-event pre/post buffers in its block
    start/end time. Recover the real appointment time when the buffer is given
    in the notes, then prefer the manually entered copy if it overlaps exactly.
    Commute/buffer placeholders are intentionally not exported as appointments.
    """
    parts: list[pd.DataFrame] = []

    if optimized is not None and not optimized.empty:
        scheduled = optimized.copy()
        if "block_type" in scheduled.columns:
            scheduled = scheduled[scheduled["block_type"].isin(VALID_EVENT_TYPES)].copy()
        if not scheduled.empty:
            scheduled["start"] = pd.to_datetime(scheduled["start"])
            scheduled["end"] = pd.to_datetime(scheduled["end"])
            if "block_type" in scheduled.columns:
                for index, row in scheduled.iterrows():
                    if str(row.get("block_type", "")) != "fixed_event":
                        continue
                    match = _BUFFER_RE.search(_normal_string(row.get("notes", "")))
                    if not match:
                        continue
                    before, after = (int(match.group(1)), int(match.group(2)))
                    real_start = row["start"] + timedelta(minutes=before)
                    real_end = row["end"] - timedelta(minutes=after)
                    if real_end > real_start:
                        scheduled.at[index, "start"] = real_start
                        scheduled.at[index, "end"] = real_end
            if "material" not in scheduled.columns:
                scheduled["material"] = scheduled.apply(
                    lambda r: "coral"
                    if bool(r.get("needs_ai_prep", False))
                    else ("ink" if r.get("block_type") == "fixed_event" else "stone"),
                    axis=1,
                )
            parts.append(scheduled)

    if manual is not None and not manual.empty:
        man = manual.copy()
        man["start"] = pd.to_datetime(man["start"])
        man["end"] = pd.to_datetime(man["end"])
        man["block_type"] = "manual_event"
        if "material" not in man.columns:
            man["material"] = "ink"
        # Manual entries are authoritative for event details and appearance.
        parts.insert(0, man)

    if not parts:
        return pd.DataFrame(
            columns=["start", "end", "title", "location", "block_type", "notes", "material"]
        )

    combined = pd.concat(parts, ignore_index=True, sort=False)
    for col in ("title", "location", "notes"):
        if col not in combined.columns:
            combined[col] = ""
    for col in ("start", "end"):
        combined[col] = pd.to_datetime(combined[col])
    combined = combined.drop_duplicates(
        subset=["start", "end", "title", "location"], keep="first"
    )
    return combined.sort_values(["start", "end", "title"]).reset_index(drop=True)


def _escape_text(value: object) -> str:
    """Escape an RFC 5545 TEXT property without creating injected lines."""
    source = _normal_string(value).replace("\r\n", "\n").replace("\r", "\n")
    source = "".join(c for c in source if c == "\n" or ord(c) >= 32)
    return (
        source.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def _fold(line: str, max_octets: int = 75) -> list[str]:
    """Fold long iCalendar content lines at 75 *UTF-8 octets* (RFC 5545)."""
    lines: list[str] = []
    fragment = ""
    count = 0
    for character in line:
        byte_count = len(character.encode("utf-8"))
        if count + byte_count > max_octets:
            lines.append(fragment)
            fragment = " "  # Continuations must begin with a space.
            count = 1
        fragment += character
        count += byte_count
    lines.append(fragment)
    return lines


def _utc_timestamp(value: object, tz: ZoneInfo) -> str:
    dt = pd.Timestamp(value).to_pydatetime()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
        # For DST spring-forward gaps the local time is nonexistent; reject it
        # rather than silently exporting an event at a different wall-clock time.
        roundtrip = dt.astimezone(timezone.utc).astimezone(tz)
        if roundtrip.replace(tzinfo=None) != dt.replace(tzinfo=None):
            raise ValueError(f"Local time {dt.replace(tzinfo=None)} does not exist in {tz.key}")
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _duration(trigger_minutes: int) -> str:
    days, leftover = divmod(trigger_minutes, 1440)
    hours, minutes = divmod(leftover, 60)
    date_component = f"{days}D" if days else ""
    time_component = (f"{hours}H" if hours else "") + (f"{minutes}M" if minutes else "")
    return f"P{date_component}{'T' + time_component if time_component else ''}"


def schedule_to_ics(
    schedule_df: pd.DataFrame,
    calendar_name: str = "AI Calendar Organizer",
    timezone_name: str = "America/New_York",
    reminder_minutes: Iterable[int] | None = None,
) -> str:
    """Generate Google Calendar / Apple Calendar-importable RFC 5545 text.

    Unzoned event timestamps are interpreted as *local* times in timezone_name
    and converted to UTC. Specify reminder_minutes=[] to omit alarms. For an
    existing optimized calendar, call merge_calendar_events before exporting
    to replace expanded manual appointments with their actual start/end times.
    """
    try:
        zone = ZoneInfo(timezone_name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError(f"Unsupported calendar timezone: {timezone_name}") from exc

    alarm_minutes = sorted(
        {int(value) for value in (reminder_minutes if reminder_minutes is not None else []) if int(value) > 0},
        reverse=True,
    )
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Qi Huang//AI Calendar Organizer//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape_text(calendar_name)}",
        f"X-WR-TIMEZONE:{timezone_name}",
    ]

    if schedule_df is not None and not schedule_df.empty:
        events = schedule_df.copy()
        if "block_type" in events.columns:
            events = events[events["block_type"].isin(VALID_EVENT_TYPES)]
        for _, row in events.sort_values("start").iterrows():
            start = pd.Timestamp(row["start"])
            end = pd.Timestamp(row["end"])
            if pd.isna(start) or pd.isna(end) or end <= start:
                raise ValueError(f"Invalid start/end for calendar event: {_normal_string(row.get('title'))}")
            title = _normal_string(row.get("title")) or "Untitled event"
            location = _normal_string(row.get("location"))
            notes = _normal_string(row.get("notes"))
            uid_parts = [title, start.isoformat(), end.isoformat(), location]
            digest = hashlib.sha256(json.dumps(uid_parts, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
            event_uid = f"{digest}@ai-calendar-organizer.app"
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{event_uid}",
                    f"DTSTAMP:{now_stamp}",
                    f"DTSTART:{_utc_timestamp(start, zone)}",
                    f"DTEND:{_utc_timestamp(end, zone)}",
                    f"SUMMARY:{_escape_text(title)}",
                    f"LOCATION:{_escape_text(location)}",
                    f"DESCRIPTION:{_escape_text(notes)}",
                    "STATUS:CONFIRMED",
                    "TRANSP:OPAQUE",
                ]
            )
            for minutes in alarm_minutes:
                lines.extend(
                    [
                        "BEGIN:VALARM",
                        "ACTION:DISPLAY",
                        f"TRIGGER:-{_duration(minutes)}",
                        f"DESCRIPTION:{_escape_text('Upcoming: ' + title)}",
                        "END:VALARM",
                    ]
                )
            lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
_DURATION_RE = re.compile(
    r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$"
)


def _unescape_text(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_ics_datetime(value: str, params: dict[str, str], zone: ZoneInfo) -> datetime:
    """Return a naive local datetime in ``zone`` for an ICS DATE or DATE-TIME."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or (len(value) == 8 and value.isdigit()):
        return datetime.strptime(value[:8], "%Y%m%d")
    if value.endswith("Z"):
        utc = datetime.strptime(value[:-1], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
        return utc.astimezone(zone).replace(tzinfo=None)
    local = datetime.strptime(value, "%Y%m%dT%H%M%S")
    tzid = params.get("TZID")
    if tzid:
        try:
            return local.replace(tzinfo=ZoneInfo(tzid)).astimezone(zone).replace(tzinfo=None)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return local  # floating time: already local


def _parse_ics_duration(value: str) -> timedelta | None:
    match = _DURATION_RE.match(value.strip())
    if not match:
        return None
    sign, weeks, days, hours, minutes, seconds = match.groups()
    delta = timedelta(
        weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0),
        minutes=int(minutes or 0), seconds=int(seconds or 0),
    )
    return -delta if sign == "-" else delta


def parse_ics(text: str, timezone_name: str = "UTC") -> list[dict]:
    """Parse VEVENTs from iCalendar text into plain event dicts.

    Returns dicts with title, start, end (naive datetimes local to
    ``timezone_name``) and location. Recurrence rules are not expanded;
    only the first occurrence of a repeating event is returned.
    """
    try:
        zone = ZoneInfo(timezone_name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError(f"Unsupported calendar timezone: {timezone_name}") from exc

    # Unfold continuation lines (RFC 5545 §3.1).
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in raw.split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif line:
            lines.append(line)

    events: list[dict] = []
    current: dict | None = None
    depth = 0  # nesting inside VEVENT (e.g. VALARM)
    for line in lines:
        name_part, sep, value = line.partition(":")
        if not sep:
            continue
        name, *param_parts = name_part.split(";")
        name = name.upper()
        params = {}
        for part in param_parts:
            k, _, v = part.partition("=")
            params[k.upper()] = v.strip('"')

        if name == "BEGIN":
            if value.upper() == "VEVENT":
                current, depth = {}, 0
            elif current is not None:
                depth += 1
            continue
        if name == "END":
            if value.upper() == "VEVENT" and current is not None:
                start = current.get("start")
                if start is not None:
                    end = current.get("end")
                    if end is None and current.get("duration") is not None:
                        end = start + current["duration"]
                    if end is None or end <= start:
                        end = start + (timedelta(days=1) if current.get("all_day") else timedelta(hours=1))
                    events.append({
                        "title": current.get("title") or "Untitled event",
                        "start": start,
                        "end": end,
                        "location": current.get("location", ""),
                    })
                current = None
            elif current is not None and depth:
                depth -= 1
            continue
        if current is None or depth:
            continue
        try:
            if name == "SUMMARY":
                current["title"] = _unescape_text(value).strip()
            elif name == "LOCATION":
                current["location"] = _unescape_text(value).strip()
            elif name == "DTSTART":
                current["start"] = _parse_ics_datetime(value, params, zone)
                current["all_day"] = params.get("VALUE") == "DATE" or len(value.strip()) == 8
            elif name == "DTEND":
                current["end"] = _parse_ics_datetime(value, params, zone)
            elif name == "DURATION":
                current["duration"] = _parse_ics_duration(value)
        except ValueError:
            continue  # skip a malformed property, keep the rest of the event
    return events
