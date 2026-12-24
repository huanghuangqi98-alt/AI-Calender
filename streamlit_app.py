"""AI Calendar Organizer — a single-page calendar with voice/typed AI planning.

Author: Qi Huang
Advisor: Dr. Qingyang Xiao
"""
from __future__ import annotations

import calendar
import hashlib
import html
import io
import json
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
import streamlit as st

from ai_calendar_core import (
    CalendarEvent,
    blocks_to_dataframe,
    optimize_calendar,
    parse_spoken_todo,
    schedule_to_ics,
)
from calendar_export import merge_calendar_events, parse_ics


st.set_page_config(
    page_title="AI Calendar Organizer",
    page_icon="📅",
    layout="wide",
    initial_sidebar_state="collapsed",
)

AUTHOR = "Qi Huang"
ADVISOR = "Dr. Qingyang Xiao"

# Defaults that used to be sidebar settings.
DEFAULT_BUFFER_MIN = 10
REMINDER_MINUTES = [15, 60, 1440]

PALETTES = {
    "Terra": {"ink": "#524646", "stone": "#A8A492", "cream": "#FCF2E5", "card": "#FAEAD6",
              "coral": "#EC5B38", "muted": "#C5BDB0", "muted_fg": "#6E665C"},
    "Sage": {"ink": "#405247", "stone": "#C7D3C0", "cream": "#F7F4ED", "card": "#EDF0E6",
             "coral": "#A47C3B", "muted": "#D8DED2", "muted_fg": "#647066"},
    "Moss": {"ink": "#40513F", "stone": "#DCCFC0", "cream": "#FDF6ED", "card": "#F0E5D7",
             "coral": "#778873", "muted": "#E4D8C9", "muted_fg": "#756D63"},
    "Ember": {"ink": "#512D33", "stone": "#FFE5BF", "cream": "#FFFDFC", "card": "#FFF2DB",
              "coral": "#F62440", "muted": "#FFE8E0", "muted_fg": "#785B5E"},
    "Ocean": {"ink": "#22313F", "stone": "#A9B8C2", "cream": "#F3F7F9", "card": "#E6EEF2",
              "coral": "#2C7BB6", "muted": "#C9D4DB", "muted_fg": "#5A6B78"},
    "Lavender": {"ink": "#3F3550", "stone": "#BFB3D1", "cream": "#F8F5FB", "card": "#EDE7F4",
                 "coral": "#8A5CC9", "muted": "#D9D0E6", "muted_fg": "#6C6280"},
}
DEFAULT_PALETTE = "Terra"

PLAN_PLACEHOLDER = (
    "Tomorrow 10am meeting at office for 1 hour.\n"
    "Saturday morning gym for 1 hour.\n"
    "Sunday evening write a research paper for 3 hours at library."
)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def add_months(d: date, months: int) -> date:
    index = (d.year * 12 + d.month - 1) + months
    year, month0 = divmod(index, 12)
    return date(year, month0 + 1, 1)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


# -----------------------------------------------------------------------------
# Timezone: auto-detected from the browser, shown as UTC offsets
# -----------------------------------------------------------------------------
def utc_label(tz_name: str) -> str:
    offset = datetime.now(ZoneInfo(tz_name)).utcoffset() or timedelta(0)
    total = int(offset.total_seconds() // 60)
    sign = "+" if total >= 0 else "−"
    hours, minutes = divmod(abs(total), 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def detected_timezone() -> str | None:
    name = getattr(st.context, "timezone", None)
    if not name:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return name


# Fixed whole-hour offsets. Note the POSIX sign flip: Etc/GMT+5 is UTC−05:00.
FIXED_ZONES = [f"Etc/GMT{-h:+d}" if h else "Etc/GMT" for h in range(-12, 15)]


def timezone_options() -> tuple[list[str], dict[str, str], int]:
    auto = detected_timezone()
    options = ([auto] if auto else []) + [z for z in FIXED_ZONES if z != auto]
    labels = {z: utc_label(z) for z in options}
    if auto:
        labels[auto] = f"{labels[auto]} (auto)"
    default = 0 if auto else options.index("Etc/GMT")
    return options, labels, default


# -----------------------------------------------------------------------------
# State: one list of events, saved in the browser's localStorage
# -----------------------------------------------------------------------------
STORAGE_KEY = "ai-calendar-organizer.events.v1"

_STORE_JS = """
export default function ({ data, setStateValue }) {
  const KEY = "%s";
  let ls = null;
  try { ls = window.localStorage; } catch (e) {}
  if (data && typeof data.save === "string") {
    try { if (ls && ls.getItem(KEY) !== data.save) ls.setItem(KEY, data.save); } catch (e) {}
  } else {
    let stored = "";
    try { stored = (ls && ls.getItem(KEY)) || ""; } catch (e) {}
    setStateValue("loaded", stored === "" ? "[]" : stored);
  }
}
""" % STORAGE_KEY

browser_store = st.components.v2.component("browser_store", js=_STORE_JS)

MATERIAL_BY_KIND = {"manual": "ink", "imported": "soft"}


def session_defaults(today: date) -> None:
    defaults = {
        "todo_input": "",
        "calendar_cursor": date(today.year, today.month, 1),
        "selected_date": today,
        "events": [],
        "restored": False,
        "palette": DEFAULT_PALETTE,
        "unscheduled": [],
        "last_audio_hash": None,
        "last_import_hash": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def new_event(title: str, start: datetime, end: datetime, location: str,
              kind: str, material: str | None = None) -> dict:
    return {
        "id": uuid.uuid4().hex[:12],
        "title": title,
        "start": start,
        "end": end,
        "location": location,
        "kind": kind,
        "material": material or MATERIAL_BY_KIND.get(kind, "stone"),
    }


def serialize_state(events: list[dict], theme: str) -> str:
    return json.dumps(
        {
            "theme": theme,
            "events": [{**e, "start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in events],
        },
        ensure_ascii=False, sort_keys=True,
    )


def deserialize_state(payload: str) -> tuple[list[dict], str | None]:
    try:
        data = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return [], None
    if isinstance(data, list):  # saves from before themes were stored
        data = {"events": data}
    if not isinstance(data, dict):
        return [], None
    theme = data.get("theme") if data.get("theme") in PALETTES else None
    rows = data.get("events")
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            out.append({
                "id": str(r.get("id") or uuid.uuid4().hex[:12]),
                "title": str(r["title"]),
                "start": datetime.fromisoformat(r["start"]),
                "end": datetime.fromisoformat(r["end"]),
                "location": str(r.get("location", "")),
                "kind": str(r.get("kind", "manual")),
                "material": str(r.get("material", "stone")),
            })
        except (KeyError, TypeError, ValueError):
            continue
    return out, theme


def sync_with_browser() -> None:
    """Load saved events once per session, then write every change back."""
    if not st.session_state.restored:
        result = browser_store(data={"save": None}, key="browser_store_load",
                               on_loaded_change=lambda: None)
        loaded = getattr(result, "loaded", None)
        if loaded is not None:
            saved_events, saved_theme = deserialize_state(loaded)
            st.session_state.events = saved_events + st.session_state.events
            if saved_theme:
                st.session_state.palette = saved_theme
            st.session_state.restored = True
            st.rerun()
    else:
        browser_store(data={"save": serialize_state(st.session_state.events, st.session_state.palette)},
                      key="browser_store_save")


def add_events(new: list[dict]) -> int:
    """Append events, skipping exact duplicates. Returns how many were added."""
    seen = {(e["title"], e["start"], e["end"]) for e in st.session_state.events}
    added = 0
    for e in new:
        k = (e["title"], e["start"], e["end"])
        if k not in seen:
            st.session_state.events.append(e)
            seen.add(k)
            added += 1
    return added


def ui_events_df() -> pd.DataFrame:
    """Calendar display and .ics export share exactly the same event list."""
    events = st.session_state.get("events", [])
    if not events:
        return pd.DataFrame(columns=["start", "end", "title", "location", "block_type", "notes", "material", "id"])
    df = pd.DataFrame(
        [
            {
                "start": pd.Timestamp(e["start"]),
                "end": pd.Timestamp(e["end"]),
                "title": e["title"],
                "location": e["location"],
                "block_type": "manual_event",
                "notes": "",
                "material": e["material"],
                "id": e["id"],
            }
            for e in events
        ]
    )
    return df.sort_values(["start", "end", "title"]).reset_index(drop=True)


# -----------------------------------------------------------------------------
# Theme
# -----------------------------------------------------------------------------
def inject_theme(p: dict[str, str]) -> None:
    st.markdown(
        f"""
        <style>
        :root {{
          --ink: {p['ink']}; --stone: {p['stone']}; --cream: {p['cream']};
          --card: {p['card']}; --coral: {p['coral']}; --muted: {p['muted']};
          --muted-fg: {p['muted_fg']};
        }}
        html, body, [data-testid="stAppViewContainer"], .stApp {{
          background: var(--cream) !important; color: var(--ink) !important;
        }}
        [data-testid="stHeader"] {{ background: rgba(0,0,0,0) !important; }}
        .block-container {{ max-width: 1400px; padding-top: 3.6rem; padding-bottom: 2rem; }}
        h1, h2, h3, h4, p, label, .stMarkdown {{ color: var(--ink); }}
        .app-title {{ font-size: 1.5rem; font-weight: 850; letter-spacing: -.03em; margin: 0; }}
        .period-label {{ text-align:center; text-transform:uppercase; font-weight:800; font-size:1.15rem; margin:0; }}
        .side-label {{ font-weight: 800; font-size: 1rem; margin: 0; }}

        div[data-testid="stButton"] > button,
        div[data-testid="stDownloadButton"] > button,
        div[data-testid="stPopover"] > div > button,
        div[data-testid="stFormSubmitButton"] > button {{
          border: 1.5px solid var(--ink) !important; border-radius: 5px !important;
          background: var(--card) !important; color: var(--ink) !important;
          box-shadow: none !important; font-weight: 700 !important;
        }}
        div[data-testid="stButton"] > button[kind="primary"],
        div[data-testid="stDownloadButton"] > button[kind="primary"],
        div[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {{
          background: var(--coral) !important; color: var(--cream) !important; border-color: var(--coral) !important;
        }}
        div[data-testid="stButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {{ border-color: var(--coral) !important; }}

        div[data-baseweb="input"] > div, div[data-baseweb="select"] > div, textarea, input {{
          background: color-mix(in srgb, var(--cream) 88%, white 12%) !important;
          border-color: var(--stone) !important; color: var(--ink) !important;
        }}
        [class*="st-key-info_"] [data-testid="stPopoverButton"] {{
          border: none !important; background: transparent !important; padding: 0 .2rem !important;
          min-height: 0 !important; font-size: 1.1rem !important; color: var(--muted-fg) !important;
        }}
        [class*="st-key-info_"] [data-testid="stPopoverButton"]:hover {{ color: var(--coral) !important; }}
        [class*="st-key-info_"] [data-testid="stIconMaterial"] {{ display: none; }}
        [data-testid="stForm"] {{ border: 1px solid var(--stone); background: var(--card); }}

        /* Calendar */
        .month-grid {{ display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:1px;
          background:var(--stone); border:1px solid var(--stone); border-radius:6px; overflow:hidden; }}
        .weekday {{ background:var(--cream); padding:.6rem .3rem; text-align:center;
          font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:.65rem;
          text-transform:uppercase; letter-spacing:.11em; color:var(--muted-fg); }}
        .day-cell {{ min-height:112px; background:var(--card); padding:.45rem; overflow:hidden; }}
        .day-cell.outside {{ background:color-mix(in srgb, var(--muted) 45%, var(--cream) 55%); opacity:.68; }}
        .day-cell.selected {{ box-shadow: inset 0 -5px 0 var(--coral); }}
        .day-number {{ display:inline-block; font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
          font-size:.78rem; font-weight:750; margin-bottom:.35rem; }}
        .day-number.today {{ background:var(--ink); color:var(--cream); padding:.12rem .34rem; border-radius:3px; }}
        .event-chip {{ display:block; width:100%; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
          border-radius:3px; padding:.22rem .34rem; margin-bottom:.22rem; font-size:.67rem; font-weight:720; }}
        .chip-coral {{ background:var(--coral); color:var(--cream); }}
        .chip-stone {{ background:var(--stone); color:var(--ink); }}
        .chip-ink {{ background:var(--ink); color:var(--cream); }}
        .chip-soft {{ background:color-mix(in srgb, var(--coral) 22%, var(--cream) 78%); color:var(--ink); }}
        .more-chip {{ font-size:.62rem; color:var(--muted-fg); font-family:ui-monospace,monospace; }}

        .week-grid {{ display:grid; grid-template-columns:repeat(7,minmax(120px,1fr)); gap:1px;
          background:var(--stone); border:1px solid var(--stone); border-radius:6px; overflow-x:auto; }}
        .week-day {{ min-height:350px; background:var(--card); padding:.6rem; }}
        .week-day.selected {{ box-shadow: inset 0 5px 0 var(--coral); }}
        .week-head {{ border-bottom:1px solid var(--stone); padding-bottom:.45rem; margin-bottom:.55rem; }}
        .week-name {{ font-family:ui-monospace,monospace; font-size:.62rem; text-transform:uppercase; color:var(--muted-fg); }}
        .week-date {{ font-size:1.2rem; font-weight:800; }}
        .week-event {{ border-left:4px solid var(--coral); background:var(--cream); padding:.45rem .5rem; margin-bottom:.5rem; border-radius:3px; }}
        .week-time {{ font-family:ui-monospace,monospace; font-size:.62rem; color:var(--muted-fg); }}
        .week-title {{ font-size:.76rem; font-weight:750; line-height:1.25; }}
        .week-loc {{ font-size:.65rem; color:var(--muted-fg); }}

        .year-grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.8rem; }}
        .mini-month {{ background:var(--card); border:1px solid var(--stone); border-radius:5px; padding:.7rem; }}
        .mini-title {{ font-family:ui-monospace,monospace; font-weight:800; text-transform:uppercase; font-size:.68rem; margin-bottom:.45rem; }}
        .mini-grid {{ display:grid; grid-template-columns:repeat(7,1fr); gap:2px; text-align:center; }}
        .mini-day {{ font-size:.58rem; padding:2px; border-radius:2px; }}
        .mini-day.has {{ background:color-mix(in srgb, var(--coral) 28%, var(--cream) 72%); font-weight:800; }}
        .mini-day.today {{ background:var(--ink); color:var(--cream); }}
        .mini-day.out {{ opacity:.25; }}

        button[data-variant="segmented_control"][aria-checked="true"] {{
          background: color-mix(in srgb, var(--coral) 14%, white 86%) !important;
          border-color: var(--coral) !important; color: var(--ink) !important;
        }}
        button[data-variant="segmented_control"]:hover {{ border-color: var(--coral) !important; color: var(--ink) !important; }}
        [data-testid="stRadioOption"][data-selected] > div > div:first-child {{
          background: var(--coral) !important; border-color: var(--coral) !important;
        }}
        [data-eid], .more-chip[data-day], .mini-day.pick {{ cursor: pointer; }}
        .day-cell[data-day], .week-day[data-day] {{ cursor: pointer; }}
        .event-chip[data-eid]:hover {{ filter: brightness(1.08); box-shadow: 0 0 0 1.5px var(--ink); }}
        .week-event[data-eid]:hover {{ box-shadow: 0 0 0 1.5px var(--coral); }}
        .mini-day.pick:hover {{ outline: 1.5px solid var(--coral); }}
        [data-eid]:focus-visible, [data-day]:focus-visible {{ outline: 2px solid var(--coral); outline-offset: 1px; }}
        .week-date.today {{ color: var(--coral); }}
        .swatches {{ display:flex; gap:4px; margin:.1rem 0 .6rem; }}
        .swatches span {{ width:22px; height:22px; border-radius:4px; border:1px solid rgba(0,0,0,.15); }}
        .detail-title {{ font-size:1.35rem; font-weight:850; margin:0 0 .3rem; }}
        .detail-row {{ margin:.15rem 0; }}
        .detail-tag {{ display:inline-block; font-size:.75rem; padding:.1rem .45rem; border-radius:4px;
          background:var(--card); border:1px solid var(--stone); margin-top:.4rem; }}

        @media (max-width: 900px) {{
          .day-cell {{ min-height:80px; padding:.3rem; }}
          .event-chip {{ font-size:.56rem; }}
          .year-grid {{ grid-template-columns:repeat(2,1fr); }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def events_on_day(events: pd.DataFrame, d: date) -> pd.DataFrame:
    if events.empty:
        return events
    mask = events["start"].dt.date == d
    return events.loc[mask].sort_values("start")


def chip_class(material: str) -> str:
    return {
        "coral": "chip-coral",
        "stone": "chip-stone",
        "ink": "chip-ink",
        "soft": "chip-soft",
    }.get(str(material), "chip-stone")


# Each renderer returns HTML. Clickable parts carry data attributes that the
# calendar component turns into events for Python:
#   data-eid  -> open that event's details
#   data-day  -> select that day (data-view optionally switches the view)
def _event_attrs(row) -> str:
    return f'data-eid="{esc(row["id"])}" role="button" tabindex="0"'


def render_month(cursor: date, selected: date, events: pd.DataFrame, today: date) -> str:
    cal = calendar.Calendar(firstweekday=0)
    days = [d for week in cal.monthdatescalendar(cursor.year, cursor.month) for d in week]
    parts = ['<div class="month-grid">']
    for name in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]:
        parts.append(f'<div class="weekday">{name}</div>')
    for d in days:
        classes = ["day-cell"]
        if d.month != cursor.month:
            classes.append("outside")
        if d == selected:
            classes.append("selected")
        ncls = "day-number today" if d == today else "day-number"
        parts.append(f'<div class="{" ".join(classes)}" data-day="{d.isoformat()}"><span class="{ncls}">{d.day}</span>')
        de = events_on_day(events, d)
        for _, row in de.head(3).iterrows():
            t = pd.Timestamp(row["start"]).strftime("%H:%M")
            cls = chip_class(row.get("material", "stone"))
            parts.append(
                f'<span class="event-chip {cls}" {_event_attrs(row)} title="{esc(row["title"])}">'
                f'{t} · {esc(row["title"])}</span>'
            )
        if len(de) > 3:
            parts.append(
                f'<span class="more-chip" data-day="{d.isoformat()}" data-view="Week" role="button" '
                f'tabindex="0">+{len(de)-3} more</span>'
            )
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def render_week(selected: date, events: pd.DataFrame, today: date) -> str:
    start = monday_of(selected)
    parts = ['<div class="week-grid">']
    for i in range(7):
        d = start + timedelta(days=i)
        cls = "week-day selected" if d == selected else "week-day"
        dcls = "week-date today" if d == today else "week-date"
        parts.append(
            f'<div class="{cls}" data-day="{d.isoformat()}"><div class="week-head">'
            f'<div class="week-name">{d.strftime("%a")}</div>'
            f'<div class="{dcls}">{d.day} {d.strftime("%b")}</div></div>'
        )
        de = events_on_day(events, d)
        if de.empty:
            parts.append('<div class="more-chip">Open day</div>')
        for _, row in de.iterrows():
            start_t = pd.Timestamp(row["start"]).strftime("%H:%M")
            end_t = pd.Timestamp(row["end"]).strftime("%H:%M")
            parts.append(
                f'<div class="week-event" {_event_attrs(row)}>'
                f'<div class="week-time">{start_t}–{end_t}</div>'
                f'<div class="week-title">{esc(row["title"])}</div>'
                f'<div class="week-loc">{esc(row.get("location", ""))}</div>'
                "</div>"
            )
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def render_year(year: int, events: pd.DataFrame, today: date) -> str:
    c = calendar.Calendar(firstweekday=0)
    has_dates = set(events["start"].dt.date) if not events.empty else set()
    parts = ['<div class="year-grid">']
    for month in range(1, 13):
        parts.append(f'<div class="mini-month"><div class="mini-title">{calendar.month_name[month]}</div><div class="mini-grid">')
        for w in ["M", "T", "W", "T", "F", "S", "S"]:
            parts.append(f'<div class="mini-day" style="font-weight:800;opacity:.55">{w}</div>')
        for d in (d for week in c.monthdatescalendar(year, month) for d in week):
            if d.month != month:
                parts.append(f'<div class="mini-day out">{d.day}</div>')
                continue
            classes = ["mini-day", "pick"]
            if d in has_dates:
                classes.append("has")
            if d == today:
                classes.append("today")
            parts.append(
                f'<div class="{" ".join(classes)}" data-day="{d.isoformat()}" data-view="Month" '
                f'role="button" tabindex="0">{d.day}</div>'
            )
        parts.append("</div></div>")
    parts.append("</div>")
    return "".join(parts)


_CALENDAR_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  // The HTML is built in Python with every user-supplied value escaped.
  parentElement.innerHTML = data.html;
  const act = (target) => {
    const ev = target.closest("[data-eid]");
    if (ev) { setTriggerValue("event", ev.dataset.eid); return true; }
    const day = target.closest("[data-day]");
    if (day) {
      setTriggerValue("day", day.dataset.day + "|" + (day.dataset.view || ""));
      return true;
    }
    return false;
  };
  parentElement.onclick = (e) => { act(e.target); };
  parentElement.onkeydown = (e) => {
    if ((e.key === "Enter" || e.key === " ") && act(e.target)) e.preventDefault();
  };
}
"""

calendar_view = st.components.v2.component("calendar_view", js=_CALENDAR_JS, isolate_styles=False)


def fixed_calendar_events() -> list[CalendarEvent]:
    return [
        CalendarEvent(
            title=e["title"], start=e["start"], end=e["end"],
            location=e.get("location") or "home",
            buffer_before_min=DEFAULT_BUFFER_MIN, buffer_after_min=DEFAULT_BUFFER_MIN,
            source="calendar",
        )
        for e in st.session_state.events
    ]


def info(body: str) -> None:
    """A small ⓘ button that reveals explanatory text on click."""
    st.session_state["_info_n"] = st.session_state.get("_info_n", 0) + 1
    with st.container(key=f"info_{st.session_state['_info_n']}"):
        with st.popover("ⓘ"):
            st.markdown(body)


def transcribe(audio_bytes: bytes) -> str:
    import speech_recognition as sr

    recognizer = sr.Recognizer()
    with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
        audio_data = recognizer.record(source)
    return recognizer.recognize_google(audio_data)


def jump_to(d: date) -> None:
    st.session_state.selected_date = d
    st.session_state.calendar_cursor = date(d.year, d.month, 1)


def build_ai_schedule(text: str, now: datetime) -> int:
    """Place the typed plans around existing events and append them."""
    tasks = parse_spoken_todo(text, now=now)
    for task in tasks:
        task.buffer_before_min = DEFAULT_BUFFER_MIN
        task.buffer_after_min = DEFAULT_BUFFER_MIN
    blocks, unscheduled = optimize_calendar(tasks, fixed_events=fixed_calendar_events())
    st.session_state.unscheduled = unscheduled
    df = blocks_to_dataframe(blocks)
    if df.empty:
        return 0
    # Blocks without a task_id are the existing events passed in as constraints.
    planned = merge_calendar_events(df[df["task_id"].astype(str) != ""], None)
    new = [
        new_event(str(r["title"]), pd.Timestamp(r["start"]).to_pydatetime(),
                  pd.Timestamp(r["end"]).to_pydatetime(), str(r["location"]), "ai", str(r["material"]))
        for _, r in planned.iterrows()
    ]
    if new:
        jump_to(min(e["start"] for e in new).date())
    return add_events(new)


def import_ics(uploaded, timezone_name: str) -> None:
    raw = uploaded.getvalue()
    digest = hashlib.sha256(raw).hexdigest()
    if digest == st.session_state.last_import_hash:
        return
    st.session_state.last_import_hash = digest
    try:
        parsed = parse_ics(raw.decode("utf-8", errors="replace"), timezone_name)
    except ValueError:
        parsed = []
    added = add_events([
        new_event(p["title"], p["start"], p["end"], p["location"], "imported") for p in parsed
    ])
    if added:
        jump_to(min(p["start"] for p in parsed).date())
        st.toast(f"Imported {added} event(s).")
        st.rerun()
    st.toast("No new events found in that file.")


KIND_LABELS = {"ai": "Planned by AI", "manual": "Added by hand", "imported": "Imported from .ics"}


@st.dialog("Event")
def event_dialog(eid: str) -> None:
    ev = next((e for e in st.session_state.events if e["id"] == eid), None)
    if ev is None:
        st.write("This event no longer exists.")
        return
    if st.session_state.get("editing_eid") != eid:
        minutes = int((ev["end"] - ev["start"]).total_seconds() // 60)
        st.markdown(
            f'<p class="detail-title">{esc(ev["title"])}</p>'
            f'<p class="detail-row">📅 {ev["start"]:%A, %d %B %Y}</p>'
            f'<p class="detail-row">🕒 {ev["start"]:%H:%M} – {ev["end"]:%H:%M} · {minutes} min</p>'
            + (f'<p class="detail-row">📍 {esc(ev["location"])}</p>' if ev.get("location") else "")
            + f'<span class="detail-tag">{esc(KIND_LABELS.get(ev.get("kind"), "Event"))}</span>',
            unsafe_allow_html=True,
        )
        st.write("")
        c1, c2 = st.columns(2)
        if c1.button("Edit", use_container_width=True):
            st.session_state.editing_eid = eid
            st.rerun(scope="fragment")
        if c2.button("Delete", type="primary", use_container_width=True):
            st.session_state.events = [e for e in st.session_state.events if e["id"] != eid]
            st.rerun()
        return

    with st.form(f"edit_{eid}", border=False):
        title = st.text_input("Title", value=ev["title"])
        c1, c2 = st.columns(2)
        new_date = c1.date_input("Date", value=ev["start"].date())
        new_time = c2.time_input("Start", value=ev["start"].time(), step=timedelta(minutes=15))
        c3, c4 = st.columns(2)
        minutes = int((ev["end"] - ev["start"]).total_seconds() // 60)
        duration = c3.number_input("Minutes", min_value=5, max_value=1440, value=max(5, minutes), step=15)
        location = c4.text_input("Place", value=ev.get("location", ""))
        s1, s2 = st.columns(2)
        save = s1.form_submit_button("Save", type="primary", use_container_width=True)
        cancel = s2.form_submit_button("Cancel", use_container_width=True)
    if cancel:
        st.session_state.editing_eid = None
        st.rerun(scope="fragment")
    if save:
        if not title.strip():
            st.warning("Enter a title.")
            return
        start = datetime.combine(new_date, new_time)
        ev.update(title=title.strip(), start=start, end=start + timedelta(minutes=int(duration)),
                  location=location.strip())
        st.session_state.editing_eid = None
        jump_to(new_date)
        st.rerun()


# -----------------------------------------------------------------------------
# Page
# -----------------------------------------------------------------------------
st.session_state["_info_n"] = 0
st.session_state.setdefault("palette", DEFAULT_PALETTE)

tz_options, tz_labels, tz_default = timezone_options()

head_l, head_info, _, head_gear = st.columns([1.45, 0.2, 5.6, 0.55], vertical_alignment="center")
head_l.markdown('<p class="app-title">AI Calendar Organizer</p>', unsafe_allow_html=True)
with head_info:
    info(
        "Speak or type your plans and the AI places them on the calendar, "
        "around your existing events, with travel and buffer time protected. "
        "Click an event to see, edit or delete it.\n\n"
        "Your events are saved in this browser only. To move them to another "
        "device or browser, export with **⬇ .ics** and import with **⬆ .ics**. "
        "The .ics file also opens in Google Calendar and Apple Calendar.\n\n"
        f"**Author:** {AUTHOR}  \n**Advisor:** {ADVISOR}"
    )
with head_gear:
    with st.popover("⚙", use_container_width=True, help="Settings"):
        names = list(PALETTES)
        picked = st.radio("Theme color", names, index=names.index(st.session_state.palette))
        st.markdown(
            '<div class="swatches">'
            + "".join(f'<span style="background:{PALETTES[picked][k]}"></span>'
                      for k in ("coral", "ink", "stone", "card"))
            + "</div>",
            unsafe_allow_html=True,
        )
        if picked != st.session_state.palette:
            st.session_state.palette = picked
        timezone_name = st.selectbox(
            "Timezone",
            tz_options,
            index=tz_default,
            format_func=lambda z: tz_labels[z],
            key="tz_choice",
        )

inject_theme(PALETTES[st.session_state.palette])

try:
    now = datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None, second=0, microsecond=0)
except Exception:
    now = datetime.now().replace(second=0, microsecond=0)

session_defaults(now.date())
if st.session_state.pop("clear_todo", False):
    st.session_state.todo_input = ""
events = ui_events_df()

cal_col, side_col = st.columns([2.7, 1.1], gap="large")

# ----------------------------- Calendar ------------------------------------
with cal_col:
    n_prev, n_today, n_next, n_label, n_view, n_out, n_in = st.columns(
        [0.6, 0.8, 0.6, 2.0, 1.9, 0.8, 0.8], vertical_alignment="center"
    )
    if "pending_view" in st.session_state:
        st.session_state.view_choice = st.session_state.pop("pending_view")
    view = n_view.segmented_control(
        "View", ["Month", "Week", "Year"], default="Month",
        label_visibility="collapsed", key="view_choice",
    ) or "Month"

    def shift(step: int) -> None:
        cur = st.session_state.calendar_cursor
        if view == "Month":
            st.session_state.calendar_cursor = add_months(cur, step)
        elif view == "Week":
            jump_to(st.session_state.selected_date + timedelta(days=7 * step))
        else:
            st.session_state.calendar_cursor = date(cur.year + step, 1, 1)

    if n_prev.button("←", use_container_width=True, help="Previous"):
        shift(-1)
    if n_next.button("→", use_container_width=True, help="Next"):
        shift(1)
    if n_today.button("Today", use_container_width=True):
        jump_to(now.date())

    if view == "Month":
        label = st.session_state.calendar_cursor.strftime("%B %Y")
    elif view == "Week":
        ws = monday_of(st.session_state.selected_date)
        label = f"{ws:%d %b} – {ws + timedelta(days=6):%d %b %Y}"
    else:
        label = str(st.session_state.calendar_cursor.year)
    n_label.markdown(f'<p class="period-label">{esc(label)}</p>', unsafe_allow_html=True)

    with n_out:
        if events.empty:
            st.button("⬇ .ics", disabled=True, use_container_width=True,
                      help="Add events first, then export them.")
        else:
            st.download_button(
                "⬇ .ics",
                data=schedule_to_ics(events, timezone_name=timezone_name,
                                     reminder_minutes=REMINDER_MINUTES).encode("utf-8"),
                file_name="AI_Calendar_Organizer.ics",
                mime="text/calendar; charset=utf-8",
                use_container_width=True,
                help=(
                    "Download all events as an .ics file, with reminders 15 min, 1 hour "
                    "and 1 day before. Google Calendar: Settings → Import & export → "
                    "Import. Apple Calendar: File → Import."
                ),
            )
    with n_in:
        with st.popover("⬆ .ics", use_container_width=True, help="Import events from an .ics file"):
            uploaded = st.file_uploader(
                "Import an .ics file (from this app, Google Calendar or Apple Calendar)",
                type=["ics"], key="ics_upload",
            )
            if uploaded is not None:
                import_ics(uploaded, timezone_name)

    if view == "Month":
        cal_html = render_month(st.session_state.calendar_cursor, st.session_state.selected_date, events, now.date())
    elif view == "Week":
        cal_html = render_week(st.session_state.selected_date, events, now.date())
    else:
        cal_html = render_year(st.session_state.calendar_cursor.year, events, now.date())
    clicked = calendar_view(
        data={"html": cal_html}, key="calendar_view",
        on_event_change=lambda: None, on_day_change=lambda: None,
    )
    if getattr(clicked, "event", None):
        st.session_state.editing_eid = None
        event_dialog(clicked.event)
    elif getattr(clicked, "day", None):
        day_str, _, want_view = clicked.day.partition("|")
        try:
            jump_to(date.fromisoformat(day_str))
        except ValueError:
            pass
        if want_view:
            st.session_state.pending_view = want_view
        st.rerun()

# ----------------------------- Input panel ---------------------------------
with side_col:
    t1, t2, _ = st.columns([2.3, 0.4, 2.6], vertical_alignment="center")
    t1.markdown('<p class="side-label">Tell AI your plans</p>', unsafe_allow_html=True)
    with t2:
        info(
            "Record your voice or type, one plan per line or sentence. The AI reads "
            "the day, time, length, place and priority, then finds a free slot.\n\n"
            "Plans with a set time (\"at 10am\") stay fixed. Others go in the best "
            f"open slot, with {DEFAULT_BUFFER_MIN} minutes of buffer before and after, "
            "and never on top of events already on your calendar."
        )

    audio = st.audio_input("Voice", label_visibility="collapsed")
    if audio is not None:
        audio_bytes = audio.getvalue()
        digest = hashlib.sha256(audio_bytes).hexdigest()
        if digest != st.session_state.last_audio_hash:
            st.session_state.last_audio_hash = digest
            try:
                with st.spinner("Transcribing…"):
                    spoken = transcribe(audio_bytes)
                existing = st.session_state.todo_input.strip()
                st.session_state.todo_input = f"{existing}\n{spoken}" if existing else spoken
            except Exception:
                st.warning("Couldn't transcribe that recording. Please type instead.")

    st.text_area(
        "Type",
        key="todo_input",
        height=140,
        placeholder=PLAN_PLACEHOLDER,
        label_visibility="collapsed",
    )
    if st.button("Add to calendar", type="primary", use_container_width=True,
                 disabled=not st.session_state.todo_input.strip()):
        added = build_ai_schedule(st.session_state.todo_input, now)
        st.session_state.clear_todo = True
        if added:
            st.toast(f"Added {added} event(s).")
        st.rerun()

    unscheduled = st.session_state.get("unscheduled", [])
    if unscheduled:
        names = ", ".join(str(u.get("title", "task")) for u in unscheduled)
        st.warning(f"Couldn't fit: {names}")

    st.markdown('<p class="side-label" style="margin-top:1rem">New entry</p>', unsafe_allow_html=True)
    with st.form("manual_event_form", clear_on_submit=True, border=True):
        title = st.text_input("Title", placeholder="Meeting, class, gym…")
        c1, c2 = st.columns(2)
        event_date = c1.date_input("Date", value=st.session_state.selected_date)
        event_time = c2.time_input("Start", value=time(9, 0))
        c3, c4 = st.columns(2)
        duration = c3.number_input("Minutes", min_value=15, max_value=720, value=60, step=15)
        location = c4.text_input("Place", value="home")
        add_event = st.form_submit_button("+ Add", type="primary", use_container_width=True)
    if add_event:
        if not title.strip():
            st.warning("Enter a title.")
        else:
            start = datetime.combine(event_date, event_time)
            add_events([new_event(title.strip(), start, start + timedelta(minutes=int(duration)),
                                  location.strip() or "home", "manual")])
            st.session_state.unscheduled = []
            jump_to(event_date)
            st.rerun()

    if st.session_state.events:
        with st.popover("Remove an entry", use_container_width=True):
            ordered = sorted(st.session_state.events, key=lambda e: e["start"])
            choice = st.selectbox(
                "Event", ordered, format_func=lambda e: f"{e['start']:%b %d %H:%M} · {e['title']}",
                label_visibility="collapsed",
            )
            r1, r2 = st.columns(2)
            if r1.button("Delete", type="primary", use_container_width=True):
                st.session_state.events = [e for e in st.session_state.events if e["id"] != choice["id"]]
                st.rerun()
            if r2.button("Delete all", use_container_width=True):
                st.session_state.confirm_clear = True
            if st.session_state.get("confirm_clear"):
                st.caption(f"Delete all {len(st.session_state.events)} events? This can't be undone.")
                k1, k2 = st.columns(2)
                if k1.button("Yes, delete all", use_container_width=True):
                    st.session_state.events = []
                    st.session_state.confirm_clear = False
                    st.rerun()
                if k2.button("Cancel", use_container_width=True):
                    st.session_state.confirm_clear = False
                    st.rerun()

# Load saved events on first run; afterwards save every change to the browser.
sync_with_browser()
