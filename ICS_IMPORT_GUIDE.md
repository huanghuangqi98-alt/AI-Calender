# Export to Google Calendar and Apple Calendar (.ics)

**AI Calendar Organizer**  
**Author:** Qi Huang  
**Advisor:** Dr. Qingyang Xiao

## Create a calendar file

1. Open the deployed AI Calendar Organizer website.
2. In the **Calendar** tab, enter any appointments that must happen at a fixed time.
3. In **AI Planner**, enter/record your tasks and select **Build AI schedule**.
4. Choose your **Timezone** and **Reminder lead times** in the sidebar. The selected timezone must reflect the wall-clock times you entered.
5. Visit **EXPORT .ICS** (or select the download button in the Calendar/AI Planner tab).
6. In EXPORT .ICS, choose **Entire calendar**, **Selected day**, or **Current month**.
7. Click **Generate & download Google / Apple .ICS**. Your browser will save `AI_Calendar_Organizer.ics`.

The downloaded file includes both fixed manual appointments and successfully scheduled AI tasks. Tasks that could not fit are not included. Buffer/commute protection is used in optimization but not silently extended into the appointment time in the exported file.

## Import into Google Calendar

1. On a desktop web browser, open [Google Calendar](https://calendar.google.com/).
2. Select **Settings (gear) > Settings > Import & export > Import**.
3. Select the saved `AI_Calendar_Organizer.ics` file.
4. Choose which of your Google calendars should receive the events.
5. Select **Import**, then check the events in the target calendar.

Imported events will appear on your other devices that use the same Google Calendar account after syncing.

## Import into Apple Calendar

1. Open **Calendar** on a Mac.
2. In the menu bar, select **File > Import** and choose `AI_Calendar_Organizer.ics`.
3. Choose your target calendar and confirm the import.
4. If the target calendar is an iCloud calendar, the imported events can sync to your iPhone/iPad when iCloud Calendar is enabled for your devices.

Direct import workflows on iPhone vary by iOS version and the app that opened the file. The macOS import route above is the documented reliable path for Apple Calendar.

## Important details

- **Timezone:** The app interprets the wall-clock event times using your selected timezone, converts them into UTC timestamps in the `.ics` file, and accounts for the selected timezone's summer/winter daylight-saving rules. A nonexistent time during a DST change is flagged rather than silently moved.
- **Reminders:** The app includes optional `VALARM` reminders (e.g. 1 day, 1 hour, 15 minutes before each event). Some calendar clients may override or ignore alarm settings imported from `.ics`; check your destination calendar's reminder settings.
- **No password needed:** Export is a download, not an authorization or OAuth connection to your Google/Apple account.
- **No automatic synchronization:** A downloaded `.ics` is a snapshot. Changing your AI Calendar Organizer schedule does not update events previously imported elsewhere. Re-importing may create duplicates.
- **Privacy:** Import the file into an intended calendar only. The file contains titles, times, locations and event notes in readable text.

## Technical details

The repo's `calendar_export.py` implements RFC 5545-style `VCALENDAR` / `VEVENT` components, UTC `DTSTART`/`DTEND`, consistent `UID` values, `DTSTAMP`, escaped text, correct CRLF newlines and 75-octet line folding. It uses only Python's standard library and the existing `pandas` dependency.

The calendar display and the export both use `merge_calendar_events(...)`. This helps avoid duplicate manual/fixed entries and strips scheduling-only buffers from fixed appointments when exporting.

## Deploy

The main file remains `streamlit_app.py`. No additional Python dependency, external API key, Google credential, or Apple credential is necessary to generate and download `.ics` files.
