# AI Calendar Organizer

**Author:** Qi Huang  
**Advisor:** Dr. Qingyang Xiao

**Live app:** https://ai-calendar-organizer.streamlit.app/  
**GitHub:** https://github.com/qxiao2ub/AI-Calendar-Organizer

AI Calendar Organizer is an open-source educational/research prototype that turns natural-language plans into an optimized calendar. This version migrates the attached warm material calendar UI into a Streamlit-compatible implementation while preserving the Python scheduling, reminder, and AI-preparation pipeline.

## What changed in this UI-migrated version

The attached frontend used a warm **cream / stone / coral / ink** visual system with month, week, and year calendar views. That design language is now implemented directly in Streamlit so the live application remains fully compatible with Streamlit Community Cloud.

The redesigned app includes:

- warm **Terra** interface plus Sage, Moss, and Ember palette options;
- **Month / Week / Year** calendar views;
- event chips and selected-day agenda panels;
- manual calendar entries with time, duration, location, buffer, and material category;
- fixed manual entries passed directly into the AI scheduler as constraints;
- speech or text to-do intake;
- natural-language date, time, duration, location, and priority extraction;
- commute- and buffer-aware schedule optimization;
- proactive reminder-plan generation;
- AI research/presentation preparation workflow;
- CSV schedule download;
- **one-click .ics downloads** for Google Calendar and Apple Calendar, available in Calendar, AI Planner and a new Export tab;
- selected **timezone + daylight-saving-aware UTC event times** and optional in-event `VALARM` reminders;
- exported manual appointments at their true start/end time (optimizer buffers are not treated as event time);
- export of your entire calendar, selected day or current month;
- retained original UI source under `ui_source/` for future React/native frontend development.

## NEW: Import your finished schedule into Google Calendar or Apple Calendar

**The generated `.ics` file includes both manual appointments and AI-scheduled tasks.** The exporter writes timezone-correct timestamps and optional reminders in the iCalendar standard format, so the resulting file can be imported without connecting Google/Apple API credentials.

**How to use it:**

1. In the **Calendar** tab, add manual fixed-time events as needed.
2. In **AI Planner**, describe your tasks and click **Build AI schedule**.
3. Select your **Timezone** and **Reminder lead times** in the sidebar.
4. Open **EXPORT .ICS**. Choose **Entire calendar**, **Selected day**, or **Current month**.
5. Click **Generate & download Google / Apple .ICS**. Import the downloaded `AI_Calendar_Organizer.ics` into your calendar client.

There is also a direct .ics download button on the main Calendar tab and inside the AI Planner results. For detailed Google Calendar and Apple Calendar steps, see [ICS_IMPORT_GUIDE.md](ICS_IMPORT_GUIDE.md).

**Important:** Importing is a one-time copy, not live sync. Imported reminders may depend on the destination calendar's alert preferences. Do not re-import repeatedly without checking for duplicate events.

## AI workflow

1. **Tell the AI** — speak or type appointments, deadlines, errands, classes, study blocks, and goals.
2. **AI understands** — extract time/date windows, duration, priority, location, and AI-preparation needs.
3. **Optimize** — place flexible work around fixed calendar blocks while protecting commute and buffer time.
4. **Remind** — generate proactive reminders before scheduled events.
5. **Prepare ahead** — for research papers, presentations, reports, and similar tasks, search candidate literature and create a structured preparation packet.

## Repository structure

```text
AI-Calendar-Organizer-UI-Migrated/
├── streamlit_app.py                   # Streamlit UI + app workflow
├── ai_calendar_core.py                # Core parser/optimizer/reminder/AI prep logic
├── calendar_export.py                  # RFC 5545 iCalendar generator, event merge
├── requirements.txt                   # Streamlit Cloud Python dependencies
├── README.md
├── DEPLOYMENT.md
├── ICS_IMPORT_GUIDE.md                # Step-by-step Google/Apple import instructions
├── UI_MIGRATION_NOTES.md
├── LICENSE
├── .gitignore
├── .streamlit/
│   └── config.toml
├── notebooks/
│   └── AI_Calendar_Organizer_Colab_Prototype.ipynb
├── tests/
│   ├── test_core.py
│   └── test_calendar_export.py
└── ui_source/                         # Original attached UI reference source
    ├── src/
    ├── public/
    ├── package.json
    ├── tsconfig.json
    └── vite.config.ts
```

## Run locally

Python 3.11 or 3.12 is recommended.

```bash
python -m venv .venv
```

Activate it, then:

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Deploy on Streamlit Community Cloud

1. Create or open `https://github.com/qxiao2ub/AI-Calendar-Organizer`.
2. Upload the **contents** of this repository ZIP to the repository root.
3. Make sure `streamlit_app.py`, `ai_calendar_core.py`, and `requirements.txt` are at the root.
4. Commit/push the changes.
5. In Streamlit Community Cloud, choose the repository.
6. Use `streamlit_app.py` as the main file path.
7. Deploy/reboot the app.

No API key is required for the parser, scheduling optimizer, reminders, calendar visualization, CSV export, or `.ics` export. The research-preparation feature attempts to use the Semantic Scholar public endpoint and falls back to demo material if unavailable. Voice transcription uses `SpeechRecognition` and an online recognition service; text input always remains available.

## Original UI source

The source supplied for the visual migration is retained under `ui_source/`. It is not required for Streamlit deployment and Streamlit does not need Node/Bun to run the Python application. Keeping the source makes the design lineage explicit and gives the project a future path toward a separate React or iOS frontend.

## Roadmap

A production version can add authenticated Google/Apple calendar synchronization, live map routing, push/local notifications, user authentication, preference learning, encrypted cloud storage, iOS packaging, and Bluetooth/Wi-Fi/wearable integrations.

## Privacy

Calendar data can be sensitive. A production deployment should use explicit consent, minimum-data collection, encryption, secure authentication, revocable integrations, retention controls, and clear separation between personal calendar content and any model-development data.

## Credits

- **Author:** Qi Huang
- **Advisor:** Dr. Qingyang Xiao

## License

MIT License. See `LICENSE`.
