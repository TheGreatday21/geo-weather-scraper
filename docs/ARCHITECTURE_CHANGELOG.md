# Architecture Refactor Changelog

This guide walks through every structural deepening, data-insights addition, and GUI improvement made to turn **Geo-Weather Scraper** from an initial side project into a clean, well-tested capstone repository. Each section maps directly to the six candidates from the architecture review.

## New Module Layout

```mermaid
flowchart TD
  CLI["main.py (CLI / cron)"] --> PIPE["src/pipeline.py\n(Pipeline Runner)"]
  GUI["gui_app/app.py\n(Tkinter GUI)"] --> PIPE
  NB["notebooks/exploration.ipynb"] --> ANA["src/analytics.py\n(Exploratory Analytics)"]
  NB --> STORE["src/storage.py\n(Observation Store)"]
  CLI --> SET["src/config.py\n(Settings & .env)"]
  GUI --> SET
  CLI --> LOG["src/logging_utils.py\n(Logging & Redaction)"]
  GUI --> LOG
  PIPE --> FETCH["src/scraper.py\n(Weather Fetcher)"]
  PIPE --> STORE
  FETCH --> SCHEMA["src/schema.py\n(Canonical Record Schema)"]
  STORE --> SCHEMA
  PIPE --> SCHEMA
  FETCH -.redacts secrets.-> LOG

  classDef deep fill:#0f172a,stroke:#0f172a,color:#f8fafc;
  classDef entry fill:#f8fafc,stroke:#334155,color:#0f172a;
  class PIPE,SET,FETCH,STORE,SCHEMA,LOG,ANA deep;
  class CLI,GUI,NB entry;
```

---

## Candidate 03 — Deepen the Weather Fetcher (`src/scraper.py`)

- **Before:** `WeatherScraper` called `requests.get` directly with no `Session` reuse, read `datetime.now(EAT)` directly, logged raw `RequestException` strings (leaking `appid=<SECRET>` into `runtime_logs.txt` 2,556 times), double-logged failures as both `ERROR` and `WARNING`, and crashed on empty `"weather": []` or `None` sub-objects. Tests had to monkey-patch module globals and even `WeatherScraper.fetch_weather`.
- **Why it hurt:** Active credential leakage in logs, no distinction between transient network errors and permanent `401`/`404` failures, and weak **locality** across parsing and error handling.
- **After:** `WeatherFetcher` owns a reusable `requests.Session` (when none is injected), accepts injected transport (`HttpTransport`) and `clock` **adapters** at its **seam**, classifies failures into typed `ErrorKind` values (`TIMEOUT`, `NETWORK`, `AUTH`, `NOT_FOUND`, `RATE_LIMIT`, `HTTP`, `INVALID_PAYLOAD`), retries only retryable errors with exponential backoff, redacts credentials before building any `FetchFailure`, delegates JSON validation to `src/schema.py`, and logs each failure once.
- **Files touched:** `src/scraper.py`, `tests/test_scraper.py`.
- **How to verify:** `python3 -m unittest tests.test_scraper -v` (exercises retries, non-retryable auth/404, redaction, fixed clock, and batch failure reporting using in-memory fakes).

## Candidate 02 — Unify Settings & Repo-Root Resolution (`src/config.py`)

- **Before:** `src/config.py` ran `load_dotenv()` and unguarded `int(os.getenv(...))` at import time. Moving `gui_app/src/app.py` to `gui_app/app.py` left `PIPELINE_ROOT` pointing one directory *above* the repository, causing the GUI to read/write `../.env` and open `../data`. Defaults drifted (`5` vs `3` min delay; `7` vs `6` vs `5` locations), and `gui_app/app.py` hand-rolled a `.env` parser writing a `LOCATIONS` key that CLI/cron never read. Five separate `sys.path` / `PYTHONPATH` hacks worked around the path drift.
- **Why it hurt:** Split-brain configuration between CLI and GUI, silent data-folder mismatches, and hard-to-test import-time globals.
- **After:** `Settings` is a frozen, validated dataclass loaded explicitly via `load_settings()` anchored to `PROJECT_ROOT`. `dotenv_values()` reads `.env` without mutating `os.environ`, explicit environment variables override `.env`, `parse_locations()` supports `\n` and `;` separators so GUI-saved locations apply to CLI/cron too, and `save_env_settings()` persists changes via `dotenv.set_key()` while preserving comments and unrelated keys.
- **Files touched:** `src/config.py`, `main.py`, `gui_app/app.py`, `.env.example`, `pyproject.toml`, `requirements.txt`, `gui_app/requirements.txt`, `Dockerfile`, `tests/test_config.py`.
- **How to verify:** `python3 -m unittest tests.test_config -v`.

## Candidate 01 — Collapse the Collection Loop into One Deep Pipeline Runner (`src/pipeline.py`)

- **Before:** `main.py` and `gui_app/app.py` duplicated the entire collection loop and drifted in behavior (`main.py` blocked in `time.sleep` and logged `"Waiting 0 minutes"`, skipped validation on `KeyboardInterrupt`, and returned exit code `0` on failures; `gui_app/app.py` polled a stop event every second and omitted summary stats). Both held all records in RAM until the end, and `runtime_logs.txt` proved two cron runs overlapped and interleaved output.
- **Why it hurt:** Every loop bug had to be fixed twice (**low locality**), interrupts could drop data, and cron had no way to detect failed or overlapping runs.
- **After:** `run_pipeline()` owns the entire loop behind one **interface**: per-iteration validation and disk flush, instant cancel-aware wait (`stop_event.wait(timeout=...)`), skip-wait when delay is `0` or on the final cycle, fail-fast on `AUTH` errors, non-blocking single-run lock (`fcntl.flock`), consistent summary logging, and a structured `RunResult` with honest `exit_code` (`0` completed/stopped, `1` failed, `2` locked). Both `main.py` and `gui_app/app.py` are now thin callers across the same **seam**.
- **Files touched:** `src/pipeline.py`, `main.py`, `gui_app/app.py`, `tests/test_pipeline.py`.
- **How to verify:** `python3 -m unittest tests.test_pipeline -v`.

## Candidate 04 — Collapse Shallow `WeatherParser` into Canonical Record Schema (`src/schema.py`)

- **Before:** `src/parser.py` was a 114-line class of four stateless `@staticmethod` wrappers (`to_dataframe`, `validate_data` checking only 3 key names without type/null checks, unused `filter_by_location`, and `get_summary_stats` with dead `numeric_cols` and raw `np.float64` values). The 10-column schema lived implicitly as string literals across four files.
- **Why it hurt:** Shallow **interface** failing the deletion test, while malformed records (`bool`, `NaN`, missing description, empty `weather: []`) could leak across the **seam**.
- **After:** Deleted `src/parser.py`. `src/schema.py` is the single home for `COLUMNS`, `REQUIRED_COLUMNS`, `WeatherRecord`, strict `parse_openweather_payload()`, `records_to_dataframe()`, and plain-scalar chronological `summarize_dataframe()`.
- **Files touched:** `src/schema.py`, deleted `src/parser.py`, `tests/test_schema.py`.
- **How to verify:** `python3 -m unittest tests.test_schema -v`.

## Candidate 05 — Harden CSV Storage (`src/storage.py`)

- **Before:** `WeatherStorage.__init__` created `data_dir` as a side effect and read import-time globals; `save_to_csv()` swallowed all exceptions returning `False`, checked `exists()` instead of file size `> 0` (leaving 0-byte files headerless), skipped header alignment, and had no write lock; `load_from_csv()` returned `None` for both missing and corrupt files; trivial `file_exists()`/`get_filepath()` getters wrapped public `self.filepath`.
- **Why it hurt:** Silent write failures and corrupted/headerless appends without any error signal.
- **After:** `WeatherStorage(filepath)` has a pure `__init__`, lazy directory creation, lock-protected `append_records()` with size-aware header handling, column-order alignment against existing headers (raising `ValueError` on mismatch), `os.fsync()`, and an honest `load(missing_ok=...)` that lets corrupt CSV or I/O errors propagate.
- **Files touched:** `src/storage.py`, `tests/test_storage.py`.
- **How to verify:** `python3 -m unittest tests.test_storage -v`.

## Candidate 06 — Consolidate Logging & Secret Redaction (`src/logging_utils.py`)

- **Before:** `main.py` configured root logging at import time while `gui_app/app.py` bolted on a separate hardcoded-`INFO` `QueueLogHandler` that never detached and appended indefinitely to a Tkinter `Text` widget. No redaction lived at the logging **seam**.
- **Why it hurt:** Unredacted tracebacks/messages, ignored `LOG_LEVEL`/`LOG_FORMAT` in the GUI, and unbounded memory growth on long runs.
- **After:** `configure_logging()` applies `RedactingFormatter` (stripping `appid=` values and explicit secrets across messages, args, and tracebacks) to all attached handlers and returns them for clean teardown via `remove_handlers()`. The GUI detaches handlers on close and bounds logs to `1,000` lines.
- **Files touched:** `src/logging_utils.py`, `main.py`, `gui_app/app.py`, `tests/test_logging_utils.py`.
- **How to verify:** `python3 -m unittest tests.test_logging_utils -v`.

---

## Data Insights & Exploratory Analytics (`src/analytics.py`, `docs/DATA_INSIGHTS.md`)

- Extracted reusable pure analysis functions (`prepare_dataset`, `dataset_overview`, `location_comparison`, `monthly_trends`, `diurnal_profile`, `correlation_matrix`, `build_insights_markdown`).
- Generated a sanitized 210-row stratified sample at `data/samples/sample_weather_data.csv` so fresh clones can run the notebook and verify analytics immediately.
- Generated four charts in `docs/charts/` and compiled `docs/DATA_INSIGHTS.md` highlighting the midday sampling-hour bias (84.4% of rows collected during `10:00–15:00 EAT`, shifting February's headline from `21.80 °C` raw to `26.24 °C` midday-matched) and corridor microclimate differences.
- Rewrote and executed `notebooks/exploration.ipynb` in place.

---

## GUI Overhaul & `/better-ui` Polish (`gui_app/app.py`)

- Fixed broken double-parent `PIPELINE_ROOT` and duplicate `sys.path` patch.
- Fixed vertical resize bug (moved `weight=1` from controls row to the Logs card row).
- Replaced unsafe `os.system(f'open "{data_dir}"')` with cross-platform `subprocess.run` helper (`build_open_folder_command`).
- Replaced hand-rolled `.env` parser and duplicated run loop with `load_settings`/`save_env_settings` and `run_pipeline`.
- Added dataset snapshot strip, API key `Show`/`Hide` toggle, `Reset defaults`, `Clear` logs, determinate `ttk.Progressbar` with iteration/saved counter, status pill with dot indicator, `>= 4.8:1` input borders (`#64748B`), teal focus ring (`#0F766E`), distinct hover/pressed/disabled states, semantic log tags on a dark slate log viewer, and keyboard shortcuts (`Ctrl/Cmd+S`, `Esc`).

---

## Deliberately Skipped (Deletion Test / YAGNI)

- **Abstract DB repository seam:** Only one **adapter** (CSV) exists today; adding an ABC now would be a hypothetical **seam**.
- **Micro-splitting `WeatherFetcher` into separate public modules:** Keeps transport, retry, redaction, and mapping **local** behind one deep module.
- **In-process scheduler (Celery / APScheduler):** Linux/macOS cron via `scrape.sh` already owns scheduling.
- **Notebook `StatsEngine` class:** Exploratory charts and one-off slices stay in `notebooks/exploration.ipynb`.

---

## Owner Action Checklist

1. **Rotate your OpenWeatherMap API key** and clear or archive `runtime_logs.txt` — historical logs collected before Candidate 03/06 contain 2,556 plaintext `appid=` URLs.
2. **Untrack local Finder metadata** if you don't want them in GitHub: `git rm --cached .DS_Store data/.DS_Store` (both are now ignored in `.gitignore`).
3. **Verify your cron job (`scrape.sh`)**: it requires no changes — it still calls `python3 main.py`, and now benefits automatically from overlap locking, per-iteration CSV flushing, secret redaction, and non-zero failure exit codes.
4. **Optional editable install** for local tooling: `pip install -e ".[analysis]"`.
