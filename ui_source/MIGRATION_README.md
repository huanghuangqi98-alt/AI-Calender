# Original UI Reference Source

This directory preserves the attached React/TanStack UI used as the visual reference for the Streamlit migration.

The production Streamlit entry point remains at repository root:

```text
streamlit_app.py
```

Streamlit Community Cloud does not need to build this `ui_source/` directory. Its design concepts were translated into Streamlit/CSS so the Python AI scheduling engine and UI can run together in one deployment.
