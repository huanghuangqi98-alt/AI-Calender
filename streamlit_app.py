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
import re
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

DEFAULT_BUFFER_MIN = 10
REMINDER_MINUTES = [15, 60, 1440]

PALETTES = {
    "Terra": {"ink": "#524646", "stone": "#A8A492", "cream": "#FCF2E5", "card": "#FAEAD6",
              "coral": "#EC5B38", "muted": "#C5BDB0", "muted_fg": "#6E665C"},
    "Black": {"ink": "#111111", "stone": "#CFCFCF", "cream": "#FFFFFF", "card": "#F5F5F5",
              "coral": "#111111", "muted": "#E4E4E4", "muted_fg": "#5C5C5C"},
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

DEFAULT_GROUPS = [
    {"id": "personal", "name": "Personal", "color": "#E4572E"},
    {"id": "work", "name": "Work", "color": "#2C7BB6"},
    {"id": "study", "name": "Study", "color": "#8A5CC9"},
    {"id": "health", "name": "Health", "color": "#2E9E5B"},
]
NEW_GROUP_COLORS = ["#F2A93B", "#D6457A", "#17A2B8", "#6C757D", "#8D6E63", "#3F51B5"]

PLAN_PLACEHOLDER = (
    "Tomorrow 10am meeting at office for 1 hour.\n"
    "Saturday morning gym for 1 hour.\n"
    "Sunday evening write a research paper for 3 hours at library."
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def add_months(d: date, months: int) -> date:
    index = (d.year * 12 + d.month - 1) + months
    year, month0 = divmod(index, 12)
    return date(year, month0 + 1, 1)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def text_on(hex_color: str) -> str:
    """Readable text color (dark or white) for a background color."""
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return "#1d1d1d" if 0.299 * r + 0.587 * g + 0.114 * b > 0.62 else "#ffffff"


def fmt_minutes(minutes: int) -> str:
    h, m = divmod(max(0, int(minutes)), 60)
    return f"{h} h {m} min" if h and m else (f"{h} h" if h else f"{m} min")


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


def timezone_options() -> tuple[list[str], dict[str, str]]:
    auto = detected_timezone()
    options = ([auto] if auto else []) + [z for z in FIXED_ZONES if z != auto]
    labels = {z: utc_label(z) for z in options}
    if auto:
        labels[auto] = f"{labels[auto]} (auto)"
    return options, labels


def current_timezone() -> str:
    chosen = st.session_state.get("tz")
    return chosen or detected_timezone() or "Etc/GMT"


# -----------------------------------------------------------------------------
# State: events, groups and theme, saved in the browser's localStorage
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
        "groups": [dict(g) for g in DEFAULT_GROUPS],
        "restored": False,
        "palette": DEFAULT_PALETTE,
        "tz": None,
        "unscheduled": [],
        "last_audio_hash": None,
        "last_import_hash": None,
        "settings_open": False,
        # New event form
        "ne_title": "",
        "ne_date": today,
        "ne_start": time(9, 0),
        "ne_end": time(10, 0),
        "ne_dur": 60,
        "ne_group": "",
        "ne_location": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def group_by_id(gid: str) -> dict | None:
    return next((g for g in st.session_state.groups if g["id"] == gid), None)


def new_event(title: str, start: datetime, end: datetime, location: str,
              kind: str, material: str | None = None, group: str = "") -> dict:
    return {
        "id": uuid.uuid4().hex[:12],
        "title": title,
        "start": start,
        "end": end,
        "location": location,
        "kind": kind,
        "material": material or MATERIAL_BY_KIND.get(kind, "stone"),
        "group": group,
    }


def serialize_state() -> str:
    ss = st.session_state
    return json.dumps(
        {
            "theme": ss.palette,
            "groups": ss.groups,
            "events": [{**e, "start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in ss.events],
        },
        ensure_ascii=False, sort_keys=True,
    )


def deserialize_state(payload: str) -> tuple[list[dict], str | None, list[dict] | None]:
    try:
        data = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return [], None, None
    if isinstance(data, list):  # saves from before themes were stored
        data = {"events": data}
    if not isinstance(data, dict):
        return [], None, None
    theme = data.get("theme") if data.get("theme") in PALETTES else None

    groups = None
    if isinstance(data.get("groups"), list):
        groups = []
        for g in data["groups"]:
            if isinstance(g, dict) and g.get("id") and _HEX_RE.match(str(g.get("color", ""))):
                groups.append({"id": str(g["id"]), "name": str(g.get("name", "Group")), "color": g["color"]})

    events = []
    rows = data.get("events")
    for r in rows if isinstance(rows, list) else []:
        try:
            events.append({
                "id": str(r.get("id") or uuid.uuid4().hex[:12]),
                "title": str(r["title"]),
                "start": datetime.fromisoformat(r["start"]),
                "end": datetime.fromisoformat(r["end"]),
                "location": str(r.get("location", "")),
                "kind": str(r.get("kind", "manual")),
                "material": str(r.get("material", "stone")),
                "group": str(r.get("group", "")),
            })
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return events, theme, groups


def sync_with_browser() -> None:
    """Load saved data once per session, then write every change back."""
    if not st.session_state.restored:
        result = browser_store(data={"save": None}, key="browser_store_load",
                               on_loaded_change=lambda: None)
        loaded = getattr(result, "loaded", None)
        if loaded is not None:
            events, theme, groups = deserialize_state(loaded)
            st.session_state.events = events + st.session_state.events
            if theme:
                st.session_state.palette = theme
            if groups is not None:
                st.session_state.groups = groups
            st.session_state.restored = True
            st.rerun()
    else:
        browser_store(data={"save": serialize_state()}, key="browser_store_save")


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
    cols = ["start", "end", "title", "location", "block_type", "notes", "material", "id", "color"]
    events = st.session_state.get("events", [])
    if not events:
        return pd.DataFrame(columns=cols)
    rows = []
    for e in events:
        g = group_by_id(e.get("group", ""))
        rows.append({
            "start": pd.Timestamp(e["start"]),
            "end": pd.Timestamp(e["end"]),
            "title": e["title"],
            "location": e["location"],
            "block_type": "manual_event",
            "notes": "",
            "material": e["material"],
            "id": e["id"],
            "color": g["color"] if g else "",
        })
    return pd.DataFrame(rows).sort_values(["start", "end", "title"]).reset_index(drop=True)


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
          --muted-fg: {p['muted_fg']}; --on-coral: {text_on(p['coral'])};
          --cal-h: max(600px, calc(100vh - 190px));
          /* One type scale for the whole app. */
          --fs-xl: 2rem; --fs-l: 1.125rem; --fs-m: .875rem; --fs-s: .75rem;
          /* One size for every box, one corner, one spacing, one line height. */
          --h: 2.5rem; --r: 8px; --gap: .75rem; --lh: 1.5;
          --field: color-mix(in srgb, var(--cream) 88%, white 12%);
        }}
        html, body, [data-testid="stAppViewContainer"], .stApp {{
          background: var(--cream) !important; color: var(--ink) !important;
        }}
        /* Streamlit's own header and ⋮ menu are replaced by the ⚙ button. */
        [data-testid="stHeader"] {{ display: none !important; }}
        .block-container {{ max-width: 1400px; padding-top: 1.6rem; padding-bottom: 1.5rem; }}
        h1, h2, h3, h4, p, label, .stMarkdown {{ color: var(--ink); }}
        .app-title {{ font-size: var(--fs-xl) !important; font-weight: 850; letter-spacing: -.035em; line-height: 1.15 !important;
          margin: 0; display: inline-flex; align-items: center; color: var(--ink); }}
        .period-label {{ text-align:center; text-transform:uppercase; font-weight:800; font-size: var(--fs-l) !important; margin:0; }}
        .side-label {{ font-weight: 800; font-size: var(--fs-l) !important; margin: 0; line-height: 1.3 !important; }}
        .section-label {{ font-weight: 800; margin: .5rem 0 0; line-height: 1.3 !important; }}
        .field-label {{ font-size: var(--fs-m) !important; margin: 0; display:flex; justify-content:space-between; line-height: var(--lh) !important; }}
        /* Hand-made labels sit as close to their box as Streamlit's own labels. */
        [data-testid="stElementContainer"]:has(.field-label, .section-label) {{ margin-bottom: calc(.25rem - var(--gap)); }}
        .field-label .dur {{ color: var(--muted-fg); }}
        .dash {{ text-align:center; margin:0; color: var(--muted-fg); font-weight: 700; }}

        div[data-testid="stButton"] > button,
        div[data-testid="stDownloadButton"] > button,
        div[data-testid="stPopover"] > div > button {{
          border: 1px solid var(--ink) !important; border-radius: var(--r) !important;
          min-height: var(--h) !important; height: var(--h); padding-top: 0 !important; padding-bottom: 0 !important;
          background: var(--card) !important; color: var(--ink) !important;
          box-shadow: none !important; font-weight: 700 !important;
        }}
        div[data-testid="stButton"] > button[kind="primary"],
        div[data-testid="stDownloadButton"] > button[kind="primary"] {{
          background: var(--coral) !important; color: var(--on-coral) !important; border-color: var(--coral) !important;
        }}
        div[data-testid="stButton"] > button[kind="primary"] *,
        div[data-testid="stDownloadButton"] > button[kind="primary"] * {{ color: var(--on-coral) !important; }}
        div[data-testid="stButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {{ border-color: var(--coral) !important; }}
        div[data-baseweb="select"] > div:focus-within, div[data-baseweb="input"]:focus-within,
        div[data-baseweb="textarea"]:focus-within {{ border-color: var(--coral) !important; }}

        /* The plans box grows to fill the space above New event. */
        .st-key-todo_input {{ flex: 1 1 auto; display: flex; flex-direction: column; }}
        .st-key-todo_input div:has(textarea) {{ flex: 1 1 auto; display: flex; flex-direction: column; height: auto !important; }}
        .st-key-todo_input textarea {{ flex: 1 1 auto; height: auto !important; min-height: 110px; max-height: 300px; }}
        .st-key-gear button {{
          border: none !important; background: transparent !important; padding: 0 !important;
          min-height: 0 !important; color: var(--ink) !important;
        }}
        .st-key-gear button, .st-key-gear button * {{ font-size: 1.75rem !important; line-height: 1 !important; }}
        .st-key-gear button:hover {{ color: var(--coral) !important; }}

        div[data-baseweb="input"] > div, div[data-baseweb="select"] > div, textarea, input {{
          background: var(--field) !important;
          border-color: var(--stone) !important; color: var(--ink) !important;
        }}
        [class*="st-key-info_"] [data-testid="stPopoverButton"] {{
          border: none !important; background: transparent !important; padding: 0 .2rem !important;
          min-height: 0 !important; font-size: var(--fs-m) !important; color: var(--muted-fg) !important;
        }}
        [class*="st-key-info_"] [data-testid="stPopoverButton"]:hover {{ color: var(--coral) !important; }}
        [class*="st-key-info_"] [data-testid="stIconMaterial"] {{ display: none; }}
        .st-key-ne_card {{ background: var(--card); border-color: var(--stone) !important; }}

        /* Two columns stretch to the same height; the New event card sits at
           the bottom of the right column so both columns end together. */
        .st-key-body [data-testid="stHorizontalBlock"] {{ align-items: stretch !important; }}
        [data-testid="stLayoutWrapper"]:has(> .st-key-side) {{ flex: 1 1 auto; }}
        .st-key-side {{ flex: 1 1 auto; }}
        [data-testid="stLayoutWrapper"]:has(> .st-key-ne_wrap) {{ margin-top: auto; }}

        /* Streamlit widgets, captions, dialogs and toasts use the body size. */
        :is(.stApp, [role="dialog"]) :is(p, li, label, input, textarea, button, [role="spinbutton"],
          [data-testid="stCaptionContainer"], [data-baseweb="select"] div, [data-testid="stAlertContentWarning"]) {{
          font-size: var(--fs-m);
        }}
        :is(.stApp, [role="dialog"]) [data-testid="stCaptionContainer"] p,
        :is(.stApp, [role="dialog"]) [data-testid="stTooltipContent"] p {{ font-size: var(--fs-s); }}
        [role="dialog"] h2, [role="dialog"] h2 * {{ font-size: var(--fs-l) !important; font-weight: 800 !important; }}
        [data-baseweb="popover"] li, [data-baseweb="popover"] li * {{ font-size: var(--fs-m) !important; }}


        /* ---- Box sizes and spacing ---- */
        [data-testid="stVerticalBlock"] {{ gap: var(--gap) !important; }}
        /* Streamlit pulls each text block up by 1rem to cancel a paragraph margin;
           drop both so every block is spaced by exactly --gap. */
        [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
        [data-testid="stMarkdownContainer"] > :last-child {{ margin-bottom: 0 !important; }}
        [data-testid="stHorizontalBlock"], [data-testid="stHorizontalBlock"] + div {{ column-gap: var(--gap) !important; }}
        :is(.stApp, [role="dialog"]) :is(p, li, label, [data-testid="stMarkdownContainer"]) {{ line-height: var(--lh); }}
        [data-testid="stWidgetLabel"] {{ min-height: 0 !important; margin-bottom: .25rem !important; }}
        [data-testid="stWidgetLabel"] p {{ line-height: var(--lh) !important; }}
        /* Text, date, time and select boxes: same height, corner, border and fill. */
        [data-testid="stTextInputRootElement"], [data-testid="stDateInputField"],
        [data-testid="stTimeInputTimeDisplay"], [data-testid="stSelectbox"] div:has(> input) {{
          min-height: var(--h) !important; border-radius: var(--r) !important;
          border: 1px solid var(--stone) !important; background: var(--field) !important;
        }}
        [data-testid="hidden-dateinput-container"], [data-testid="stTimeInputTimeDisplay"] div {{
          border: none !important; background: transparent !important;
        }}
        [data-testid="stTextArea"] div:has(> textarea) {{ border-radius: var(--r) !important; border: 1px solid var(--stone) !important; }}
        [data-testid="stTextArea"] textarea {{ line-height: var(--lh) !important; padding: .55rem .75rem !important; }}
        /* Voice recorder: one box tall, same frame as the other boxes. */
        [data-testid="stAudioInput"] > div:last-child {{
          height: var(--h) !important; min-height: var(--h) !important; border-radius: var(--r) !important;
          border: 1px solid var(--stone) !important; padding-top: 0 !important; padding-bottom: 0 !important;
          background: var(--field) !important; overflow: hidden;
        }}
        [data-testid="stAudioInput"] > div:last-child div {{ background-color: transparent !important; }}
        /* Month / Week / Year */
        [data-testid="stButtonGroup"] button {{ height: var(--h) !important; min-height: var(--h) !important; }}
        [data-testid="stButtonGroup"] button:first-child {{ border-radius: var(--r) 0 0 var(--r) !important; }}
        [data-testid="stButtonGroup"] button:last-child {{ border-radius: 0 var(--r) var(--r) 0 !important; }}
        [data-testid="stColorPickerBlock"] {{ width: var(--h) !important; height: var(--h) !important; border-radius: var(--r) !important; }}
        [data-testid="stAlert"] > div {{ border-radius: var(--r) !important; }}
        .st-key-ne_card, [data-testid="stPopoverBody"] {{ border-radius: var(--r) !important; }}
        .st-key-side_head {{ height: var(--h); align-items: center !important; }}
        .st-key-side_head > div {{ display: flex; align-items: center; }}

        /* Calendar */
        .month-grid {{ display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:1px; height: var(--cal-h);
          background:var(--stone); border:1px solid var(--stone); border-radius:var(--r); overflow:hidden; }}
        .weekday {{ background:var(--cream); padding:.6rem .3rem; text-align:center;
          font-size: var(--fs-s);
          text-transform:uppercase; letter-spacing:.11em; color:var(--muted-fg); }}
        .day-cell {{ min-height:0; background:var(--card); padding:.45rem; overflow:hidden; }}
        .day-cell.outside {{ background:color-mix(in srgb, var(--muted) 45%, var(--cream) 55%); opacity:.68; }}
        .day-cell.selected {{ box-shadow: inset 0 -5px 0 var(--coral); }}
        .day-number {{ display:inline-block; font-size: var(--fs-s); font-weight:750; margin-bottom:.35rem; }}
        .day-number.today {{ background:var(--ink); color:var(--cream); padding:.12rem .34rem; border-radius:3px; }}
        .event-chip {{ display:block; width:100%; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
          border-radius:3px; padding:.22rem .34rem; margin-bottom:.22rem; font-size: var(--fs-s); font-weight:720; }}
        .chip-coral {{ background:var(--coral); color:var(--on-coral); }}
        .chip-stone {{ background:var(--stone); color:var(--ink); }}
        .chip-ink {{ background:var(--ink); color:var(--cream); }}
        .chip-soft {{ background:color-mix(in srgb, var(--coral) 22%, var(--cream) 78%); color:var(--ink); }}
        .more-chip {{ font-size: var(--fs-s); color:var(--muted-fg); }}

        .week-grid {{ display:grid; grid-template-columns:repeat(7,minmax(120px,1fr)); gap:1px; min-height: var(--cal-h);
          background:var(--stone); border:1px solid var(--stone); border-radius:var(--r); overflow-x:auto; }}
        .week-day {{ background:var(--card); padding:.6rem; }}
        .week-day.selected {{ box-shadow: inset 0 5px 0 var(--coral); }}
        .week-head {{ border-bottom:1px solid var(--stone); padding-bottom:.45rem; margin-bottom:.55rem; }}
        .week-name {{ font-size: var(--fs-s); text-transform:uppercase; color:var(--muted-fg); }}
        .week-date {{ font-size: var(--fs-l); font-weight:800; }}
        .week-date.today {{ color: var(--coral); }}
        .week-event {{ border-left:4px solid var(--coral); background:var(--cream); padding:.45rem .5rem; margin-bottom:.5rem; border-radius:3px; }}
        .week-time {{ font-size: var(--fs-s); color:var(--muted-fg); }}
        .week-title {{ font-size: var(--fs-s); font-weight:750; line-height:1.25; }}
        .week-loc {{ font-size: var(--fs-s); color:var(--muted-fg); }}

        .year-grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:var(--gap); min-height: var(--cal-h); }}
        .mini-month {{ background:var(--card); border:1px solid var(--stone); border-radius:var(--r); padding:.75rem; }}
        .mini-title {{ font-weight:800; text-transform:uppercase; font-size: var(--fs-s); margin-bottom:.45rem; }}
        .mini-grid {{ display:grid; grid-template-columns:repeat(7,1fr); gap:2px; text-align:center; }}
        .mini-day {{ font-size: var(--fs-s); padding:2px; border-radius:2px; }}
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

        .swatches {{ display:flex; gap:4px; margin:0; }}
        .swatches span {{ width:22px; height:22px; border-radius:4px; border:1px solid rgba(0,0,0,.15); }}
        .detail-title {{ font-size: var(--fs-l) !important; font-weight:850; margin:0 0 .25rem; line-height:1.3 !important; }}
        .detail-row {{ margin:0 0 .25rem; }}
        .detail-tag {{ display:inline-flex; align-items:center; gap:.35rem; font-size: var(--fs-s); padding:.1rem .45rem;
          border-radius:var(--r); background:var(--card); border:1px solid var(--stone); margin:.25rem .25rem 0 0; line-height:var(--lh); }}
        .dot {{ width:10px; height:10px; border-radius:50%; display:inline-block; }}

        @media (max-width: 900px) {{
          :root {{ --cal-h: 520px; }}
          .event-chip {{ font-size: var(--fs-s); }}
          .year-grid {{ grid-template-columns:repeat(2,1fr); }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# -----------------------------------------------------------------------------
# Calendar renderers. Clickable parts carry data attributes that the calendar
# component turns into events for Python:
#   data-eid  -> open that event's details
#   data-day  -> select that day (data-view optionally switches the view)
# -----------------------------------------------------------------------------
def events_on_day(events: pd.DataFrame, d: date) -> pd.DataFrame:
    if events.empty:
        return events
    return events.loc[events["start"].dt.date == d].sort_values("start")


CHIP_CLASS = {"coral": "chip-coral", "stone": "chip-stone", "ink": "chip-ink", "soft": "chip-soft"}


def _event_attrs(row) -> str:
    return f'data-eid="{esc(row["id"])}" role="button" tabindex="0"'


def _chip_style(row) -> tuple[str, str]:
    color = str(row.get("color") or "")
    if _HEX_RE.match(color):
        return "event-chip", f' style="background:{color};color:{text_on(color)}"'
    return f'event-chip {CHIP_CLASS.get(str(row.get("material")), "chip-stone")}', ""


def render_month(cursor: date, selected: date, events: pd.DataFrame, today: date) -> str:
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(cursor.year, cursor.month)
    parts = [f'<div class="month-grid" style="grid-template-rows:auto repeat({len(weeks)},minmax(0,1fr))">']
    for name in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]:
        parts.append(f'<div class="weekday">{name}</div>')
    for d in (d for week in weeks for d in week):
        classes = ["day-cell"]
        if d.month != cursor.month:
            classes.append("outside")
        if d == selected:
            classes.append("selected")
        ncls = "day-number today" if d == today else "day-number"
        parts.append(f'<div class="{" ".join(classes)}" data-day="{d.isoformat()}"><span class="{ncls}">{d.day}</span>')
        de = events_on_day(events, d)
        for _, row in de.head(3).iterrows():
            cls, style = _chip_style(row)
            t = pd.Timestamp(row["start"]).strftime("%H:%M")
            parts.append(
                f'<span class="{cls}"{style} {_event_attrs(row)} title="{esc(row["title"])}">'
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
            color = str(row.get("color") or "")
            style = f' style="border-left-color:{color}"' if _HEX_RE.match(color) else ""
            parts.append(
                f'<div class="week-event"{style} {_event_attrs(row)}>'
                f'<div class="week-time">{pd.Timestamp(row["start"]):%H:%M}–{pd.Timestamp(row["end"]):%H:%M}</div>'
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


# -----------------------------------------------------------------------------
# Actions
# -----------------------------------------------------------------------------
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
    st.session_state.pending_ne_date = d  # applied before the New event form is drawn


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


# -----------------------------------------------------------------------------
# Shared form pieces: one start–end time control, and the group picker
# -----------------------------------------------------------------------------
_BASE_DAY = date(2000, 1, 1)


def _shift(t: time, minutes: int) -> time:
    out = datetime.combine(_BASE_DAY, t) + timedelta(minutes=minutes)
    return out.time() if out.date() == _BASE_DAY else time(23, 59)


def _minutes_between(a: time, b: time) -> int:
    return int((datetime.combine(_BASE_DAY, b) - datetime.combine(_BASE_DAY, a)).total_seconds() // 60)


def _start_changed(prefix: str) -> None:
    """Moving the start keeps the length: the end moves with it."""
    ss = st.session_state
    start = ss[f"{prefix}_start"] or time(9, 0)
    ss[f"{prefix}_start"] = start
    ss[f"{prefix}_end"] = _shift(start, ss[f"{prefix}_dur"])
    ss[f"{prefix}_dur"] = _minutes_between(start, ss[f"{prefix}_end"])


def _end_changed(prefix: str) -> None:
    """Moving the end changes the length; it can't go before the start."""
    ss = st.session_state
    start = ss[f"{prefix}_start"]
    end = ss[f"{prefix}_end"] or _shift(start, ss[f"{prefix}_dur"])
    if _minutes_between(start, end) <= 0:
        end = _shift(start, 15)
    ss[f"{prefix}_end"] = end
    ss[f"{prefix}_dur"] = _minutes_between(start, end)


def time_range(prefix: str) -> None:
    dur = st.session_state[f"{prefix}_dur"]
    st.markdown(
        f'<p class="field-label"><span>Time</span><span class="dur">{fmt_minutes(dur)}</span></p>',
        unsafe_allow_html=True,
    )
    # Re-assigning makes Streamlit send the stored times to the browser on
    # every run, so the fields always show them (not a fresh widget default).
    for k in (f"{prefix}_start", f"{prefix}_end"):
        st.session_state[k] = st.session_state[k]
    c1, c2, c3 = st.columns([1, 0.12, 1], vertical_alignment="center", gap="small")
    # value=None: the shown time comes from session state, never from "now".
    c1.time_input("Start", value=None, key=f"{prefix}_start", on_change=_start_changed, args=(prefix,),
                  label_visibility="collapsed")
    c2.markdown('<p class="dash">–</p>', unsafe_allow_html=True)
    c3.time_input("End", value=None, key=f"{prefix}_end", on_change=_end_changed, args=(prefix,),
                  label_visibility="collapsed")


def group_select(label: str, key: str) -> None:
    ids = [""] + [g["id"] for g in st.session_state.groups]
    if st.session_state.get(key) not in ids:
        st.session_state[key] = ""
    st.selectbox(label, ids, key=key,
                 format_func=lambda gid: group_by_id(gid)["name"] if group_by_id(gid) else "No group")


# -----------------------------------------------------------------------------
# Dialogs
# -----------------------------------------------------------------------------
KIND_LABELS = {"ai": "Planned by AI", "manual": "Added by hand", "imported": "Imported from .ics"}


@st.dialog("Event")
def event_dialog(eid: str) -> None:
    ss = st.session_state
    ev = next((e for e in ss.events if e["id"] == eid), None)
    if ev is None:
        st.write("This event no longer exists.")
        return

    if ss.get("editing_eid") != eid:
        minutes = int((ev["end"] - ev["start"]).total_seconds() // 60)
        g = group_by_id(ev.get("group", ""))
        group_tag = (
            f'<span class="detail-tag"><span class="dot" style="background:{g["color"]}"></span>{esc(g["name"])}</span>'
            if g else ""
        )
        st.markdown(
            f'<p class="detail-title">{esc(ev["title"])}</p>'
            f'<p class="detail-row">📅 {ev["start"]:%A, %d %B %Y}</p>'
            f'<p class="detail-row">🕒 {ev["start"]:%H:%M} – {ev["end"]:%H:%M} · {fmt_minutes(minutes)}</p>'
            + (f'<p class="detail-row">📍 {esc(ev["location"])}</p>' if ev.get("location") else "")
            + group_tag
            + f'<span class="detail-tag">{esc(KIND_LABELS.get(ev.get("kind"), "Event"))}</span>',
            unsafe_allow_html=True,
        )
        c1, c2 = st.columns(2)
        if c1.button("Edit", use_container_width=True):
            ss.editing_eid = eid
            ss.ed_title = ev["title"]
            ss.ed_date = ev["start"].date()
            ss.ed_start = ev["start"].time()
            ss.ed_end = ev["end"].time() if ev["end"].date() == ev["start"].date() else time(23, 59)
            ss.ed_dur = max(1, _minutes_between(ss.ed_start, ss.ed_end))
            ss.ed_group = ev.get("group", "")
            ss.ed_location = ev.get("location", "")
            st.rerun(scope="fragment")
        if c2.button("Delete", type="primary", use_container_width=True):
            ss.events = [e for e in ss.events if e["id"] != eid]
            st.rerun()
        return

    st.text_input("Title", key="ed_title")
    st.date_input("Date", key="ed_date")
    time_range("ed")
    c1, c2 = st.columns(2)
    with c1:
        group_select("Group", "ed_group")
    c2.text_input("Location", key="ed_location")
    s1, s2 = st.columns(2)
    if s2.button("Cancel", use_container_width=True):
        ss.editing_eid = None
        st.rerun(scope="fragment")
    if s1.button("Save", type="primary", use_container_width=True):
        if not ss.ed_title.strip():
            st.warning("Enter a title.")
            return
        start = datetime.combine(ss.ed_date, ss.ed_start)
        ev.update(title=ss.ed_title.strip(), start=start, end=start + timedelta(minutes=ss.ed_dur),
                  location=ss.ed_location.strip(), group=ss.ed_group)
        ss.editing_eid = None
        jump_to(ss.ed_date)
        st.rerun()


def _close_settings() -> None:
    st.session_state.settings_open = False
    st.session_state.confirm_clear = False


def _group_changed(gid: str, field: str) -> None:
    g = group_by_id(gid)
    value = st.session_state.get(f"g_{field}_{gid}")
    if g is not None and value:
        g[field] = value.strip() if field == "name" else value
        st.session_state.redraw = True


@st.dialog("Settings", on_dismiss=_close_settings)
def settings_dialog(tz_options: list[str], tz_labels: dict[str, str]) -> None:
    ss = st.session_state

    names = list(PALETTES)
    st.markdown('<p class="section-label">Theme color</p>', unsafe_allow_html=True)
    picked = st.radio("Theme color", names, index=names.index(ss.palette), horizontal=True,
                      label_visibility="collapsed")
    st.markdown(
        '<div class="swatches">'
        + "".join(f'<span style="background:{PALETTES[picked][k]}"></span>' for k in ("coral", "ink", "stone", "card"))
        + "</div>",
        unsafe_allow_html=True,
    )
    if picked != ss.palette:
        ss.palette = picked
        st.rerun()

    current = current_timezone()
    options = tz_options if current in tz_options else [current] + tz_options
    st.markdown('<p class="section-label">Timezone</p>', unsafe_allow_html=True)
    chosen = st.selectbox("Timezone", options, index=options.index(current), label_visibility="collapsed",
                          format_func=lambda z: tz_labels.get(z, utc_label(z)))
    if chosen != current:
        ss.tz = chosen
        st.rerun()

    st.markdown('<p class="section-label">Groups</p>', unsafe_allow_html=True)
    st.caption("Give events a group to color them on the calendar.")
    for g in list(ss.groups):
        c1, c2, c3 = st.columns([0.6, 4, 0.6], vertical_alignment="center")
        c1.color_picker("Color", value=g["color"], key=f"g_color_{g['id']}", label_visibility="collapsed",
                        on_change=_group_changed, args=(g["id"], "color"))
        c2.text_input("Name", value=g["name"], key=f"g_name_{g['id']}", label_visibility="collapsed",
                      on_change=_group_changed, args=(g["id"], "name"))
        if c3.button(":material/delete:", key=f"g_del_{g['id']}", help=f"Delete {g['name']}"):
            ss.groups = [x for x in ss.groups if x["id"] != g["id"]]
            for e in ss.events:
                if e.get("group") == g["id"]:
                    e["group"] = ""
            st.rerun()
    if st.button("+ Add group", use_container_width=True):
        used = {g["color"] for g in ss.groups}
        color = next((c for c in NEW_GROUP_COLORS if c not in used), NEW_GROUP_COLORS[0])
        ss.groups.append({"id": uuid.uuid4().hex[:8], "name": f"Group {len(ss.groups) + 1}", "color": color})
        st.rerun()
    if ss.pop("redraw", False):
        st.rerun()

    st.markdown('<p class="section-label">Data</p>', unsafe_allow_html=True)
    st.caption("Events are saved in this browser. Use ⬇ .ics and ⬆ .ics to move them to another device.")
    if ss.events:
        if not ss.get("confirm_clear"):
            n = len(ss.events)
            if st.button("Delete 1 event" if n == 1 else f"Delete all {n} events", use_container_width=True):
                ss.confirm_clear = True
                st.rerun(scope="fragment")
        else:
            st.warning(f"Delete all {len(ss.events)} events? This can't be undone.")
            k1, k2 = st.columns(2)
            if k1.button("Yes, delete all", type="primary", use_container_width=True):
                ss.events = []
                ss.confirm_clear = False
                st.rerun()
            if k2.button("Cancel", use_container_width=True):
                ss.confirm_clear = False
                st.rerun(scope="fragment")

    if st.button("Done", type="primary", use_container_width=True):
        _close_settings()
        st.rerun()


# -----------------------------------------------------------------------------
# Page
# -----------------------------------------------------------------------------
st.session_state["_info_n"] = 0
st.session_state.setdefault("palette", DEFAULT_PALETTE)
timezone_name = current_timezone()
try:
    now = datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None, second=0, microsecond=0)
except Exception:
    now = datetime.now().replace(second=0, microsecond=0)
session_defaults(now.date())
inject_theme(PALETTES[st.session_state.palette])

if st.session_state.pop("clear_todo", False):
    st.session_state.todo_input = ""
events = ui_events_df()

# ----------------------------- Header ---------------------------------------
head_l, head_gear = st.columns([12, 0.4], vertical_alignment="center")
with head_l, st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.markdown('<div class="app-title">AI Calendar Organizer</div>', unsafe_allow_html=True)
    info(
        "Speak or type your plans and the AI places them on the calendar, "
        "around your existing events, with travel and buffer time protected. "
        "Click an event to see, edit or delete it.\n\n"
        "Your events are saved in this browser only. To move them to another "
        "device or browser, export with **⬇ .ics** and import with **⬆ .ics**. "
        "The .ics file also opens in Google Calendar and Apple Calendar.\n\n"
        f"**Author:** {AUTHOR}  \n**Advisor:** {ADVISOR}"
    )
if head_gear.button(":material/settings:", key="gear", help="Settings"):
    st.session_state.settings_open = True
if st.session_state.settings_open:
    settings_dialog(*timezone_options())

# ----------------------------- Body -----------------------------------------
with st.container(key="body"):
    cal_col, side_col = st.columns([2.7, 1.1], gap="large")

# Calendar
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

# Input panel
with side_col, st.container(key="side"):
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="side_head"):
        st.markdown('<p class="side-label">Tell AI your plans</p>', unsafe_allow_html=True)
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

    st.text_area("Type", key="todo_input", height=110, placeholder=PLAN_PLACEHOLDER,
                 label_visibility="collapsed")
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

    # New event — pinned to the bottom so it lines up with the calendar.
    if "pending_ne_date" in st.session_state:
        st.session_state.ne_date = st.session_state.pop("pending_ne_date")
    if st.session_state.pop("ne_reset", False):
        st.session_state.ne_title = ""
    for k in ("ne_title", "ne_date", "ne_group", "ne_location"):
        st.session_state[k] = st.session_state[k]  # see time_range()
    with st.container(key="ne_wrap"):
        st.markdown('<p class="side-label">New event</p>', unsafe_allow_html=True)
        with st.container(border=True, key="ne_card"):
            st.text_input("Title", key="ne_title", placeholder="Event title")
            st.date_input("Date", key="ne_date")
            time_range("ne")
            g1, g2 = st.columns(2)
            with g1:
                group_select("Group", "ne_group")
            g2.text_input("Location", key="ne_location", placeholder="Optional")
            if st.button("+ Add", type="primary", use_container_width=True, key="ne_add"):
                ss = st.session_state
                if not ss.ne_title.strip():
                    st.warning("Enter a title.")
                else:
                    start = datetime.combine(ss.ne_date, ss.ne_start)
                    add_events([new_event(ss.ne_title.strip(), start, start + timedelta(minutes=ss.ne_dur),
                                          ss.ne_location.strip(), "manual", group=ss.ne_group)])
                    ss.unscheduled = []
                    ss.ne_reset = True
                    jump_to(ss.ne_date)
                    st.rerun()

# Load saved data on first run; afterwards save every change to the browser.
sync_with_browser()
