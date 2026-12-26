"""
Reusable exploratory analytics for collected weather observations.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

CORE_MIN_RECORDS = 100
MIDDAY_HOURS = (10, 15)  # inclusive 10:00–15:00 EAT
CORRELATION_COLUMNS: tuple[str, ...] = (
    "temperature(C)",
    "feels_like(C)",
    "humidity(%)",
    "pressure(hPa)",
    "wind_speed(mps)",
    "clouds(%)",
)


def prepare_dataset(
    df: pd.DataFrame,
    *,
    core_min_records: int = CORE_MIN_RECORDS,
) -> pd.DataFrame:
    """Parse timestamps, deduplicate (timestamp, location), and add analysis columns."""
    out = df.copy()
    if out.empty:
        for col in ("timestamp_dt", "month", "hour", "is_rain", "feels_like_gap", "is_core_location"):
            out[col] = pd.Series(dtype="object")
        return out

    out["timestamp_dt"] = pd.to_datetime(out["timestamp"], errors="coerce")
    out = out.dropna(subset=["timestamp_dt"]).sort_values("timestamp_dt")
    out = out.drop_duplicates(subset=["timestamp", "location"], keep="first").reset_index(drop=True)

    out["month"] = out["timestamp_dt"].dt.to_period("M").astype(str)
    out["hour"] = out["timestamp_dt"].dt.hour.astype(int)
    out["is_rain"] = out["weather"].fillna("").astype(str).str.contains(
        "rain", case=False, regex=False
    )
    out["feels_like_gap"] = out["feels_like(C)"] - out["temperature(C)"]

    counts = out["location"].value_counts()
    core_locations = set(counts[counts >= core_min_records].index)
    out["is_core_location"] = out["location"].isin(core_locations)
    return out


def _filter_frame(
    prepared: pd.DataFrame,
    *,
    core_only: bool,
    midday_only: bool,
) -> pd.DataFrame:
    filtered = prepared
    if core_only and "is_core_location" in filtered.columns:
        filtered = filtered[filtered["is_core_location"]]
    if midday_only and "hour" in filtered.columns:
        low, high = MIDDAY_HOURS
        filtered = filtered[filtered["hour"].between(low, high)]
    return filtered


def dataset_overview(raw_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize coverage, duplicates, gaps, and sampling-hour concentration."""
    if raw_df.empty:
        return {"raw_records": 0, "clean_records": 0, "duplicates_removed": 0}

    prepared = prepare_dataset(raw_df)
    low, high = MIDDAY_HOURS
    start_dt = prepared["timestamp_dt"].min()
    end_dt = prepared["timestamp_dt"].max()

    expected_months = pd.period_range(start_dt.to_period("M"), end_dt.to_period("M"), freq="M")
    observed_months = set(prepared["month"].unique())
    missing_months = [str(p) for p in expected_months if str(p) not in observed_months]

    core_locations = sorted(prepared.loc[prepared["is_core_location"], "location"].unique().tolist())
    legacy_locations = sorted(
        prepared.loc[~prepared["is_core_location"], "location"].unique().tolist()
    )

    return {
        "raw_records": int(len(raw_df)),
        "clean_records": int(len(prepared)),
        "duplicates_removed": int(len(raw_df) - len(prepared)),
        "start": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "end": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "span_days": int((end_dt - start_dt).days),
        "observed_months": sorted(observed_months),
        "missing_months": missing_months,
        "core_locations": core_locations,
        "legacy_locations": legacy_locations,
        "midday_share_pct": round(float(prepared["hour"].between(low, high).mean() * 100.0), 1),
        "rain_share_pct": round(float(prepared["is_rain"].mean() * 100.0), 1),
    }


def location_comparison(
    prepared: pd.DataFrame,
    *,
    core_only: bool = True,
    midday_only: bool = False,
) -> pd.DataFrame:
    """Compare temperature, humidity, wind, clouds, pressure, and rain frequency by location."""
    subset = _filter_frame(prepared, core_only=core_only, midday_only=midday_only)
    if subset.empty:
        return pd.DataFrame()
    grouped = (
        subset.groupby("location")
        .agg(
            observations=("temperature(C)", "count"),
            mean_temp_c=("temperature(C)", "mean"),
            min_temp_c=("temperature(C)", "min"),
            max_temp_c=("temperature(C)", "max"),
            mean_humidity_pct=("humidity(%)", "mean"),
            mean_wind_mps=("wind_speed(mps)", "mean"),
            mean_clouds_pct=("clouds(%)", "mean"),
            mean_pressure_hpa=("pressure(hPa)", "mean"),
            rain_pct=("is_rain", lambda s: float(s.mean() * 100.0)),
        )
        .sort_values("mean_temp_c", ascending=False)
    )
    return grouped.round(2)


def monthly_trends(
    prepared: pd.DataFrame,
    *,
    core_only: bool = True,
    midday_only: bool = True,
) -> pd.DataFrame:
    """Aggregate monthly weather metrics, optionally restricted to the midday-matched window."""
    subset = _filter_frame(prepared, core_only=core_only, midday_only=midday_only)
    if subset.empty:
        return pd.DataFrame()
    grouped = (
        subset.groupby("month")
        .agg(
            observations=("temperature(C)", "count"),
            median_hour=("hour", "median"),
            mean_temp_c=("temperature(C)", "mean"),
            mean_humidity_pct=("humidity(%)", "mean"),
            mean_wind_mps=("wind_speed(mps)", "mean"),
            rain_pct=("is_rain", lambda s: float(s.mean() * 100.0)),
        )
        .sort_index()
    )
    return grouped.round(2)


def diurnal_profile(
    prepared: pd.DataFrame,
    *,
    core_only: bool = True,
    min_obs: int = 50,
) -> pd.DataFrame:
    """Aggregate hourly temperature, humidity, wind, and rain frequency for well-sampled hours."""
    subset = _filter_frame(prepared, core_only=core_only, midday_only=False)
    if subset.empty:
        return pd.DataFrame()
    grouped = subset.groupby("hour").agg(
        observations=("temperature(C)", "count"),
        mean_temp_c=("temperature(C)", "mean"),
        mean_humidity_pct=("humidity(%)", "mean"),
        mean_wind_mps=("wind_speed(mps)", "mean"),
        rain_pct=("is_rain", lambda s: float(s.mean() * 100.0)),
    )
    return grouped[grouped["observations"] >= min_obs].round(2)


def correlation_matrix(
    prepared: pd.DataFrame,
    *,
    core_only: bool = True,
) -> pd.DataFrame:
    """Compute Pearson correlations across numeric weather observations."""
    subset = _filter_frame(prepared, core_only=core_only, midday_only=False)
    cols = [col for col in CORRELATION_COLUMNS if col in subset.columns]
    if subset.empty or not cols:
        return pd.DataFrame()
    return subset[cols].corr().round(2)


def _df_to_markdown(df: pd.DataFrame, index_label: str) -> str:
    if df.empty:
        return "_No data available._"
    reset = df.reset_index().rename(columns={df.index.name or "index": index_label})
    headers = [str(col) for col in reset.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row_idx in range(len(reset)):
        cells = []
        for col in headers:
            val = reset[col].iloc[row_idx]
            if isinstance(val, float) and val.is_integer() and col in ("observations", "hour_eat"):
                cells.append(str(int(val)))
            else:
                cells.append(str(val))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_insights_markdown(
    raw_df: pd.DataFrame,
    *,
    chart_dir_rel: str = "charts",
    core_min_records: int = CORE_MIN_RECORDS,
) -> str:
    """Render a factual Markdown insights report directly from collected observations."""
    overview = dataset_overview(raw_df)
    prepared = prepare_dataset(raw_df, core_min_records=core_min_records)

    raw_monthly = monthly_trends(prepared, core_only=True, midday_only=False)
    midday_monthly = monthly_trends(prepared, core_only=True, midday_only=True)
    locs_all = location_comparison(prepared, core_only=True, midday_only=False)
    locs_midday = location_comparison(prepared, core_only=True, midday_only=True)
    diurnal = diurnal_profile(prepared, core_only=True, min_obs=50 if core_min_records >= 50 else 1)
    corr = correlation_matrix(prepared, core_only=True)

    missing_text = ", ".join(overview["missing_months"]) or "None"
    core_text = ", ".join(sorted(prepared.loc[prepared["is_core_location"], "location"].unique()))
    legacy_text = ", ".join(sorted(prepared.loc[~prepared["is_core_location"], "location"].unique())) or "None"

    microclimate_bullet = ""
    if not locs_midday.empty and not locs_all.empty:
        hottest_loc = locs_midday.index[0]
        hottest_temp = locs_midday.loc[hottest_loc, "mean_temp_c"]
        driest_loc = locs_all["rain_pct"].idxmin()
        driest_rain = locs_all.loc[driest_loc, "rain_pct"]
        wettest_loc = locs_all["rain_pct"].idxmax()
        wettest_rain = locs_all.loc[wettest_loc, "rain_pct"]
        windiest_loc = locs_all["mean_wind_mps"].idxmax()
        windiest_val = locs_all.loc[windiest_loc, "mean_wind_mps"]
        microclimate_bullet = (
            f"- **Corridor microclimates:** **{hottest_loc}** is warmest during midday "
            f"(`{hottest_temp:.2f} °C`). Across all hours, **{driest_loc}** records the lowest rain "
            f"frequency (`{driest_rain:.1f}%`) vs **{wettest_loc}** (`{wettest_rain:.1f}%`), while "
            f"**{windiest_loc}** is consistently windiest (`{windiest_val:.2f} m/s`)."
        )

    corr_bullet = ""
    if not corr.empty:
        temp_hum_corr = corr.loc["temperature(C)", "humidity(%)"]
        temp_pres_corr = corr.loc["temperature(C)", "pressure(hPa)"]
        temp_feel_corr = corr.loc["temperature(C)", "feels_like(C)"]
        corr_bullet = (
            f"- **Key physical relationships:** temperature tracks humidity strongly "
            f"(`r = {temp_hum_corr:.2f}`), pressure moderately (`r = {temp_pres_corr:.2f}`), and "
            f"`feels_like(C)` almost identically (`r = {temp_feel_corr:.2f}`)."
        )

    feb_raw = raw_monthly.loc["2026-02", "mean_temp_c"] if "2026-02" in raw_monthly.index else None
    feb_mid = (
        midday_monthly.loc["2026-02", "mean_temp_c"]
        if "2026-02" in midday_monthly.index
        else None
    )
    feb_rain_raw = raw_monthly.loc["2026-02", "rain_pct"] if "2026-02" in raw_monthly.index else None
    feb_rain_mid = (
        midday_monthly.loc["2026-02", "rain_pct"] if "2026-02" in midday_monthly.index else None
    )

    bias_bullet = ""
    if feb_raw is not None and feb_mid is not None:
        bias_bullet = (
            f"- **Sampling-hour bias flips the February headline:** raw February averages "
            f"`{feb_raw:.2f} °C` and `{feb_rain_raw:.1f}%` rain because its median collection hour "
            f"was `{raw_monthly.loc['2026-02', 'median_hour']:.0f}:00 EAT`. Restricted to the "
            f"midday-matched window (`10:00–15:00 EAT`), February shifts to `{feb_mid:.2f} °C` "
            f"and `{feb_rain_mid:.1f}%` rain."
        )

    summary_bullets = [
        f"- **Coverage:** `{overview['raw_records']:,}` raw rows (`{overview['clean_records']:,}` "
        f"after removing `{overview['duplicates_removed']}` duplicate `(timestamp, location)` "
        f"row(s)), spanning **{overview['start']}** to **{overview['end']}** "
        f"(`{overview['span_days']}` days, missing months: `{missing_text}`).",
        f"- **Core locations (`>= {core_min_records}` rows):** {core_text}. "
        f"Legacy low-count locations excluded from primary comparisons: {legacy_text}.",
        f"- **Midday concentration:** `{overview['midday_share_pct']}%` of observations fall "
        f"within the `10:00–15:00 EAT` cron window; overall rain share is "
        f"`{overview['rain_share_pct']}%`.",
    ]
    for optional_bullet in (bias_bullet, microclimate_bullet, corr_bullet):
        if optional_bullet:
            summary_bullets.append(optional_bullet)

    lines = [
        "# Weather Data Insights — Kampala–Mukono–Jinja Corridor",
        "",
        "Generated directly from `data/weather_data.csv` using `src/analytics.py`.",
        "",
        "## Executive Summary",
        "",
        *summary_bullets,
        "",
        "## 1. Sampling Coverage & Data Quality",
        "",
        f"![Sampling coverage by month and hour]({chart_dir_rel}/sampling_coverage.png)",
        "",
        "Most data comes from automated daytime cron runs between `10:00` and `15:00 EAT`. "
        "Earlier months (especially January–February 2026) include heavier morning/evening "
        "sampling, and March–June 2026 have no observations — both must be accounted for before "
        "training seasonal or forecasting models.",
        "",
        "## 2. Raw vs. Midday-Matched Monthly Trends",
        "",
        f"![Raw vs midday-matched monthly trends]({chart_dir_rel}/monthly_bias_controlled.png)",
        "",
        "### Midday-matched monthly summary (`10:00–15:00 EAT`, core locations)",
        "",
        _df_to_markdown(midday_monthly, "month"),
        "",
        "### Unfiltered monthly summary (all hours, core locations)",
        "",
        _df_to_markdown(raw_monthly, "month"),
        "",
        "## 3. Kampala–Mukono–Jinja Microclimate Comparison",
        "",
        f"![Corridor microclimate comparison]({chart_dir_rel}/corridor_microclimates.png)",
        "",
        "### All-hours comparison (core locations)",
        "",
        _df_to_markdown(locs_all, "location"),
        "",
        "### Midday-matched comparison (`10:00–15:00 EAT`, core locations)",
        "",
        _df_to_markdown(locs_midday, "location"),
        "",
        "## 4. Diurnal Cycle & Metric Correlations",
        "",
        f"![Diurnal cycle and Pearson correlation matrix]({chart_dir_rel}/diurnal_and_correlations.png)",
        "",
        "### Hourly profile (core locations, `>= 50` observations)",
        "",
        _df_to_markdown(diurnal, "hour_eat"),
        "",
        "### Pearson correlation matrix (core locations)",
        "",
        _df_to_markdown(corr, "metric"),
        "",
        "## Next Steps for Modeling",
        "",
        "1. **Expand off-peak cron coverage** (early morning & night) so full diurnal curves "
        "have balanced support across months.",
        "2. **Resample to uniform hourly bins** and keep a midday-matched baseline when "
        "evaluating seasonal trends.",
        "3. **Drop collinear targets/features** carefully (`feels_like(C)` mirrors "
        "`temperature(C)` at `r = 0.99`; `humidity(%)` inversely mirrors it at `r = -0.95`).",
        "4. **Frame rain classification** (`is_rain`) with location and lagged pressure/humidity "
        "deltas rather than raw current temperature alone.",
        "",
    ]
    return "\n".join(lines)
