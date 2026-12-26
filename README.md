# Geo-Weather Scraper

A Python tool that collects current weather from OpenWeatherMap, saves it to CSV, and includes a desktop GUI for managing runs if you do not want to touch the terminal.

## Why I built this

I wanted to track the weather in the places I spend most of my time across Kampala, Mukono, and Jinja. The idea started small: collect enough local readings over time to build a prediction model later, so if I have outdoor plans like swimming, I know ahead of time instead of getting caught in the rain.

Right now it runs on its own schedule and keeps appending readings to one CSV. Next up is filling in more morning and night hours and trying out a rain forecast using the history I have.

## Quickstart

1. **Install dependencies** (Python 3.10+):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Add your API key:**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and set `OPENWEATHER_API_KEY` to your OpenWeatherMap key.

3. **Run it:**
   - **CLI (one quick cycle):**
     ```bash
     python3 main.py --once
     ```
   - **CLI (use your `.env` schedule, good for cron):**
     ```bash
     python3 main.py
     ```
   - **Override schedule flags:**
     ```bash
     python3 main.py --iterations 6 --delay 5
     ```
   - **Desktop GUI:**
     ```bash
     python3 gui_app/app.py
     ```

CLI exit codes: `0` completed or stopped, `1` failed (missing/bad key or no records saved), `2` another run is already active.

## Using your own locations

By default it tracks seven neighborhoods in Uganda (`Kyaliwajjala`, `Bugujju`, `Seeta`, `Namilyango`, `Kyetume`, `Nakasero`, and `Bugembe`), and it works with any place OpenWeatherMap recognizes.

To change them, edit the list in the GUI and click **Save to .env**, or set `LOCATIONS` in `.env`:

```env
LOCATIONS=London, GB;Nairobi, KE;Tokyo, JP
```

You can also separate entries with `\n`. Changes apply to both the CLI and the GUI.

## What I've collected so far

Between January 29 and December 23, 2026, unattended runs logged 17,067 readings (17,066 unique timestamp/location pairs). Most landed between 10:00 and 15:00 EAT, with a gap from March through June, so early mornings and nights still need more coverage before training a forecast model.

A 210-row sample ships at `data/samples/sample_weather_data.csv` so you can try the notebook without an API key.

<details>
<summary>CSV column reference (10 columns)</summary>

| Column | Type | Description |
| --- | --- | --- |
| `timestamp` | `str` | Local timestamp (`YYYY-MM-DD HH:MM:SS`, `EAT` UTC+3) |
| `location` | `str` | Location name returned by OpenWeatherMap |
| `weather` | `str` | Condition description (for example, `broken clouds`, `light rain`) |
| `temperature(C)` | `float` | Air temperature in °C |
| `wind_speed(mps)` | `float` | Wind speed in meters/second |
| `humidity(%)` | `int` | Relative humidity percentage |
| `pressure(hPa)` | `int` | Atmospheric pressure in hPa |
| `feels_like(C)` | `float` | Apparent temperature in °C |
| `visibility(m)` | `int` | Visibility distance in meters |
| `clouds(%)` | `int` | Cloud cover percentage |

</details>

## Project Layout

```text
WEATHER_SCRAPPING_TOOL/
├── main.py                       # CLI entrypoint (works well with cron)
├── src/
│   ├── config.py                 # Loads and saves .env settings
│   ├── schema.py                 # Record validation and CSV columns
│   ├── scraper.py                # OpenWeatherMap fetcher with retries and redaction
│   ├── storage.py                # Safe, locked CSV reader/writer
│   ├── pipeline.py               # Shared collection loop and overlap lock
│   ├── logging_utils.py          # Logging setup and secret redaction
│   └── analytics.py              # Dataset summaries and helpers
├── gui_app/
│   ├── app.py                    # Tkinter desktop app
│   ├── requirements.txt
│   └── README.md
├── notebooks/
│   └── exploration.ipynb         # Exploratory notebook (uses sample CSV if needed)
├── data/
│   └── samples/
│       └── sample_weather_data.csv
├── tests/                        # Unit tests (offline, no API key needed)
├── .env.example
├── pyproject.toml
├── requirements.txt
└── Dockerfile
```

## Optional

**Explore the notebook** (install analysis extras first):
```bash
pip install -e ".[analysis]"
jupyter notebook notebooks/exploration.ipynb
```

**Run the tests** (offline, no API key required):
```bash
python3 -m unittest discover -s tests -v
```

**Run with Docker (CLI only):**
```bash
docker build -t geo-weather-scraper .
docker run --rm --env-file .env -v "$(pwd)/data:/app/data" geo-weather-scraper
```

## License

MIT — see [LICENSE](LICENSE).
