# Geo-Weather Scraper

Domain vocabulary for collecting, storing, and analyzing current-weather readings along the Kampala–Mukono–Jinja corridor in Uganda.

## Language

**Observation**:
A single timestamped weather reading (East African Time, `UTC+3`) for one **Location**, recording condition description, temperature, feels-like temperature, humidity, pressure, wind speed, visibility, and cloud cover.
_Avoid_: Data point, weather entry, record payload

**Location**:
A named geographic place queried from the weather source, such as `Bugujju, Mukono, UG` or `Bugembe, Jinja, UG`.
_Avoid_: City, region, station, site

**Core Location**:
A **Location** with enough historical **Observations** (at least 100 in the full dataset) to support corridor comparisons without small-sample distortion.
_Avoid_: Active region, main city

**Collection Cycle**:
One pass over the configured list of **Locations**, capturing up to one **Observation** per **Location**.
_Avoid_: Iteration, batch, reading pass

**Collection Run**:
A bounded sequence of **Collection Cycles** executed with a configured delay between cycles, producing a single outcome (completed, stopped, failed, or locked).
_Avoid_: Job, scrape session, task

**Midday-Matched Window**:
The `10:00–15:00 EAT` slice of **Observations** used when comparing months so shifts in collection schedule do not masquerade as climate trends.
_Avoid_: Daytime filter, peak window

**Weather Fetcher**:
The part of the system responsible for requesting current weather for a **Location**, retrying transient failures, redacting credentials, and returning validated **Observations**.
_Avoid_: API client, scraper service

**Observation Store**:
The durable append-only record of persisted **Observations** shared by scheduled CLI runs, desktop GUI runs, and exploratory notebooks.
_Avoid_: Repo, database layer, CSV helper
