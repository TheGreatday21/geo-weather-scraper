# Geo-Weather Scraper — Desktop GUI

Desktop interface built with Tkinter (`ttk`) for configuring, running, and monitoring the shared weather collection pipeline.

## Features

- Loads and saves settings directly to the repository root `.env` (`OPENWEATHER_API_KEY`, `SCRAPE_DELAY_MINUTES`, `NUM_ITERATIONS`, and `LOCATIONS`) — changes apply to CLI and cron runs too.
- Displays a live dataset snapshot (records, unique locations, latest EAT timestamp) from `data/weather_data.csv`.
- Runs the shared `src.pipeline.run_pipeline()` runner in a background thread with instant cancellation, determinate progress bar, and overlap-lock protection.
- Streams redacted logs in real time with `INFO`/`WARNING`/`ERROR` highlighting, bounded to the latest 1,000 lines.
- Keyboard shortcuts: `Cmd+S` / `Ctrl+S` saves `.env`, `Esc` stops an active run.

## Requirements

- Python 3.10+ with Tkinter installed (included with standard macOS/Windows Python installers).
- Core pipeline dependencies installed from the repo root: `pip install -r requirements.txt`.

## Launch

From the repository root:

```bash
python3 gui_app/app.py
```

## Notes

- Output CSV is written to `<repo-root>/data/weather_data.csv` (the same file used by `main.py` and cron).
- Credentials are redacted before entering the log queue or widget.
