"""Core AI calendar algorithms extracted and packaged from the Colab prototype.

Author: Qi Huang
Advisor: Dr. Qingyang Xiao

This module keeps the notebook's explainable parser, commute heuristic,
scheduling optimizer, reminder engine, and AI research-preparation pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, time, timezone
from typing import Optional, Any
from pathlib import Path
import math
import re

import pandas as pd

try:
    import requests
except Exception:
    requests = None

try:
    import dateparser
except Exception:
    dateparser = None

DEFAULT_WORK_START = time(7, 0)
DEFAULT_WORK_END = time(22, 0)
SCHEDULE_STEP_MINUTES = 15
NOW = datetime.now().replace(second=0, microsecond=0)


# ============================================================
# 2. Data models
# ============================================================

@dataclass
class TaskItem:
    '''A flexible or fixed to-do item extracted from user speech/text.'''
    id: str
    title: str
    duration_min: int
    earliest: datetime
    latest: datetime
    location: str = "home"
    priority: int = 3  # 1 is highest priority, 5 is lowest priority.
    fixed_start: Optional[datetime] = None
    fixed_end: Optional[datetime] = None
    buffer_before_min: int = 10
    buffer_after_min: int = 10
    needs_ai_prep: bool = False
    prep_topic: str = ""
    time_preference: str = "any"  # any, morning, afternoon, evening, night
    source_text: str = ""


@dataclass
class CalendarEvent:
    '''A fixed calendar event that already has a time.'''
    title: str
    start: datetime
    end: datetime
    location: str = "home"
    buffer_before_min: int = 10
    buffer_after_min: int = 10
    source: str = "existing_calendar"


@dataclass
class ScheduledBlock:
    '''A scheduled calendar block after optimization.'''
    title: str
    start: datetime
    end: datetime
    location: str
    block_type: str  # fixed_event, flexible_task, commute_buffer, reminder, etc.
    task_id: str = ""
    needs_ai_prep: bool = False
    prep_topic: str = ""
    notes: str = ""


def task_to_dict(task: TaskItem) -> dict[str, Any]:
    row = asdict(task)
    for key in ["earliest", "latest", "fixed_start", "fixed_end"]:
        if row.get(key) is not None:
            row[key] = row[key].isoformat(sep=" ", timespec="minutes")
    return row


def block_to_dict(block: ScheduledBlock) -> dict[str, Any]:
    row = asdict(block)
    row["start"] = block.start.isoformat(sep=" ", timespec="minutes")
    row["end"] = block.end.isoformat(sep=" ", timespec="minutes")
    row["duration_min"] = int((block.end - block.start).total_seconds() // 60)
    return row



# ============================================================
# 3. Speech-like text parsing
# ============================================================

WEEKDAY_TO_INDEX = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

KNOWN_LOCATIONS = [
    "home",
    "school",
    "campus",
    "library",
    "office",
    "lab",
    "grocery store",
    "gym",
    "coffee shop",
    "doctor office",
    "hospital",
    "airport",
]

LOCATION_COORDS = {
    # Demo coordinates, not personal data. Replace with a user's real saved places only with consent.
    "home": (39.2904, -76.6122),
    "school": (39.3299, -76.6205),
    "campus": (39.3299, -76.6205),
    "library": (39.3286, -76.6194),
    "office": (39.1740, -76.6684),
    "lab": (39.1740, -76.6684),
    "grocery store": (39.2860, -76.6170),
    "gym": (39.3000, -76.6100),
    "coffee shop": (39.2940, -76.6150),
}

TIME_PREF_WINDOWS = {
    "morning": (time(8, 0), time(12, 0)),
    "afternoon": (time(12, 0), time(17, 0)),
    "evening": (time(17, 0), time(22, 0)),
    "night": (time(19, 0), time(23, 0)),
    "any": (DEFAULT_WORK_START, DEFAULT_WORK_END),
}


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip())


def split_spoken_todo(text: str) -> list[str]:
    '''Split a spoken to-do paragraph into task-like chunks.'''
    text = text.replace("\r", "\n")
    text = re.sub(r"(?m)^\s*(?:\u2022|-+)\s*", "\n", text)
    raw_parts = []
    for line in text.split("\n"):
        line = clean_text(line)
        if not line:
            continue
        raw_parts.extend([p.strip() for p in re.split(r";|\.|\n", line) if p.strip()])
    # Remove filler phrases.
    cleaned = []
    for part in raw_parts:
        part = re.sub(r"^(today|tomorrow|this week|next week),?\s*", r"\1 ", part, flags=re.I)
        part = re.sub(r"^(i need to|i have to|please|remind me to)\s+", "", part, flags=re.I)
        if len(part) >= 3:
            cleaned.append(clean_text(part))
    return cleaned


def parse_duration_minutes(text: str) -> int:
    '''Extract duration from words like 'for 90 minutes' or '2 hours'.'''
    lower = text.lower()
    hour_match = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|hr|h)\b", lower)
    minute_match = re.search(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|min|m)\b", lower)
    if hour_match:
        return int(round(float(hour_match.group(1)) * 60))
    if minute_match:
        return int(round(float(minute_match.group(1))))

    # Sensible defaults by task type.
    if any(k in lower for k in ["research paper", "write a paper", "literature review"]):
        return 180
    if any(k in lower for k in ["homework", "assignment", "problem set"]):
        return 90
    if any(k in lower for k in ["grocery", "shopping", "errand"]):
        return 45
    if any(k in lower for k in ["workout", "gym"]):
        return 60
    if any(k in lower for k in ["meeting", "class", "appointment", "call"]):
        return 60
    return 60


def parse_priority(text: str) -> int:
    lower = text.lower()
    if any(k in lower for k in ["urgent", "asap", "must", "critical"]):
        return 1
    if any(k in lower for k in ["important", "high priority"]):
        return 2
    if any(k in lower for k in ["low priority", "optional", "if possible"]):
        return 5
    return 3


def parse_time_preference(text: str) -> str:
    lower = text.lower()
    for pref in ["morning", "afternoon", "evening", "night"]:
        if pref in lower:
            return pref
    return "any"


def next_weekday_date(now: datetime, weekday_name: str, force_next_week: bool = False) -> datetime.date:
    target = WEEKDAY_TO_INDEX[weekday_name]
    delta = (target - now.weekday()) % 7
    if force_next_week or delta == 0 and now.time() > time(20, 0):
        delta += 7
    return (now + timedelta(days=delta)).date()


def week_bounds(now: datetime, next_week: bool = False) -> tuple[datetime, datetime]:
    start_of_today = datetime.combine(now.date(), DEFAULT_WORK_START)
    monday = now.date() - timedelta(days=now.weekday())
    if next_week:
        monday = monday + timedelta(days=7)
        start = datetime.combine(monday, DEFAULT_WORK_START)
    else:
        start = max(now, start_of_today)
    sunday = monday + timedelta(days=6)
    end = datetime.combine(sunday, DEFAULT_WORK_END)
    return start, end


def parse_explicit_clock_time(text: str, base_date: datetime.date) -> Optional[datetime]:
    '''Find expressions like 'at 9:00 AM' or '@ 14:30'.'''
    lower = text.lower()
    pattern = r"(?:\bat\s+|@\s*)(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b"
    match = re.search(pattern, lower)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    ampm = match.group(3)
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return datetime.combine(base_date, time(hour, minute))


def parse_after_before_constraints(text: str, base_date: datetime.date) -> tuple[Optional[datetime], Optional[datetime]]:
    lower = text.lower()
    earliest = None
    latest = None

    after_match = re.search(r"\bafter\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", lower)
    before_match = re.search(r"\bbefore\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", lower)

    def to_dt(match):
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        ampm = match.group(3)
        if ampm == "pm" and hour != 12:
            hour += 12
        if ampm == "am" and hour == 12:
            hour = 0
        return datetime.combine(base_date, time(hour, minute))

    if after_match:
        earliest = to_dt(after_match)
    if before_match:
        latest = to_dt(before_match)
    return earliest, latest


def parse_date_window(text: str, now: datetime = NOW) -> tuple[datetime, datetime, str]:
    '''Return earliest, latest, and a time preference.'''
    lower = text.lower()
    pref = parse_time_preference(lower)

    if "next week" in lower:
        earliest, latest = week_bounds(now, next_week=True)
        return earliest, latest, pref
    if "this week" in lower:
        earliest, latest = week_bounds(now, next_week=False)
    elif "tomorrow" in lower:
        day = (now + timedelta(days=1)).date()
        earliest = datetime.combine(day, DEFAULT_WORK_START)
        latest = datetime.combine(day, DEFAULT_WORK_END)
    elif "today" in lower:
        day = now.date()
        earliest = max(now, datetime.combine(day, DEFAULT_WORK_START))
        latest = datetime.combine(day, DEFAULT_WORK_END)
    else:
        matched_day = None
        force_next = False
        for weekday in WEEKDAY_TO_INDEX:
            if re.search(rf"\bnext\s+{weekday}\b", lower):
                matched_day = weekday
                force_next = True
                break
            if re.search(rf"\bthis\s+{weekday}\b", lower) or re.search(rf"\b{weekday}\b", lower):
                matched_day = weekday
                break
        if matched_day:
            day = next_weekday_date(now, matched_day, force_next_week=force_next)
            earliest = datetime.combine(day, DEFAULT_WORK_START)
            latest = datetime.combine(day, DEFAULT_WORK_END)
        else:
            # Fallback: if dateparser is present, try it.
            parsed = None
            if dateparser is not None:
                parsed = dateparser.parse(text, settings={"RELATIVE_BASE": now, "PREFER_DATES_FROM": "future"})
            if parsed:
                day = parsed.date()
                earliest = datetime.combine(day, DEFAULT_WORK_START)
                latest = datetime.combine(day, DEFAULT_WORK_END)
            else:
                earliest = max(now, datetime.combine(now.date(), DEFAULT_WORK_START))
                latest = datetime.combine((now + timedelta(days=7)).date(), DEFAULT_WORK_END)

    # Apply broad time-of-day preferences.
    if pref in TIME_PREF_WINDOWS and pref != "any":
        pref_start, pref_end = TIME_PREF_WINDOWS[pref]
        earliest = max(earliest, datetime.combine(earliest.date(), pref_start))
        latest = min(latest, datetime.combine(latest.date(), pref_end))

    # Apply explicit after/before constraints.
    base_date = earliest.date()
    after_dt, before_dt = parse_after_before_constraints(text, base_date)
    if after_dt:
        earliest = max(earliest, after_dt)
    if before_dt:
        latest = min(latest, before_dt)

    return earliest, latest, pref


def extract_location(text: str) -> str:
    lower = text.lower()
    for loc in KNOWN_LOCATIONS:
        if re.search(rf"\b{re.escape(loc)}\b", lower):
            return loc
    # Fallback: capture 'at <place>' if it is not a clock time.
    match = re.search(r"\bat\s+([a-z][a-z ]{2,35})$", lower)
    if match and not re.search(r"\d", match.group(1)):
        return clean_text(match.group(1))
    return "home"


def detect_ai_prep(text: str) -> tuple[bool, str]:
    lower = text.lower()
    prep_keywords = [
        "research paper",
        "write a paper",
        "literature review",
        "presentation",
        "prepare slides",
        "proposal",
        "report",
    ]
    needs = any(k in lower for k in prep_keywords)
    if not needs:
        return False, ""
    topic = ""
    match = re.search(r"\b(?:about|on|for)\s+(.+)$", text, flags=re.I)
    if match:
        topic = clean_text(match.group(1))
        topic = re.sub(r"\b(for|during|at)\s+\d+.*$", "", topic, flags=re.I).strip()
    if not topic:
        topic = clean_text(re.sub(r".*?(research paper|write a paper|literature review|presentation|report)", "", text, flags=re.I))
    return True, topic or text


def is_fixed_event(text: str) -> bool:
    lower = text.lower()
    fixed_words = ["appointment", "meeting", "class", "doctor", "flight", "interview", "exam", "call"]
    return any(w in lower for w in fixed_words) and bool(re.search(r"(?:\bat\s+|@\s*)\d{1,2}", lower))


def parse_one_task(text: str, idx: int, now: datetime = NOW) -> TaskItem:
    text = clean_text(text)
    duration = parse_duration_minutes(text)
    earliest, latest, pref = parse_date_window(text, now)
    location = extract_location(text)
    priority = parse_priority(text)
    needs_ai_prep, prep_topic = detect_ai_prep(text)

    fixed_start = None
    fixed_end = None
    # Base date for explicit time should come from earliest date.
    explicit = parse_explicit_clock_time(text, earliest.date())
    if explicit and is_fixed_event(text):
        fixed_start = explicit
        fixed_end = explicit + timedelta(minutes=duration)
        earliest = fixed_start
        latest = fixed_end

    # Remove common date/time/duration phrases from title.
    title = text
    title = re.sub(r"\b(today|tomorrow|this week|next week|this monday|this tuesday|this wednesday|this thursday|this friday|this saturday|this sunday|next monday|next tuesday|next wednesday|next thursday|next friday|next saturday|next sunday)\b", "", title, flags=re.I)
    title = re.sub(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", "", title, flags=re.I)
    title = re.sub(r"\b(morning|afternoon|evening|night)\b", "", title, flags=re.I)
    title = re.sub(r"\b(after|before|at)\s+\d{1,2}(?::\d{2})?\s*(am|pm)?\b", "", title, flags=re.I)
    title = re.sub(r"\bfor\s+\d+(?:\.\d+)?\s*(hours?|hrs?|hr|h|minutes?|mins?|min|m)\b", "", title, flags=re.I)
    title = clean_text(title.strip(" ,.-"))
    if not title:
        title = f"Task {idx}"

    return TaskItem(
        id=f"T{idx:03d}",
        title=title,
        duration_min=duration,
        earliest=earliest,
        latest=latest,
        location=location,
        priority=priority,
        fixed_start=fixed_start,
        fixed_end=fixed_end,
        needs_ai_prep=needs_ai_prep,
        prep_topic=prep_topic,
        time_preference=pref,
        source_text=text,
    )


def parse_spoken_todo(text: str, now: datetime = NOW) -> list[TaskItem]:
    parts = split_spoken_todo(text)
    return [parse_one_task(part, idx=i+1, now=now) for i, part in enumerate(parts)]



# ============================================================
# 4. Commute estimates
# ============================================================

def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = a
    lat2, lon2 = b
    radius_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(x))


def estimate_commute_minutes(loc_a: str, loc_b: str, mode: str = "drive") -> int:
    '''Estimate commute time between two named places.

    This is a prototype heuristic. Production should call Apple MapKit,
    Google Maps, Mapbox, or another provider with privacy safeguards.
    '''
    loc_a = (loc_a or "home").lower().strip()
    loc_b = (loc_b or "home").lower().strip()
    if loc_a == loc_b:
        return 0
    if loc_a in LOCATION_COORDS and loc_b in LOCATION_COORDS:
        km = haversine_km(LOCATION_COORDS[loc_a], LOCATION_COORDS[loc_b])
        speed_kmph = 28 if mode == "drive" else 5
        minutes = (km / max(speed_kmph, 1)) * 60
        # Add parking/walking overhead.
        return int(max(8, round(minutes + 8)))
    return 20


def describe_commute(loc_a: str, loc_b: str) -> str:
    m = estimate_commute_minutes(loc_a, loc_b)
    return f"{m} min from {loc_a} to {loc_b}"



# ============================================================
# 5. Scheduling optimizer
# ============================================================

def round_up_to_step(dt: datetime, step_minutes: int = SCHEDULE_STEP_MINUTES) -> datetime:
    discard = timedelta(minutes=dt.minute % step_minutes, seconds=dt.second, microseconds=dt.microsecond)
    if discard == timedelta(0):
        return dt.replace(second=0, microsecond=0)
    return (dt + (timedelta(minutes=step_minutes) - discard)).replace(second=0, microsecond=0)


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return max(a_start, b_start) < min(a_end, b_end)


def block_busy_window(block: ScheduledBlock, before_min: int = 0, after_min: int = 0) -> tuple[datetime, datetime]:
    return block.start - timedelta(minutes=before_min), block.end + timedelta(minutes=after_min)


def has_overlap(start: datetime, end: datetime, blocks: list[ScheduledBlock]) -> bool:
    return any(overlaps(start, end, b.start, b.end) for b in blocks)


def day_work_bounds(day: datetime.date) -> tuple[datetime, datetime]:
    return datetime.combine(day, DEFAULT_WORK_START), datetime.combine(day, DEFAULT_WORK_END)


def daterange(start_date, end_date):
    d = start_date
    while d <= end_date:
        yield d
        d = d + timedelta(days=1)


def nearest_before_after(blocks: list[ScheduledBlock], start: datetime, end: datetime) -> tuple[Optional[ScheduledBlock], Optional[ScheduledBlock]]:
    before = [b for b in blocks if b.end <= start]
    after = [b for b in blocks if b.start >= end]
    prev_block = max(before, key=lambda b: b.end) if before else None
    next_block = min(after, key=lambda b: b.start) if after else None
    return prev_block, next_block


def time_preference_penalty(task: TaskItem, start: datetime, end: datetime) -> float:
    if task.time_preference == "any":
        return 0.0
    pref_start_t, pref_end_t = TIME_PREF_WINDOWS[task.time_preference]
    pref_start = datetime.combine(start.date(), pref_start_t)
    pref_end = datetime.combine(start.date(), pref_end_t)
    if start >= pref_start and end <= pref_end:
        return 0.0
    return 30.0


def candidate_score(task: TaskItem, start: datetime, end: datetime, blocks: list[ScheduledBlock]) -> float:
    prev_block, next_block = nearest_before_after(blocks, start, end)
    commute_prev = estimate_commute_minutes(prev_block.location, task.location) if prev_block else 0
    commute_next = estimate_commute_minutes(task.location, next_block.location) if next_block else 0
    urgency_weight = max(1, 6 - task.priority)
    minutes_until_deadline = max(1, int((task.latest - end).total_seconds() // 60))
    deadline_pressure = 500 / minutes_until_deadline
    start_delay = max(0, int((start - task.earliest).total_seconds() // 60)) / 120
    return (
        commute_prev * 1.2
        + commute_next * 0.7
        + time_preference_penalty(task, start, end)
        + start_delay / urgency_weight
        + deadline_pressure * urgency_weight
    )


def feasible_candidate(task: TaskItem, start: datetime, blocks: list[ScheduledBlock]) -> tuple[bool, str, datetime, datetime]:
    end = start + timedelta(minutes=task.duration_min)
    if start < task.earliest or end > task.latest:
        return False, "outside task time window", start, end

    work_start, work_end = day_work_bounds(start.date())
    if start < work_start or end > work_end:
        return False, "outside workday bounds", start, end

    prev_block, next_block = nearest_before_after(blocks, start, end)
    commute_prev = estimate_commute_minutes(prev_block.location, task.location) if prev_block else 0
    commute_next = estimate_commute_minutes(task.location, next_block.location) if next_block else 0

    protected_start = start - timedelta(minutes=task.buffer_before_min + commute_prev)
    protected_end = end + timedelta(minutes=task.buffer_after_min + commute_next)

    if protected_start < work_start:
        return False, "not enough pre-buffer/commute time", protected_start, protected_end
    if protected_end > work_end:
        return False, "not enough post-buffer/commute time", protected_start, protected_end
    if has_overlap(protected_start, protected_end, blocks):
        return False, "overlaps existing block", protected_start, protected_end
    return True, "ok", protected_start, protected_end


def add_fixed_events_to_blocks(fixed_events: list[CalendarEvent]) -> list[ScheduledBlock]:
    blocks = []
    for event in fixed_events:
        # Protect fixed events with buffers in the busy list.
        start = event.start - timedelta(minutes=event.buffer_before_min)
        end = event.end + timedelta(minutes=event.buffer_after_min)
        blocks.append(ScheduledBlock(
            title=event.title,
            start=start,
            end=end,
            location=event.location,
            block_type="fixed_event",
            notes=f"includes {event.buffer_before_min}+{event.buffer_after_min} min buffer",
        ))
    return sorted(blocks, key=lambda b: b.start)


def optimize_calendar(tasks: list[TaskItem], fixed_events: Optional[list[CalendarEvent]] = None) -> tuple[list[ScheduledBlock], list[dict[str, Any]]]:
    '''Schedule tasks and return scheduled blocks plus unscheduled reasons.'''
    fixed_events = fixed_events or []
    blocks: list[ScheduledBlock] = add_fixed_events_to_blocks(fixed_events)
    unscheduled: list[dict[str, Any]] = []

    # Fixed tasks from speech are treated as fixed events.
    for task in [t for t in tasks if t.fixed_start and t.fixed_end]:
        start = task.fixed_start - timedelta(minutes=task.buffer_before_min)
        end = task.fixed_end + timedelta(minutes=task.buffer_after_min)
        if has_overlap(start, end, blocks):
            unscheduled.append({"task_id": task.id, "title": task.title, "reason": "fixed event conflict"})
        else:
            blocks.append(ScheduledBlock(
                title=task.title,
                start=start,
                end=end,
                location=task.location,
                block_type="fixed_event",
                task_id=task.id,
                needs_ai_prep=task.needs_ai_prep,
                prep_topic=task.prep_topic,
                notes=f"fixed from speech; includes {task.buffer_before_min}+{task.buffer_after_min} min buffer",
            ))
            blocks.sort(key=lambda b: b.start)

    flexible_tasks = [t for t in tasks if not (t.fixed_start and t.fixed_end)]
    flexible_tasks.sort(key=lambda t: (t.priority, t.latest, -t.duration_min))

    for task in flexible_tasks:
        best = None
        best_score = float("inf")
        fail_reasons = {}

        current_day = task.earliest.date()
        end_day = task.latest.date()
        for day in daterange(current_day, end_day):
            work_start, work_end = day_work_bounds(day)
            candidate_start = max(task.earliest, work_start)
            latest_start = min(task.latest - timedelta(minutes=task.duration_min), work_end - timedelta(minutes=task.duration_min))
            candidate_start = round_up_to_step(candidate_start)
            while candidate_start <= latest_start:
                ok, reason, protected_start, protected_end = feasible_candidate(task, candidate_start, blocks)
                if ok:
                    candidate_end = candidate_start + timedelta(minutes=task.duration_min)
                    score = candidate_score(task, candidate_start, candidate_end, blocks)
                    if score < best_score:
                        best_score = score
                        best = (candidate_start, candidate_end, protected_start, protected_end)
                else:
                    fail_reasons[reason] = fail_reasons.get(reason, 0) + 1
                candidate_start += timedelta(minutes=SCHEDULE_STEP_MINUTES)

        if best is None:
            reason = ", ".join([f"{k} ({v})" for k, v in sorted(fail_reasons.items(), key=lambda x: -x[1])[:3]]) or "no candidate slots"
            unscheduled.append({"task_id": task.id, "title": task.title, "reason": reason})
            continue

        start, end, protected_start, protected_end = best
        # Store the task block. The optimizer used protected_start/protected_end internally for buffers and commute.
        notes = f"optimizer score={best_score:.2f}; protected window {protected_start.strftime('%H:%M')}-{protected_end.strftime('%H:%M')}"
        blocks.append(ScheduledBlock(
            title=task.title,
            start=start,
            end=end,
            location=task.location,
            block_type="flexible_task",
            task_id=task.id,
            needs_ai_prep=task.needs_ai_prep,
            prep_topic=task.prep_topic,
            notes=notes,
        ))
        blocks.sort(key=lambda b: b.start)

    return blocks, unscheduled


def blocks_to_dataframe(blocks: list[ScheduledBlock]) -> pd.DataFrame:
    if not blocks:
        return pd.DataFrame()
    rows = [block_to_dict(b) for b in sorted(blocks, key=lambda x: x.start)]
    df = pd.DataFrame(rows)
    df["start"] = pd.to_datetime(df["start"])
    df["end"] = pd.to_datetime(df["end"])
    cols = ["start", "end", "duration_min", "block_type", "title", "location", "needs_ai_prep", "prep_topic", "notes", "task_id"]
    return df[cols]



# ============================================================
# 6. Reminder generation
# ============================================================

def build_reminders(schedule_df: pd.DataFrame, now: datetime = NOW, lead_minutes: list[int] | None = None) -> pd.DataFrame:
    lead_minutes = [24 * 60, 60, 15] if lead_minutes is None else list(lead_minutes)
    if schedule_df.empty:
        return pd.DataFrame(columns=["reminder_time", "event_start", "lead_min", "title", "message"])
    rows = []
    for _, row in schedule_df.iterrows():
        start = pd.Timestamp(row["start"]).to_pydatetime()
        if row["block_type"] not in {"fixed_event", "flexible_task"}:
            continue
        for lead in lead_minutes:
            reminder_time = start - timedelta(minutes=lead)
            if reminder_time >= now:
                rows.append({
                    "reminder_time": reminder_time,
                    "event_start": start,
                    "lead_min": lead,
                    "title": row["title"],
                    "message": f"In {lead} minutes: {row['title']} at {row['location']}.",
                })
    if not rows:
        return pd.DataFrame(columns=["reminder_time", "event_start", "lead_min", "title", "message"])
    return pd.DataFrame(rows).sort_values("reminder_time").reset_index(drop=True)



# ============================================================
# 7. AI preparation pipeline
# ============================================================

FALLBACK_PAPERS = [
    {
        "title": "Machine learning for esports performance analysis",
        "authors": "Example Author",
        "year": "2021",
        "venue": "Demo fallback source",
        "url": "",
        "abstract": "A fallback placeholder about modeling player and team performance in esports when live search is unavailable.",
        "citationCount": 0,
    },
    {
        "title": "Data-driven analysis of team strategy in multiplayer online games",
        "authors": "Example Author",
        "year": "2020",
        "venue": "Demo fallback source",
        "url": "",
        "abstract": "A fallback placeholder about strategy, telemetry, and player behavior in team-based games.",
        "citationCount": 0,
    },
]


def search_semantic_scholar(query: str, limit: int = 8) -> list[dict[str, Any]]:
    '''Search Semantic Scholar Graph API without an API key.

    The public endpoint may be rate limited. This function handles failures gracefully.
    '''
    if requests is None:
        return FALLBACK_PAPERS
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    fields = "title,authors,year,venue,url,abstract,citationCount"
    params = {"query": query, "limit": limit, "fields": fields}
    try:
        response = requests.get(url, params=params, timeout=20)
        if response.status_code != 200:
            print("Semantic Scholar search failed:", response.status_code, response.text[:200])
            return FALLBACK_PAPERS
        data = response.json().get("data", [])
        papers = []
        for item in data:
            authors = ", ".join([a.get("name", "") for a in item.get("authors", [])[:4]])
            papers.append({
                "title": item.get("title") or "Untitled",
                "authors": authors,
                "year": item.get("year") or "",
                "venue": item.get("venue") or "",
                "url": item.get("url") or "",
                "abstract": item.get("abstract") or "",
                "citationCount": item.get("citationCount") or 0,
            })
        return papers or FALLBACK_PAPERS
    except Exception as exc:
        print("Semantic Scholar search exception:", exc)
        return FALLBACK_PAPERS


def extract_key_terms(papers: list[dict[str, Any]], top_n: int = 12) -> list[str]:
    corpus = "\n".join([p.get("title", "") + " " + p.get("abstract", "") for p in papers])
    tokens = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", corpus.lower())
    stop = {
        "this", "that", "with", "from", "using", "analysis", "study", "paper", "based",
        "game", "games", "data", "model", "models", "performance", "player", "players",
        "team", "teams", "online", "results", "approach", "method",
    }
    counts = {}
    for token in tokens:
        if token in stop:
            continue
        counts[token] = counts.get(token, 0) + 1
    return [w for w, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:top_n]]


def make_research_packet(topic: str, papers: list[dict[str, Any]], event_start: Optional[datetime] = None) -> str:
    terms = extract_key_terms(papers)
    lines = []
    lines.append(f"# Research Preparation Packet: {topic}")
    if event_start:
        lines.append(f"\nPrepared for calendar event starting: {event_start.isoformat(sep=' ', timespec='minutes')}")
    lines.append("\n## 1. Working research question")
    lines.append(f"How can existing research help explain, analyze, or build a project about **{topic}**?")
    lines.append("\n## 2. Key terms to investigate")
    if terms:
        lines.append(", ".join(terms))
    else:
        lines.append("No key terms extracted yet.")
    lines.append("\n## 3. Candidate papers")
    for i, p in enumerate(papers, 1):
        title = p.get("title", "Untitled")
        authors = p.get("authors", "")
        year = p.get("year", "")
        venue = p.get("venue", "")
        url = p.get("url", "")
        abstract = p.get("abstract", "") or "No abstract available."
        abstract = clean_text(abstract)[:600]
        lines.append(f"\n### {i}. {title}")
        lines.append(f"- Authors: {authors}")
        lines.append(f"- Year/Venue: {year} {venue}")
        if url:
            lines.append(f"- URL: {url}")
        lines.append(f"- Summary note: {abstract}")
    lines.append("\n## 4. Suggested paper/report outline")
    lines.append("1. Introduction and motivation")
    lines.append("2. Background and definitions")
    lines.append("3. Related work themes")
    lines.append("4. Data sources and methods")
    lines.append("5. Analysis or prototype design")
    lines.append("6. Limitations, ethics, privacy, and future work")
    lines.append("7. References")
    lines.append("\n## 5. To-do list before the scheduled work block")
    lines.append("- Read abstracts and select the 5 most relevant sources.")
    lines.append("- Save citation links in the project bibliography.")
    lines.append("- Decide the exact thesis or app angle.")
    lines.append("- Draft one paragraph for the introduction.")
    return "\n".join(lines)


def prepare_for_ai_events(schedule_df: pd.DataFrame, output_dir: str = "ai_prep_packets") -> list[Path]:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    written = []
    if schedule_df.empty:
        return written
    ai_rows = schedule_df[schedule_df["needs_ai_prep"] == True]
    for _, row in ai_rows.iterrows():
        topic = row["prep_topic"] or row["title"]
        event_start = pd.Timestamp(row["start"]).to_pydatetime()
        print(f"Preparing research packet for: {topic}")
        papers = search_semantic_scholar(topic, limit=8)
        packet_md = make_research_packet(topic, papers, event_start=event_start)
        safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", topic).strip("_")[:60] or "research_packet"
        file_path = output_path / f"{safe_name}.md"
        file_path.write_text(packet_md, encoding="utf-8")
        written.append(file_path)
    return written

# The calendar exporter supports Google/Apple-friendly UTC dates, stable UIDs,
# escaped + folded RFC 5545 lines, optional reminders, and local timezone input.
# Keep this public function available for the original Colab and test imports.
from calendar_export import schedule_to_ics  # noqa: E402
