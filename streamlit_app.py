"""AI Calendar Organizer — Streamlit UI migrated from the attached warm Terra calendar design.

Author: Qi Huang
Advisor: Dr. Qingyang Xiao
"""
from __future__ import annotations

import calendar
import html
import io
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from calendar_export import merge_calendar_events

from ai_calendar_core import (
    CalendarEvent,
    blocks_to_dataframe,
    build_reminders,
    make_research_packet,
    optimize_calendar,
    parse_spoken_todo,
    schedule_to_ics,
    search_semantic_scholar,
    task_to_dict,
)


# -----------------------------------------------------------------------------
# App metadata
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="AI Calendar Organizer",
    page_icon="📅",
    layout="wide",
    initial_sidebar_state="expanded",
)

AUTHOR = "Qi Huang"
ADVISOR = "Dr. Qingyang Xiao"
GITHUB_URL = "https://github.com/qxiao2ub/AI-Calendar-Organizer"
APP_URL = "https://ai-calendar-organizer.streamlit.app/"

PALETTES = {
    "Terra": {
        "ink": "#524646",
        "stone": "#A8A492",
        "cream": "#FCF2E5",
        "card": "#FAEAD6",
        "coral": "#EC5B38",
        "muted": "#C5BDB0",
        "muted_fg": "#6E665C",
    },
    "Sage": {
        "ink": "#405247",
        "stone": "#C7D3C0",
        "cream": "#F7F4ED",
        "card": "#EDF0E6",
        "coral": "#A47C3B",
        "muted": "#D8DED2",
        "muted_fg": "#647066",
    },
    "Moss": {
        "ink": "#40513F",
        "stone": "#DCCFC0",
        "cream": "#FDF6ED",
        "card": "#F0E5D7",
        "coral": "#778873",
        "muted": "#E4D8C9",
        "muted_fg": "#756D63",
    },
    "Ember": {
        "ink": "#512D33",
        "stone": "#FFE5BF",
        "cream": "#FFFDFC",
        "card": "#FFF2DB",
        "coral": "#F62440",
        "muted": "#FFE8E0",
        "muted_fg": "#785B5E",
    },
}

SAMPLE = """Today attend calculus class at 9:00 AM at school for 1 hour.
Today finish physics homework for 90 minutes at home, important.
Tomorrow after 5pm buy groceries at grocery store for 45 minutes.
This Saturday morning gym workout at gym for 1 hour.
This Sunday evening write a research paper about Counter-Strike Global Offensive esports for 3 hours at library.
Next week prepare a presentation about AI calendar apps for 2 hours at home."""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def add_months(d: date, months: int) -> date:
    index = (d.year * 12 + d.month - 1) + months
    year, month0 = divmod(index, 12)
    return date(year, month0 + 1, 1)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def session_defaults(today: date) -> None:
    defaults = {
        "todo_input": SAMPLE,
        "calendar_cursor": date(today.year, today.month, 1),
        "selected_date": today,
        "selected_day_picker": today,
        "manual_events": [],
        "schedule_df": pd.DataFrame(),
        "tasks_df": pd.DataFrame(),
        "reminders_df": pd.DataFrame(),
        "unscheduled": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def inject_theme(p: dict[str, str]) -> None:
    st.markdown(
        f"""
        <style>
        :root {{
          --ink: {p['ink']};
          --stone: {p['stone']};
          --cream: {p['cream']};
          --card: {p['card']};
          --coral: {p['coral']};
          --muted: {p['muted']};
          --muted-fg: {p['muted_fg']};
        }}

        html, body, [data-testid="stAppViewContainer"], .stApp {{
          background: var(--cream) !important;
          color: var(--ink) !important;
        }}
        [data-testid="stHeader"] {{ background: rgba(0,0,0,0) !important; }}
        [data-testid="stSidebar"] {{
          background: color-mix(in srgb, var(--card) 78%, white 22%) !important;
          border-right: 1px solid var(--stone);
        }}
        [data-testid="stSidebar"] * {{ color: var(--ink); }}
        .block-container {{ max-width: 1500px; padding-top: 2rem; padding-bottom: 3rem; }}

        h1, h2, h3, h4, p, label, .stMarkdown {{ color: var(--ink); }}
        h1, h2, h3 {{ letter-spacing: -0.025em; }}

        .terra-hero {{
          border-bottom: 2px solid var(--ink);
          padding: .25rem .1rem 1.2rem .1rem;
          margin-bottom: 1rem;
        }}
        .terra-kicker {{
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          letter-spacing: .16em;
          text-transform: uppercase;
          font-size: .72rem;
          font-weight: 800;
          color: var(--coral);
        }}
        .terra-title {{
          margin: .15rem 0 .2rem 0;
          font-size: clamp(2rem, 5vw, 4.4rem);
          line-height: .95;
          font-weight: 850;
          letter-spacing: -.055em;
          text-transform: uppercase;
          color: var(--ink);
        }}
        .terra-subtitle {{
          font-size: 1.02rem;
          color: var(--muted-fg);
          max-width: 900px;
        }}
        .credit-line {{
          margin-top: .8rem;
          display: flex;
          flex-wrap: wrap;
          gap: .65rem;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: .76rem;
          text-transform: uppercase;
        }}
        .credit-pill {{
          border: 1px solid var(--stone);
          background: var(--card);
          padding: .35rem .55rem;
          border-radius: 4px;
        }}

        .material-card {{
          background: var(--card);
          border: 1px solid var(--stone);
          border-radius: 7px;
          padding: 1rem;
        }}
        .ink-card {{ background: var(--ink); color: var(--cream); border-radius: 6px; padding: .8rem 1rem; }}
        .ink-card * {{ color: var(--cream) !important; }}
        .rule-label {{
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          letter-spacing: .11em;
          text-transform: uppercase;
          font-size: .67rem;
          font-weight: 700;
          color: var(--muted-fg);
        }}

        div[data-testid="stButton"] > button,
        div[data-testid="stDownloadButton"] > button {{
          border: 1.5px solid var(--ink) !important;
          border-radius: 5px !important;
          background: var(--card) !important;
          color: var(--ink) !important;
          box-shadow: none !important;
          font-weight: 700 !important;
        }}
        div[data-testid="stButton"] > button[kind="primary"],
        div[data-testid="stDownloadButton"] > button[kind="primary"] {{
          background: var(--coral) !important;
          color: var(--cream) !important;
          border-color: var(--coral) !important;
        }}
        div[data-testid="stButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {{
          border-color: var(--coral) !important;
          color: var(--coral) !important;
        }}
        div[data-testid="stButton"] > button[kind="primary"]:hover {{ color: white !important; }}

        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div,
        textarea,
        input {{
          background: color-mix(in srgb, var(--cream) 88%, white 12%) !important;
          border-color: var(--stone) !important;
          color: var(--ink) !important;
        }}
        div[data-testid="stMetric"] {{
          background: var(--card);
          border: 1px solid var(--stone);
          border-radius: 6px;
          padding: .8rem 1rem;
        }}
        [data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap: .25rem; border-bottom: 1px solid var(--stone); }}
        [data-testid="stTabs"] button {{ color: var(--ink) !important; font-weight: 700; }}

        /* Calendar */
        .month-grid {{
          display: grid;
          grid-template-columns: repeat(7, minmax(0,1fr));
          gap: 1px;
          background: var(--stone);
          border: 1px solid var(--stone);
          border-radius: 6px;
          overflow: hidden;
        }}
        .weekday {{
          background: var(--cream);
          padding: .75rem .3rem;
          text-align: center;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: .65rem;
          text-transform: uppercase;
          letter-spacing: .11em;
          color: var(--muted-fg);
        }}
        .day-cell {{
          min-height: 118px;
          background: var(--card);
          padding: .48rem;
          overflow: hidden;
        }}
        .day-cell.outside {{ background: color-mix(in srgb, var(--muted) 45%, var(--cream) 55%); opacity: .68; }}
        .day-cell.selected {{ box-shadow: inset 0 -5px 0 var(--coral); }}
        .day-number {{
          display: inline-block;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: .78rem;
          font-weight: 750;
          margin-bottom: .35rem;
        }}
        .day-number.today {{ background: var(--ink); color: var(--cream); padding: .12rem .34rem; border-radius: 3px; }}
        .event-chip {{
          display: block;
          width: 100%;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
          border-radius: 3px;
          padding: .22rem .34rem;
          margin-bottom: .22rem;
          font-size: .67rem;
          font-weight: 720;
        }}
        .chip-coral {{ background: var(--coral); color: var(--cream); }}
        .chip-stone {{ background: var(--stone); color: var(--ink); }}
        .chip-ink {{ background: var(--ink); color: var(--cream); }}
        .chip-soft {{ background: color-mix(in srgb, var(--coral) 22%, var(--cream) 78%); color: var(--ink); }}
        .more-chip {{ font-size: .62rem; color: var(--muted-fg); font-family: ui-monospace, monospace; }}

        .week-grid {{
          display: grid;
          grid-template-columns: repeat(7, minmax(145px,1fr));
          gap: 1px;
          background: var(--stone);
          border: 1px solid var(--stone);
          border-radius: 6px;
          overflow-x: auto;
        }}
        .week-day {{ min-height: 350px; background: var(--card); padding: .65rem; }}
        .week-day.selected {{ box-shadow: inset 0 5px 0 var(--coral); }}
        .week-head {{ border-bottom: 1px solid var(--stone); padding-bottom: .45rem; margin-bottom: .55rem; }}
        .week-name {{ font-family: ui-monospace, monospace; font-size: .62rem; text-transform: uppercase; color: var(--muted-fg); }}
        .week-date {{ font-size: 1.25rem; font-weight: 800; }}
        .week-event {{ border-left: 4px solid var(--coral); background: var(--cream); padding: .48rem .5rem; margin-bottom: .5rem; border-radius: 3px; }}
        .week-time {{ font-family: ui-monospace, monospace; font-size: .62rem; color: var(--muted-fg); }}
        .week-title {{ font-size: .76rem; font-weight: 750; line-height: 1.25; }}
        .week-loc {{ font-size: .65rem; color: var(--muted-fg); }}

        .year-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: .8rem; }}
        .mini-month {{ background: var(--card); border: 1px solid var(--stone); border-radius: 5px; padding: .7rem; }}
        .mini-title {{ font-family: ui-monospace, monospace; font-weight: 800; text-transform: uppercase; font-size: .68rem; margin-bottom: .45rem; }}
        .mini-grid {{ display: grid; grid-template-columns: repeat(7,1fr); gap: 2px; text-align:center; }}
        .mini-day {{ font-size: .58rem; padding: 2px; border-radius: 2px; }}
        .mini-day.has {{ background: color-mix(in srgb, var(--coral) 28%, var(--cream) 72%); font-weight: 800; }}
        .mini-day.today {{ background: var(--ink); color: var(--cream); }}
        .mini-day.out {{ opacity: .25; }}

        .agenda-item {{ display:flex; gap:.65rem; padding:.58rem 0; border-bottom:1px solid var(--stone); align-items:flex-start; }}
        .agenda-dot {{ width:10px; height:10px; border-radius:50%; background:var(--coral); margin-top:.32rem; flex:0 0 auto; }}
        .agenda-title {{ font-weight:750; font-size:.86rem; }}
        .agenda-meta {{ font-family: ui-monospace, monospace; font-size:.66rem; color:var(--muted-fg); }}
        .empty-state {{ padding: 1.2rem; border: 1px dashed var(--stone); color: var(--muted-fg); background: var(--cream); border-radius: 5px; }}

        .pipeline {{ display:grid; grid-template-columns:repeat(5,1fr); gap:.55rem; margin:.6rem 0 1.2rem; }}
        .pipe-step {{ background:var(--card); border:1px solid var(--stone); padding:.7rem; border-radius:5px; min-height:115px; }}
        .pipe-num {{ font-family:ui-monospace,monospace; color:var(--coral); font-weight:900; font-size:.75rem; }}
        .pipe-title {{ font-weight:820; text-transform:uppercase; font-size:.73rem; margin:.15rem 0 .35rem; }}
        .pipe-text {{ font-size:.68rem; color:var(--muted-fg); line-height:1.4; }}

        .footer-credit {{ border-top:2px solid var(--ink); margin-top:2rem; padding-top:.9rem; font-family:ui-monospace,monospace; font-size:.72rem; color:var(--muted-fg); }}

        @media (max-width: 900px) {{
          .day-cell {{ min-height: 90px; padding:.3rem; }}
          .event-chip {{ font-size:.56rem; }}
          .year-grid {{ grid-template-columns: repeat(2,1fr); }}
          .pipeline {{ grid-template-columns:1fr; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def normalized_schedule_df() -> pd.DataFrame:
    df = st.session_state.get("schedule_df", pd.DataFrame())
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    out["start"] = pd.to_datetime(out["start"])
    out["end"] = pd.to_datetime(out["end"])
    return out


def manual_events_as_df() -> pd.DataFrame:
    events = st.session_state.get("manual_events", [])
    if not events:
        return pd.DataFrame()
    rows = []
    for e in events:
        rows.append(
            {
                "start": pd.Timestamp(e["start"]),
                "end": pd.Timestamp(e["end"]),
                "title": e["title"],
                "location": e["location"],
                "block_type": "manual_event",
                "needs_ai_prep": False,
                "prep_topic": "",
                "notes": "manual calendar entry",
                "task_id": e["id"],
                "material": e.get("material", "ink"),
            }
        )
    return pd.DataFrame(rows)


def ui_events_df() -> pd.DataFrame:
    """Calendar display and ICS export share exactly the same event list.

    Manual appointments use their actual start/end rather than the wider
    pre/post-buffer block stored internally by the scheduling optimizer.
    """
    return merge_calendar_events(normalized_schedule_df(), manual_events_as_df())


def ics_data_for_events(
    events: pd.DataFrame, timezone_name: str, reminders: list[int]
) -> bytes:
    """Create an importable .ics byte stream using current user settings."""
    return schedule_to_ics(
        events,
        timezone_name=timezone_name,
        reminder_minutes=reminders,
    ).encode("utf-8")


def render_ics_download(
    events: pd.DataFrame,
    timezone_name: str,
    reminders: list[int],
    key: str,
    label: str = "Generate & download .ics",
) -> None:
    """Single-click calendar export, regenerated on every relevant app rerun."""
    if events.empty:
        st.info("Add a calendar block or build an AI schedule first.")
        return
    try:
        ics_bytes = ics_data_for_events(events, timezone_name, reminders)
    except (ValueError, KeyError, TypeError) as exc:
        st.error(f"Calendar export needs attention: {exc}")
        return
    st.download_button(
        label,
        data=ics_bytes,
        file_name="AI_Calendar_Organizer.ics",
        mime="text/calendar; charset=utf-8",
        key=key,
        type="primary",
        use_container_width=True,
        help="Download a standard .ics file to import into Google Calendar or Apple Calendar.",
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


def render_month(cursor: date, selected: date, events: pd.DataFrame, today: date) -> None:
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
        parts.append(f'<div class="{" ".join(classes)}"><span class="{ncls}">{d.day}</span>')
        de = events_on_day(events, d)
        for _, row in de.head(3).iterrows():
            t = pd.Timestamp(row["start"]).strftime("%H:%M")
            cls = chip_class(row.get("material", "stone"))
            parts.append(f'<span class="event-chip {cls}" title="{esc(row["title"])}">{t} · {esc(row["title"])}</span>')
        if len(de) > 3:
            parts.append(f'<span class="more-chip">+{len(de)-3} more</span>')
        parts.append("</div>")
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_week(selected: date, events: pd.DataFrame, today: date) -> None:
    start = monday_of(selected)
    parts = ['<div class="week-grid">']
    for i in range(7):
        d = start + timedelta(days=i)
        cls = "week-day selected" if d == selected else "week-day"
        parts.append(f'<div class="{cls}"><div class="week-head"><div class="week-name">{d.strftime("%a")}</div><div class="week-date">{d.day} {d.strftime("%b")}</div></div>')
        de = events_on_day(events, d)
        if de.empty:
            parts.append('<div class="more-chip">Open day</div>')
        else:
            for _, row in de.iterrows():
                start_t = pd.Timestamp(row["start"]).strftime("%H:%M")
                end_t = pd.Timestamp(row["end"]).strftime("%H:%M")
                parts.append(
                    '<div class="week-event">'
                    f'<div class="week-time">{start_t}–{end_t}</div>'
                    f'<div class="week-title">{esc(row["title"])}</div>'
                    f'<div class="week-loc">{esc(row.get("location", ""))}</div>'
                    "</div>"
                )
        parts.append("</div>")
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_year(year: int, events: pd.DataFrame, today: date) -> None:
    c = calendar.Calendar(firstweekday=0)
    has_dates = set(events["start"].dt.date) if not events.empty else set()
    parts = ['<div class="year-grid">']
    for month in range(1, 13):
        parts.append(f'<div class="mini-month"><div class="mini-title">{calendar.month_name[month]}</div><div class="mini-grid">')
        for w in ["M", "T", "W", "T", "F", "S", "S"]:
            parts.append(f'<div class="mini-day" style="font-weight:800;opacity:.55">{w}</div>')
        days = [d for week in c.monthdatescalendar(year, month) for d in week]
        for d in days:
            classes = ["mini-day"]
            if d.month != month:
                classes.append("out")
            if d in has_dates and d.month == month:
                classes.append("has")
            if d == today:
                classes.append("today")
            parts.append(f'<div class="{" ".join(classes)}">{d.day}</div>')
        parts.append("</div></div>")
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_selected_agenda(selected: date, events: pd.DataFrame) -> None:
    st.markdown(
        f'<div class="ink-card"><div class="rule-label" style="color:var(--cream);opacity:.72">{selected.strftime("%A")}</div>'
        f'<div style="font-size:1.4rem;font-weight:850">{selected.strftime("%d %B %Y")}</div></div>',
        unsafe_allow_html=True,
    )
    de = events_on_day(events, selected)
    if de.empty:
        st.markdown('<div class="empty-state" style="margin-top:.5rem">Nothing scheduled. Add a calendar block below or ask the AI planner to organize your tasks.</div>', unsafe_allow_html=True)
        return
    chunks = ['<div class="material-card" style="margin-top:.5rem;padding:.3rem .9rem">']
    for _, row in de.iterrows():
        start_t = pd.Timestamp(row["start"]).strftime("%I:%M %p")
        end_t = pd.Timestamp(row["end"]).strftime("%I:%M %p")
        chunks.append(
            '<div class="agenda-item"><span class="agenda-dot"></span><div>'
            f'<div class="agenda-title">{esc(row["title"])}</div>'
            f'<div class="agenda-meta">{start_t}–{end_t} · {esc(row.get("location", ""))}</div>'
            "</div></div>"
        )
    chunks.append("</div>")
    st.markdown("".join(chunks), unsafe_allow_html=True)


def fixed_calendar_events() -> list[CalendarEvent]:
    out: list[CalendarEvent] = []
    for e in st.session_state.get("manual_events", []):
        out.append(
            CalendarEvent(
                title=e["title"],
                start=e["start"],
                end=e["end"],
                location=e.get("location", "home"),
                buffer_before_min=int(e.get("buffer", 10)),
                buffer_after_min=int(e.get("buffer", 10)),
                source="manual_calendar",
            )
        )
    return out


def render_pipeline() -> None:
    st.markdown(
        """
        <div class="pipeline">
          <div class="pipe-step"><div class="pipe-num">01</div><div class="pipe-title">Tell the AI</div><div class="pipe-text">Speak or type appointments, deadlines, errands, study blocks and goals.</div></div>
          <div class="pipe-step"><div class="pipe-num">02</div><div class="pipe-title">Understand</div><div class="pipe-text">Extract dates, clock times, duration, priority, location and preparation needs.</div></div>
          <div class="pipe-step"><div class="pipe-num">03</div><div class="pipe-title">Optimize</div><div class="pipe-text">Place flexible tasks around fixed events while protecting commute and buffer time.</div></div>
          <div class="pipe-step"><div class="pipe-num">04</div><div class="pipe-title">Remind</div><div class="pipe-text">Build proactive reminder plans at one day, one hour, 30 minutes or 15 minutes.</div></div>
          <div class="pipe-step"><div class="pipe-num">05</div><div class="pipe-title">Prepare Ahead</div><div class="pipe-text">For research/report tasks, collect candidate literature and draft a structured prep packet.</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# -----------------------------------------------------------------------------
# Sidebar settings and dynamic theme
# -----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### AI Calendar Organizer")
    st.caption("Warm calendar UI + AI scheduling engine")
    st.markdown(f"**Author:** {AUTHOR}")
    st.markdown(f"**Advisor:** {ADVISOR}")
    st.divider()

    palette_name = st.selectbox("Interface palette", list(PALETTES), index=0)
    timezone_name = st.selectbox(
        "Timezone",
        [
            "America/New_York",
            "America/Chicago",
            "America/Denver",
            "America/Los_Angeles",
            "Europe/London",
            "Asia/Shanghai",
            "Asia/Tokyo",
            "UTC",
        ],
        index=0,
    )
    buffer_min = st.slider("Default buffer (minutes)", 0, 45, 10, 5)
    reminder_choices = st.multiselect(
        "Reminder lead times",
        options=[15, 30, 60, 120, 1440],
        default=[15, 60, 1440],
        format_func=lambda x: "1 day" if x == 1440 else f"{x} min",
    )
    st.divider()
    st.markdown(f"[GitHub repository]({GITHUB_URL})")
    st.markdown(f"[Live Streamlit app]({APP_URL})")

inject_theme(PALETTES[palette_name])

try:
    now = datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None, second=0, microsecond=0)
except Exception:
    now = datetime.now().replace(second=0, microsecond=0)

session_defaults(now.date())

# -----------------------------------------------------------------------------
# Header
# -----------------------------------------------------------------------------
st.markdown(
    f"""
    <div class="terra-hero">
      <div class="terra-kicker">AI + PRODUCTIVITY / INTELLIGENT TIME DESIGN</div>
      <div class="terra-title">AI Calendar Organizer</div>
      <div class="terra-subtitle">Speak your plans. Let AI understand the work, protect commute and buffer time, build an optimized schedule, prepare reminders, and get selected research tasks ready before you start.</div>
      <div class="credit-line">
        <span class="credit-pill">Author · {esc(AUTHOR)}</span>
        <span class="credit-pill">Advisor · {esc(ADVISOR)}</span>
        <span class="credit-pill">Python · Streamlit · Explainable AI</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

render_pipeline()

if st.session_state.pop("schedule_just_built", False):
    st.success("AI schedule generated. The Calendar view has been refreshed with the optimized blocks.")

calendar_tab, planner_tab, export_tab, prep_tab, architecture_tab = st.tabs(
    ["CALENDAR", "AI PLANNER", "EXPORT .ICS", "AI PREPARATION", "PROJECT / ARCHITECTURE"]
)

# -----------------------------------------------------------------------------
# Calendar tab — migrated Terra layout
# -----------------------------------------------------------------------------
with calendar_tab:
    if "pending_selected_date" in st.session_state:
        pending = st.session_state.pop("pending_selected_date")
        st.session_state.selected_date = pending
        st.session_state.selected_day_picker = pending

    events = ui_events_df()

    n1, n2, n3, n4 = st.columns([1, 1.8, 1, 2.2])
    view = n4.radio("View", ["Month", "Week", "Year"], horizontal=True, label_visibility="collapsed")

    if n1.button("← Previous", use_container_width=True):
        cur = st.session_state.calendar_cursor
        if view == "Month":
            st.session_state.calendar_cursor = add_months(cur, -1)
        elif view == "Week":
            st.session_state.selected_date = st.session_state.selected_date - timedelta(days=7)
            st.session_state.selected_day_picker = st.session_state.selected_date
        else:
            st.session_state.calendar_cursor = date(cur.year - 1, 1, 1)
        st.rerun()
    if n3.button("Next →", use_container_width=True):
        cur = st.session_state.calendar_cursor
        if view == "Month":
            st.session_state.calendar_cursor = add_months(cur, 1)
        elif view == "Week":
            st.session_state.selected_date = st.session_state.selected_date + timedelta(days=7)
            st.session_state.selected_day_picker = st.session_state.selected_date
        else:
            st.session_state.calendar_cursor = date(cur.year + 1, 1, 1)
        st.rerun()
    if n2.button("Today", use_container_width=True):
        st.session_state.selected_date = now.date()
        st.session_state.selected_day_picker = now.date()
        st.session_state.calendar_cursor = date(now.year, now.month, 1)
        st.rerun()

    if view == "Month":
        label = st.session_state.calendar_cursor.strftime("%B %Y")
    elif view == "Week":
        ws = monday_of(st.session_state.selected_date)
        label = f"{ws.strftime('%d %b')} – {(ws + timedelta(days=6)).strftime('%d %b %Y')}"
    else:
        label = str(st.session_state.calendar_cursor.year)
    st.markdown(f"<h2 style='text-align:center;text-transform:uppercase;margin:.2rem 0 1rem'>{esc(label)}</h2>", unsafe_allow_html=True)

    left, right = st.columns([3.15, 1.05], gap="large")
    with left:
        if view == "Month":
            render_month(st.session_state.calendar_cursor, st.session_state.selected_date, events, now.date())
        elif view == "Week":
            render_week(st.session_state.selected_date, events, now.date())
        else:
            render_year(st.session_state.calendar_cursor.year, events, now.date())

    with right:
        picked = st.date_input("Selected day", key="selected_day_picker")
        st.session_state.selected_date = picked
        # Keep month cursor synchronized when selecting a day in another month.
        if picked.year != st.session_state.calendar_cursor.year or picked.month != st.session_state.calendar_cursor.month:
            if view == "Month":
                st.session_state.calendar_cursor = date(picked.year, picked.month, 1)
        render_selected_agenda(picked, events)

        st.markdown("#### New entry")
        with st.form("manual_event_form", clear_on_submit=True):
            title = st.text_input("Event title", placeholder="Meeting, class, gym, study block…")
            c1, c2 = st.columns(2)
            event_date = c1.date_input("Date", value=picked)
            event_time = c2.time_input("Start", value=time(9, 0))
            c3, c4 = st.columns(2)
            duration = c3.number_input("Duration (min)", min_value=15, max_value=720, value=60, step=15)
            event_buffer = c4.number_input("Buffer (min)", min_value=0, max_value=90, value=10, step=5)
            location = st.text_input("Location", value="home")
            material = st.radio("Material", ["coral", "stone", "ink"], horizontal=True, label_visibility="collapsed")
            add_event = st.form_submit_button("+ Add calendar block", type="primary", use_container_width=True)
        if add_event:
            if not title.strip():
                st.warning("Enter an event title.")
            else:
                start = datetime.combine(event_date, event_time)
                end = start + timedelta(minutes=int(duration))
                st.session_state.manual_events.append(
                    {
                        "id": f"M{len(st.session_state.manual_events)+1:03d}",
                        "title": title.strip(),
                        "start": start,
                        "end": end,
                        "location": location.strip() or "home",
                        "buffer": int(event_buffer),
                        "material": material,
                    }
                )
                # A new fixed entry can conflict with a previously optimized
                # task. Invalidate the old schedule rather than exporting it.
                st.session_state.schedule_df = pd.DataFrame()
                st.session_state.reminders_df = pd.DataFrame()
                st.session_state.unscheduled = []
                st.session_state.pending_selected_date = event_date
                st.session_state.calendar_cursor = date(event_date.year, event_date.month, 1)
                st.toast("Calendar event saved. Rebuild AI plan to respect this new fixed event.")
                st.rerun()

        if st.session_state.manual_events:
            remove_labels = [
                f"{e['start']:%Y-%m-%d %H:%M} · {e['title']}" for e in st.session_state.manual_events
            ]
            remove_choice = st.selectbox("Remove manual entry", ["—"] + remove_labels)
            if st.button("Remove selected entry", use_container_width=True, disabled=remove_choice == "—"):
                idx = remove_labels.index(remove_choice)
                st.session_state.manual_events.pop(idx)
                # Schedule may contain a now-stale fixed copy; clear generated plan to avoid mismatch.
                st.session_state.schedule_df = pd.DataFrame()
                st.session_state.reminders_df = pd.DataFrame()
                st.rerun()

    st.markdown("### Calendar intelligence at a glance")
    schedule_df = normalized_schedule_df()
    reminders_df = st.session_state.get("reminders_df", pd.DataFrame())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Calendar blocks", len(events))
    c2.metric("AI-scheduled blocks", 0 if schedule_df.empty else int((schedule_df["block_type"] == "flexible_task").sum()))
    c3.metric("Reminder plan", 0 if reminders_df is None or reminders_df.empty else len(reminders_df))
    c4.metric("AI-prep tasks", 0 if schedule_df.empty else int(schedule_df.get("needs_ai_prep", pd.Series(dtype=bool)).fillna(False).sum()))

    if not events.empty:
        st.markdown("### Export the finished calendar")
        st.caption(
            f"Download {len(events)} event(s) as .ics for Google Calendar or Apple Calendar. "
            f"Times use {timezone_name}; selected reminder alerts are included in the file. "
            "Manual appointments are exported at their real start/end times (not their planning buffers)."
        )
        dl_col, info_col = st.columns([1.4, 2.6])
        with dl_col:
            render_ics_download(
                events, timezone_name, reminder_choices, "download_ics_calendar",
                "⬇ Generate .ICS for Google / Apple",
            )
        with info_col:
            st.caption("For date range choices and import instructions, open the EXPORT .ICS tab.")

# -----------------------------------------------------------------------------
# Planner tab
# -----------------------------------------------------------------------------
with planner_tab:
    st.markdown("## Speak or type your plans")
    st.caption(f"Scheduling reference: {now:%A, %B %d, %Y · %I:%M %p} ({timezone_name})")

    audio = st.audio_input("Optional voice input")
    if audio is not None and st.button("Transcribe voice", use_container_width=False):
        try:
            import speech_recognition as sr

            recognizer = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(audio.getvalue())) as source:
                audio_data = recognizer.record(source)
            st.session_state.todo_input = recognizer.recognize_google(audio_data)
            st.success("Voice transcribed. Review the text and build your schedule.")
        except Exception as exc:
            st.warning(f"Voice transcription was unavailable. You can type the plan below instead. Detail: {exc}")

    st.text_area(
        "Natural-language to-do list",
        key="todo_input",
        height=230,
        help="Example: Tomorrow at 10 AM meeting at office for 1 hour. Sunday evening write a research paper about AI calendars for 3 hours at library.",
    )

    b1, b2, b3 = st.columns([1.2, 1, 2])
    build = b1.button("Build AI schedule", type="primary", use_container_width=True)
    if b2.button("Reset demo", use_container_width=True):
        st.session_state.todo_input = SAMPLE
        st.rerun()
    b3.caption(f"The optimizer also protects {len(st.session_state.manual_events)} manual calendar block(s) already entered in the Calendar tab.")

    if build:
        tasks = parse_spoken_todo(st.session_state.todo_input, now=now)
        for task in tasks:
            task.buffer_before_min = buffer_min
            task.buffer_after_min = buffer_min
        blocks, unscheduled = optimize_calendar(tasks, fixed_events=fixed_calendar_events())
        schedule_df = blocks_to_dataframe(blocks)
        reminders_df = build_reminders(
            schedule_df,
            now=now,
            lead_minutes=reminder_choices,
        )
        st.session_state.tasks_df = pd.DataFrame([task_to_dict(t) for t in tasks])
        st.session_state.schedule_df = schedule_df
        st.session_state.reminders_df = reminders_df
        st.session_state.unscheduled = unscheduled
        if not schedule_df.empty:
            first_start = pd.Timestamp(schedule_df["start"].min()).date()
            st.session_state.selected_date = first_start
            st.session_state.pending_selected_date = first_start
            st.session_state.calendar_cursor = date(first_start.year, first_start.month, 1)
        st.session_state.schedule_just_built = True
        st.rerun()

    tasks_df = st.session_state.get("tasks_df", pd.DataFrame())
    schedule_df = normalized_schedule_df()
    reminders_df = st.session_state.get("reminders_df", pd.DataFrame())
    unscheduled = st.session_state.get("unscheduled", [])

    if not tasks_df.empty:
        st.markdown("### 1 · AI-understood tasks")
        show_cols = ["id", "title", "duration_min", "earliest", "latest", "location", "priority", "needs_ai_prep", "prep_topic"]
        st.dataframe(tasks_df[[c for c in show_cols if c in tasks_df.columns]], use_container_width=True, hide_index=True)

    if not schedule_df.empty:
        st.markdown("### 2 · Optimized schedule")
        display_df = schedule_df.copy()
        display_df["start"] = pd.to_datetime(display_df["start"]).dt.strftime("%a %Y-%m-%d %I:%M %p")
        display_df["end"] = pd.to_datetime(display_df["end"]).dt.strftime("%a %Y-%m-%d %I:%M %p")
        st.dataframe(display_df, use_container_width=True, hide_index=True)

        csv_data = schedule_df.to_csv(index=False).encode("utf-8")
        d1, d2 = st.columns(2)
        d1.download_button(
            "Download schedule CSV", csv_data, "ai_calendar_schedule.csv",
            "text/csv", use_container_width=True,
        )
        with d2:
            render_ics_download(
                ui_events_df(), timezone_name, reminder_choices,
                "download_ics_planner", "⬇ Download finished calendar .ICS",
            )

    if unscheduled:
        st.markdown("### Items needing attention")
        st.warning("These tasks could not be placed without violating time windows, commute/buffer protection, or fixed calendar blocks.")
        st.dataframe(pd.DataFrame(unscheduled), use_container_width=True, hide_index=True)

    if reminders_df is not None and not reminders_df.empty:
        st.markdown("### 3 · Proactive reminder plan")
        r = reminders_df.copy()
        r["reminder_time"] = pd.to_datetime(r["reminder_time"]).dt.strftime("%Y-%m-%d %I:%M %p")
        r["event_start"] = pd.to_datetime(r["event_start"]).dt.strftime("%Y-%m-%d %I:%M %p")
        st.dataframe(r, use_container_width=True, hide_index=True)

# -----------------------------------------------------------------------------
# Importable calendar export: Google Calendar / Apple Calendar
# -----------------------------------------------------------------------------
with export_tab:
    st.markdown("## Export your finished calendar")
    st.write(
        "Create a standard **iCalendar (.ics)** file containing your AI-scheduled "
        "tasks and manual appointments. The file can be imported into **Google Calendar** "
        "or **Apple Calendar**, with no account connection or API key required."
    )
    complete_events = ui_events_df()
    if complete_events.empty:
        st.info("Your calendar has no entries yet. Add a manual appointment or use Build AI schedule first.")
    else:
        a, b, c = st.columns(3)
        a.metric("Events ready", len(complete_events))
        b.metric("Timezone", timezone_name.replace("America/", ""))
        c.metric("Reminder alerts per event", len(reminder_choices))

        range_choice = st.radio(
            "Choose which events to export",
            ["Entire calendar", "Selected day", "Current month"],
            horizontal=True,
            key="export_range_choice",
        )
        export_events = complete_events.copy()
        if range_choice == "Selected day":
            export_events = export_events[
                export_events["start"].dt.date == st.session_state.selected_date
            ]
        elif range_choice == "Current month":
            cur = st.session_state.calendar_cursor
            export_events = export_events[
                (export_events["start"].dt.year == cur.year)
                & (export_events["start"].dt.month == cur.month)
            ]
        st.caption(
            f"Ready to export **{len(export_events)}** event(s) using **{timezone_name}**. "
            "Times are encoded in UTC so Google and Apple Calendar can display them "
            "correctly in your calendar timezone."
        )
        if export_events.empty:
            st.warning("No events fall within this date range. Select Entire calendar to export all events.")
        else:
            preview = export_events[["title", "start", "end", "location"]].copy()
            st.dataframe(preview, use_container_width=True, hide_index=True)
            render_ics_download(
                export_events, timezone_name, reminder_choices,
                "download_ics_export_tab", "⬇ Generate & download Google / Apple .ICS",
            )

    st.markdown("### Import into Google Calendar")
    st.markdown(
        "On a desktop browser, open **Google Calendar → Settings → Import & export → "
        "Import**. Choose the downloaded `.ics` file, choose a destination calendar, "
        "then click **Import**."
    )
    st.markdown("### Import into Apple Calendar")
    st.markdown(
        "On a Mac, open **Calendar → File → Import**, select the downloaded `.ics` file, "
        "and select the destination calendar. Events then appear on devices syncing "
        "that Apple/iCloud calendar."
    )
    st.info(
        "Importing a .ics file is a one-time copy, not ongoing two-way synchronization. "
        "Re-importing may create duplicates. Notification behavior for embedded "
        "reminders depends on the destination calendar's preferences."
    )

# -----------------------------------------------------------------------------
# AI preparation tab
# -----------------------------------------------------------------------------
with prep_tab:
    st.markdown("## AI preparation assistant")
    st.write(
        "Research papers, literature reviews, presentations, reports and proposals can be tagged for preparation. "
        "The prototype searches candidate literature and builds a structured packet before the reserved work block."
    )

    schedule_df = normalized_schedule_df()
    if schedule_df.empty or "needs_ai_prep" not in schedule_df.columns:
        st.info("Build a schedule first. Include a task such as: Sunday evening write a research paper about AI calendars for 3 hours.")
    else:
        ai_rows = schedule_df[schedule_df["needs_ai_prep"].fillna(False) == True].copy()  # noqa: E712
        if ai_rows.empty:
            st.info("No scheduled event was tagged as needing AI preparation.")
        else:
            options = ai_rows.index.tolist()
            selected_idx = st.selectbox(
                "Choose an event",
                options,
                format_func=lambda i: f"{ai_rows.loc[i, 'title']} — {pd.Timestamp(ai_rows.loc[i, 'start']):%Y-%m-%d %I:%M %p}",
            )
            row = ai_rows.loc[selected_idx]
            topic = str(row.get("prep_topic") or row["title"])
            st.markdown(f"**Detected preparation topic:** {topic}")
            if st.button("Generate research preparation packet", type="primary"):
                with st.spinner("Finding literature and organizing the preparation packet..."):
                    papers = search_semantic_scholar(topic, limit=8)
                    packet = make_research_packet(topic, papers, pd.Timestamp(row["start"]).to_pydatetime())
                st.session_state.prep_packet = packet
                st.session_state.prep_topic = topic

            if st.session_state.get("prep_packet"):
                st.markdown(st.session_state.prep_packet)
                safe = "".join(ch if ch.isalnum() else "_" for ch in st.session_state.get("prep_topic", "research"))[:60]
                st.download_button(
                    "Download preparation packet",
                    st.session_state.prep_packet.encode("utf-8"),
                    file_name=f"AI_prep_{safe}.md",
                    mime="text/markdown",
                )

# -----------------------------------------------------------------------------
# Architecture / About
# -----------------------------------------------------------------------------
with architecture_tab:
    st.markdown("## Product architecture")
    a1, a2 = st.columns(2)
    with a1:
        st.markdown(
            """
            ### Current prototype
            - Natural-language voice/text intake
            - Date/time/duration/location extraction
            - Fixed vs. flexible task understanding
            - Commute-time heuristic
            - Smart pre/post task buffers
            - Explainable 15-minute scheduling optimizer
            - Reminder-plan generation
            - AI research preparation workflow
            - Google/Apple-compatible iCalendar (`.ics`) export (with timezone and VALARM reminders)
            - Month / week / year visual calendar
            - Manual calendar blocks that become optimizer constraints
            """
        )
    with a2:
        st.markdown(
            """
            ### Production roadmap
            - Authenticated Google / Apple calendar synchronization
            - MapKit / Google Maps / Mapbox live routing
            - Push and local notifications
            - Preference learning from accepted/rescheduled tasks
            - Secure user profiles and encrypted calendar data
            - iOS application packaging
            - Bluetooth / Wi-Fi peripheral integrations
            - Wearable-device and smart-display extensions
            """
        )

    st.warning(
        "This is an educational/research prototype. It does not yet write directly to a user's Apple/Google calendar, "
        "send production push notifications, or control Bluetooth/Wi-Fi hardware. Those require platform-specific permissions, credentials, privacy controls and additional code."
    )

    st.markdown("## UI migration")
    st.write(
        "The attached React/TanStack UI used a warm material calendar language built around cream, stone, coral and ink. "
        "That visual system has been translated into native Streamlit styling and calendar renderers so the backend AI scheduling pipeline remains functional on Streamlit Community Cloud. "
        "The original UI source is retained under `ui_source/` for reference and future frontend work."
    )

    st.markdown("## Project credits")
    st.markdown(f"**Author:** {AUTHOR}")
    st.markdown(f"**Advisor:** {ADVISOR}")
    st.markdown(f"**Source:** [{GITHUB_URL}]({GITHUB_URL})")
    st.markdown(f"**Live app:** [{APP_URL}]({APP_URL})")

st.markdown(
    f'<div class="footer-credit">AI CALENDAR ORGANIZER · YOUR TIME, ORGANIZED INTELLIGENTLY. &nbsp; | &nbsp; AUTHOR: {esc(AUTHOR)} &nbsp; | &nbsp; ADVISOR: {esc(ADVISOR)}</div>',
    unsafe_allow_html=True,
)
