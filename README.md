# Geo-Weather Scraper

Automated OpenWeatherMap data collection pipeline, desktop GUI, and exploratory climate analysis across the **Kampala–Mukono–Jinja corridor** in Uganda (`UTC+3`, East African Time).

![Corridor microclimates across the 7 core locations](docs/charts/corridor_microclimates.png)

## Highlights & Key Findings

Between **January 29 and December 23, 2026**, automated runs collected **17,067 observations** (17,066 unique `(timestamp, location)` rows) across central Uganda:

- **Sampling-hour bias matters:** `84.4%` of observations fall inside the `10:00–15:00 EAT` cron window. Controlling for collection hour shifts February's mean from `21.80 °C` (`28.6%` rain) raw to `26.24 °C` (`1.7%` rain) midday-matched.
- **Corridor microclimates:** **Kyaliwajjala** is warmest during midday (`28.09 °C`; **Bugembe** leads all-hours mean at `27.43 °C` due to heavier midday sampling). Across all hours, **Bugembe** records the lowest rain frequency (`7.2%` vs. `15.3%` in **Bugujju**), while **Kyetume** is consistently windiest (`3.26 m/s` average).
- **Strong physical coupling:** temperature correlates tightly with humidity (`r = -0.95`) and moderately with surface pressure (`r = -0.57`).

Read the full analysis in **[docs/DATA_INSIGHTS.md](docs/DATA_INSIGHTS.md)** or explore **[notebooks/exploration.ipynb](notebooks/exploration.ipynb)** (runs out of the box using the included 210-row sample at `data/samples/sample_weather_data.csv`).

![Raw vs midday-matched monthly trends](docs/charts/monthly_bias_controlled.png)

## Architecture

The codebase is structured around deep, testable modules with explicit seams (see **[docs/ARCHITECTURE_CHANGELOG.md](docs/ARCHITECTURE_CHANGELOG.md)** for the full before/after walkthrough and **[GLOSSARY.md](GLOSSARY.md)** for domain terms):

| Module | Responsibility |
| --- | --- |
| `src/config.py` | Root-anchored `Settings` loader, validation, location parsing, and `.env` persistence |
| `src/schema.py` | Canonical 10-column `WeatherRecord`, strict payload normalization, and JSON-safe summaries |
| `src/scraper.py` | `WeatherFetcher` with reusable `Session`, injectable transport/clock seams, retries, and secret redaction |
| `src/storage.py` | Lock-protected CSV `WeatherStorage` with lazy directory creation, header checks, and honest errors |
| `src/pipeline.py` | Shared `run_pipeline()` loop with per-iteration flushing, cancel-aware wait, overlap lock, and exit codes |
| `src/logging_utils.py` | Centralized logging setup with `RedactingFormatter` across messages, args, and tracebacks |
| `src/analytics.py` | Pure exploratory analytics powering `docs/DATA_INSIGHTS.md` and `notebooks/exploration.ipynb` |
| `main.py` | Thin CLI entrypoint for manual runs and cron scheduling |
| `gui_app/app.py` | Tkinter desktop GUI driving the shared settings and pipeline runner |

## Project Structure

```text
WEATHER_SCRAPPING_TOOL/
├── main.py                      # CLI entrypoint (cron-friendly)
├── src/
│   ├── __init__.py
│   ├── config.py                # Unified Settings & .env persistence
│   ├── schema.py                # Canonical record schema & summaries
│   ├── scraper.py               # Deep WeatherFetcher & retry/redaction logic
│   ├── storage.py               # Lock-protected CSV storage
│   ├── pipeline.py              # Shared collection loop & overlap lock
│   ├── logging_utils.py         # Logging config & secret redaction
│   └── analytics.py             # Reusable exploratory analytics
├── gui_app/
│   ├── app.py                   # Tkinter desktop interface
│   ├── requirements.txt
│   └── README.md
├── notebooks/
│   └── exploration.ipynb        # Executed EDA notebook (auto-falls back to sample CSV)
├── data/
│   └── samples/
│       └── sample_weather_data.csv  # 210-row stratified sample for fresh clones
├── docs/
│   ├── ARCHITECTURE_CHANGELOG.md    # Step-by-step refactor guide
│   ├── DATA_INSIGHTS.md             # Findings report from full 17,067-row dataset
│   └── charts/                      # Generated visualizations
├── tests/                       # Seam-level unittest suite (no network or global patching)
├── GLOSSARY.md                  # Domain vocabulary
├── .env.example                 # Environment variable template
├── pyproject.toml               # PEP 621 project metadata
├── requirements.txt             # Core runtime dependencies
└── Dockerfile                   # CLI container image
```

## Quickstart

1. **Create a virtual environment and install dependencies:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   # Optional for notebook & chart generation:
   pip install -e ".[analysis]"
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Set `OPENWEATHER_API_KEY` in `.env` (see `.env.example` for all options).

3. **Run the CLI pipeline:**
   ```bash
   # Single quick cycle (1 iteration, 0 min delay)
   python3 main.py --once

   # Default run using .env / environment (cron-friendly)
   python3 main.py

   # Override schedule flags
   python3 main.py --iterations 6 --delay 5
   ```
   Exit codes: `0` completed/stopped, `1` failed (e.g., auth error or zero records saved), `2` another run already holds the lock.

4. **Launch the desktop GUI:**
   ```bash
   python3 gui_app/app.py
   ```

5. **Run the test suite:**
   ```bash
   python3 -m unittest discover -s tests -v
   ```

6. **Explore the dataset:**
   ```bash
   jupyter notebook notebooks/exploration.ipynb
   ```

## Default Locations

Configured in `src/config.py` (override via `LOCATIONS` in `.env` or the GUI):

- `Kyaliwajjala, Kampala, UG`
- `Bugujju, Mukono, UG`
- `Seeta, Mukono, UG`
- `Namilyango, Mukono, UG`
- `Kyetume, Mukono, UG`
- `Nakasero, Kampala, UG`
- `Bugembe, Jinja, UG`

## Docker (CLI)

```bash
docker build -t geo-weather-scraper .
docker run --rm --env-file .env -v "$(pwd)/data:/app/data" geo-weather-scraper
```

## Data Schema

| Column | Type | Description |
| --- | --- | --- |
| `timestamp` | `str` | Local collection timestamp (`YYYY-MM-DD HH:MM:SS`, `EAT` UTC+3) |
| `location` | `str` | City/suburb name returned by OpenWeatherMap |
| `weather` | `str` | Weather condition description (e.g., `broken clouds`, `light rain`) |
| `temperature(C)` | `float` | Air temperature in °C |
| `wind_speed(mps)` | `float` | Wind speed in meters/second |
| `humidity(%)` | `int` | Relative humidity percentage |
| `pressure(hPa)` | `int` | Atmospheric pressure in hPa |
| `feels_like(C)` | `float` | Apparent temperature in °C |
| `visibility(m)` | `int` | Visibility distance in meters |
| `clouds(%)` | `int` | Cloud cover percentage |

## License

MIT — see [LICENSE](LICENSE).
