# Streamlit Community Cloud Deployment

**Author:** Qi Huang  
**Advisor:** Dr. Qingyang Xiao

## GitHub target

Repository: https://github.com/qxiao2ub/AI-Calendar-Organizer

Upload the contents of the generated ZIP to the repository root. Do **not** upload only the enclosing folder if that would leave `streamlit_app.py` one directory below the repository root.

The required deployment files are:

```text
streamlit_app.py
ai_calendar_core.py
calendar_export.py
requirements.txt
.streamlit/config.toml
```

## Streamlit deployment

1. Open Streamlit Community Cloud.
2. Create a new app or edit the existing AI Calendar Organizer app.
3. Select `qxiao2ub/AI-Calendar-Organizer`.
4. Select the branch containing the uploaded files.
5. Set **Main file path** to `streamlit_app.py`.
6. Deploy or reboot the app.

Expected live domain:

https://ai-calendar-organizer.streamlit.app/

## Notes

- `ui_source/` is retained as design/reference source and is not imported by Streamlit.
- Streamlit runs only the Python application and its Python dependencies.
- The base calendar/scheduling workflow requires no secret key.
- Live research lookup may depend on public Semantic Scholar availability.
- Direct Google/Apple calendar writes, production notifications, and hardware connections are roadmap integrations and require separate credentials/permissions.

## Export to external calendars

After redeploying, open the **EXPORT .ICS** tab. Generate/download `AI_Calendar_Organizer.ics` and import it through Google Calendar's **Settings > Import & export > Import** or macOS Calendar's **File > Import**.

The exporter is built in Python and requires no Google or Apple API credentials. It can include selected reminder lead times as `VALARM` components; third-party apps control actual reminder behavior. The file is a snapshot, not a direct live calendar sync. See `ICS_IMPORT_GUIDE.md`.

## Self-check (optional, locally)

```bash
python -m pytest -q tests
python -m compileall -q streamlit_app.py ai_calendar_core.py calendar_export.py
```

The application entry point remains `streamlit_app.py`.
