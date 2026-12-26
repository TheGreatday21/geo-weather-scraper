# Weather Data Insights — Kampala–Mukono–Jinja Corridor

Generated directly from `data/weather_data.csv` using `src/analytics.py`.

## Executive Summary

- **Coverage:** `17,067` raw rows (`17,066` after removing `1` duplicate `(timestamp, location)` row(s)), spanning **2026-01-29 09:14:42** to **2026-12-23 15:15:36** (`328` days, missing months: `2026-03, 2026-04, 2026-05, 2026-06`).
- **Core locations (`>= 100` rows):** Bugembe, Bugujju, Kyaliwajjala, Kyetume, Nakasero, Namilyango, Seeta. Legacy low-count locations excluded from primary comparisons: Katosi, Kololo.
- **Midday concentration:** `84.4%` of observations fall within the `10:00–15:00 EAT` cron window; overall rain share is `13.2%`.
- **Sampling-hour bias flips the February headline:** raw February averages `21.80 °C` and `28.6%` rain because its median collection hour was `9:00 EAT`. Restricted to the midday-matched window (`10:00–15:00 EAT`), February shifts to `26.24 °C` and `1.7%` rain.
- **Corridor microclimates:** **Kyaliwajjala** is warmest during midday (`28.09 °C`). Across all hours, **Bugembe** records the lowest rain frequency (`7.2%`) vs **Bugujju** (`15.3%`), while **Kyetume** is consistently windiest (`3.26 m/s`).
- **Key physical relationships:** temperature tracks humidity strongly (`r = -0.95`), pressure moderately (`r = -0.57`), and `feels_like(C)` almost identically (`r = 0.99`).

## 1. Sampling Coverage & Data Quality

![Sampling coverage by month and hour](charts/sampling_coverage.png)

Most data comes from automated daytime cron runs between `10:00` and `15:00 EAT`. Earlier months (especially January–February 2026) include heavier morning/evening sampling, and March–June 2026 have no observations — both must be accounted for before training seasonal or forecasting models.

## 2. Raw vs. Midday-Matched Monthly Trends

![Raw vs midday-matched monthly trends](charts/monthly_bias_controlled.png)

### Midday-matched monthly summary (`10:00–15:00 EAT`, core locations)

| month | observations | median_hour | mean_temp_c | mean_humidity_pct | mean_wind_mps | rain_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-02 | 234 | 11.0 | 26.24 | 52.05 | 1.09 | 1.71 |
| 2026-07 | 1199 | 12.0 | 27.16 | 47.01 | 2.29 | 32.69 |
| 2026-08 | 3234 | 12.0 | 28.51 | 39.19 | 3.13 | 10.73 |
| 2026-09 | 2087 | 13.0 | 28.06 | 44.84 | 2.6 | 7.47 |
| 2026-10 | 2729 | 12.0 | 27.25 | 51.54 | 1.97 | 11.73 |
| 2026-11 | 3327 | 13.0 | 27.33 | 50.48 | 1.89 | 10.73 |
| 2026-12 | 1600 | 12.0 | 29.67 | 39.56 | 2.08 | 3.12 |

### Unfiltered monthly summary (all hours, core locations)

| month | observations | median_hour | mean_temp_c | mean_humidity_pct | mean_wind_mps | rain_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-01 | 59 | 9.0 | 22.82 | 62.1 | 1.16 | 0.0 |
| 2026-02 | 745 | 9.0 | 21.8 | 71.22 | 1.07 | 28.59 |
| 2026-07 | 2763 | 13.0 | 23.02 | 63.43 | 1.72 | 26.24 |
| 2026-08 | 3544 | 12.0 | 27.81 | 42.29 | 3.02 | 11.06 |
| 2026-09 | 2100 | 13.0 | 28.03 | 44.91 | 2.6 | 7.57 |
| 2026-10 | 2804 | 12.0 | 27.16 | 51.87 | 1.98 | 11.52 |
| 2026-11 | 3362 | 13.0 | 27.29 | 50.6 | 1.89 | 10.71 |
| 2026-12 | 1607 | 12.0 | 29.65 | 39.66 | 2.08 | 3.11 |

## 3. Kampala–Mukono–Jinja Microclimate Comparison

![Corridor microclimate comparison](charts/corridor_microclimates.png)

### All-hours comparison (core locations)

| location | observations | mean_temp_c | min_temp_c | max_temp_c | mean_humidity_pct | mean_wind_mps | mean_clouds_pct | mean_pressure_hpa | rain_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bugembe | 1985 | 27.43 | 18.01 | 33.99 | 47.43 | 2.33 | 67.24 | 1012.01 | 7.15 |
| Kyaliwajjala | 2355 | 26.97 | 16.95 | 33.67 | 50.7 | 2.05 | 66.81 | 1012.4 | 13.84 |
| Nakasero | 2387 | 26.89 | 17.17 | 33.66 | 50.74 | 2.36 | 66.79 | 1012.52 | 13.91 |
| Seeta | 2568 | 26.61 | 16.92 | 33.73 | 52.7 | 1.93 | 67.77 | 1012.54 | 14.14 |
| Bugujju | 2556 | 26.57 | 15.9 | 34.65 | 49.72 | 1.37 | 72.88 | 1012.45 | 15.34 |
| Kyetume | 2568 | 26.51 | 16.92 | 32.96 | 47.74 | 3.26 | 75.79 | 1012.83 | 11.88 |
| Namilyango | 2565 | 26.39 | 16.93 | 33.58 | 52.94 | 2.0 | 67.66 | 1012.57 | 14.11 |

### Midday-matched comparison (`10:00–15:00 EAT`, core locations)

| location | observations | mean_temp_c | min_temp_c | max_temp_c | mean_humidity_pct | mean_wind_mps | mean_clouds_pct | mean_pressure_hpa | rain_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Kyaliwajjala | 2032 | 28.09 | 18.13 | 33.67 | 46.37 | 2.17 | 66.62 | 1012.14 | 13.24 |
| Bugujju | 2099 | 28.07 | 18.2 | 34.65 | 44.08 | 1.47 | 69.9 | 1012.04 | 12.63 |
| Seeta | 2114 | 27.98 | 18.19 | 33.73 | 47.06 | 2.09 | 66.5 | 1012.2 | 11.87 |
| Nakasero | 2064 | 27.93 | 18.12 | 33.66 | 46.7 | 2.5 | 66.51 | 1012.28 | 13.61 |
| Kyetume | 2115 | 27.8 | 18.21 | 32.96 | 43.44 | 3.54 | 75.47 | 1012.5 | 9.27 |
| Bugembe | 1872 | 27.78 | 18.01 | 33.99 | 45.96 | 2.35 | 66.09 | 1011.96 | 6.68 |
| Namilyango | 2114 | 27.73 | 18.04 | 33.58 | 47.41 | 2.17 | 66.51 | 1012.24 | 11.31 |

## 4. Diurnal Cycle & Metric Correlations

![Diurnal cycle and Pearson correlation matrix](charts/diurnal_and_correlations.png)

### Hourly profile (core locations, `>= 50` observations)

| hour_eat | observations | mean_temp_c | mean_humidity_pct | mean_wind_mps | rain_pct |
| --- | --- | --- | --- | --- | --- |
| 0 | 172 | 18.85 | 80.56 | 1.18 | 0.0 |
| 1 | 126 | 18.27 | 83.5 | 1.05 | 5.56 |
| 2 | 72 | 18.13 | 81.67 | 0.92 | 0.0 |
| 3 | 71 | 17.85 | 81.61 | 0.84 | 1.41 |
| 4 | 72 | 18.0 | 80.0 | 1.06 | 13.89 |
| 6 | 75 | 17.93 | 88.84 | 1.26 | 61.33 |
| 7 | 95 | 17.79 | 89.29 | 1.4 | 41.05 |
| 8 | 255 | 19.66 | 79.52 | 0.83 | 35.69 |
| 9 | 377 | 22.5 | 67.03 | 0.9 | 29.18 |
| 10 | 2350 | 26.77 | 50.91 | 1.66 | 12.38 |
| 11 | 1841 | 27.02 | 50.62 | 1.65 | 14.23 |
| 12 | 3327 | 28.9 | 42.57 | 2.31 | 11.54 |
| 13 | 2232 | 28.8 | 42.82 | 2.33 | 11.2 |
| 14 | 2790 | 27.78 | 45.13 | 2.92 | 9.1 |
| 15 | 1870 | 27.61 | 45.36 | 2.97 | 9.89 |
| 16 | 218 | 26.0 | 48.16 | 3.41 | 1.38 |
| 17 | 69 | 24.46 | 59.67 | 2.3 | 8.7 |
| 20 | 294 | 19.68 | 77.98 | 1.3 | 37.76 |
| 21 | 247 | 19.06 | 80.28 | 1.2 | 19.84 |
| 22 | 128 | 18.39 | 83.3 | 1.31 | 52.34 |
| 23 | 206 | 18.88 | 80.92 | 1.3 | 5.83 |

### Pearson correlation matrix (core locations)

| metric | temperature(C) | feels_like(C) | humidity(%) | pressure(hPa) | wind_speed(mps) | clouds(%) |
| --- | --- | --- | --- | --- | --- | --- |
| temperature(C) | 1.0 | 0.99 | -0.95 | -0.57 | 0.36 | -0.24 |
| feels_like(C) | 0.99 | 1.0 | -0.93 | -0.56 | 0.34 | -0.23 |
| humidity(%) | -0.95 | -0.93 | 1.0 | 0.54 | -0.44 | 0.25 |
| pressure(hPa) | -0.57 | -0.56 | 0.54 | 1.0 | -0.32 | -0.0 |
| wind_speed(mps) | 0.36 | 0.34 | -0.44 | -0.32 | 1.0 | -0.18 |
| clouds(%) | -0.24 | -0.23 | 0.25 | -0.0 | -0.18 | 1.0 |

## Next Steps for Modeling

1. **Expand off-peak cron coverage** (early morning & night) so full diurnal curves have balanced support across months.
2. **Resample to uniform hourly bins** and keep a midday-matched baseline when evaluating seasonal trends.
3. **Drop collinear targets/features** carefully (`feels_like(C)` mirrors `temperature(C)` at `r = 0.99`; `humidity(%)` inversely mirrors it at `r = -0.95`).
4. **Frame rain classification** (`is_rain`) with location and lagged pressure/humidity deltas rather than raw current temperature alone.
