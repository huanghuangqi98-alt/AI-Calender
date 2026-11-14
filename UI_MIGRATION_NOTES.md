# UI Migration Notes

The attached source UI is a React/TanStack calendar concept with a warm material design. Its defining elements were migrated into the Streamlit application rather than embedded as a static web mockup.

## Migrated design elements

- Cream background with ink text
- Stone calendar surfaces
- Coral accent/action color
- Material-style event chips
- Month, week, and year navigation concepts
- Selected-day agenda card
- New-entry panel
- Palette switching (Terra, Sage, Moss, Ember)
- Compact monospaced labels and uppercase calendar rules

## Functional integration added during migration

The new-entry panel is not cosmetic: manual events are converted into `CalendarEvent` objects and passed to the Python optimizer as fixed calendar constraints. Flexible AI-generated tasks are therefore scheduled around the events the user has already entered.

The original frontend code is retained under `ui_source/` for future work. The Streamlit app does not need that frontend build system at runtime.

## October 2026 update: importable .ics export

The existing Terra Streamlit UI is preserved. Calendar and Planner tabs now have more prominent `.ics` export actions, and an **EXPORT .ICS** tab provides export-range controls and Google/Apple import guidance. Both the calendar display and downloaded `.ics` use the same deduplicated merged appointment list. Fixed appointment buffers are removed from event timestamps before exporting; the scheduling optimizer's protected windows remain in effect while scheduling. Selected user timezone and reminders are reflected in the export, without OAuth or external credentials.
