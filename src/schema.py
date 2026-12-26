"""
Canonical weather record schema, payload normalization, and summary statistics.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

import pandas as pd

COLUMNS: tuple[str, ...] = (
    "timestamp",
    "location",
    "weather",
    "temperature(C)",
    "wind_speed(mps)",
    "humidity(%)",
    "pressure(hPa)",
    "feels_like(C)",
    "visibility(m)",
    "clouds(%)",
)

REQUIRED_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "location",
    "temperature(C)",
)


@dataclass(frozen=True)
class WeatherRecord:
    """Single weather observation matching the persisted CSV schema."""

    timestamp: str
    location: str
    weather: str | None
    temperature_c: float
    wind_speed_mps: float | None
    humidity_pct: int | None
    pressure_hpa: int | None
    feels_like_c: float | None
    visibility_m: int | None
    clouds_pct: int | None

    def to_row(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "location": self.location,
            "weather": self.weather,
            "temperature(C)": self.temperature_c,
            "wind_speed(mps)": self.wind_speed_mps,
            "humidity(%)": self.humidity_pct,
            "pressure(hPa)": self.pressure_hpa,
            "feels_like(C)": self.feels_like_c,
            "visibility(m)": self.visibility_m,
            "clouds(%)": self.clouds_pct,
        }


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _to_float(value: Any, *, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Field '{field}' must be numeric, got {type(value).__name__}")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"Field '{field}' must be finite, got {value!r}")
    return numeric


def _require_float(value: Any, *, field: str) -> float:
    numeric = _to_float(value, field=field)
    if numeric is None:
        raise ValueError(f"Missing required numeric field: {field}")
    return numeric


def _to_int(value: Any, *, field: str) -> int | None:
    numeric = _to_float(value, field=field)
    if numeric is None:
        return None
    return int(round(numeric)) if isinstance(value, float) else int(value)


def parse_openweather_payload(payload: Mapping[str, Any], *, timestamp: str) -> WeatherRecord:
    """Normalize and validate an OpenWeatherMap current-weather JSON payload."""
    if not isinstance(payload, Mapping):
        raise ValueError(f"Expected JSON object payload, got {type(payload).__name__}")

    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("Timestamp must be a non-empty string")
    try:
        datetime.fromisoformat(timestamp.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp format: {timestamp!r}") from exc

    location = payload.get("name")
    if not isinstance(location, str) or not location.strip():
        raise ValueError("Missing required field: location ('name')")

    weather_entries = payload.get("weather")
    weather_desc: str | None = None
    if isinstance(weather_entries, list) and weather_entries:
        first_entry = _as_mapping(weather_entries[0])
        raw_desc = first_entry.get("description")
        if isinstance(raw_desc, str) and raw_desc.strip():
            weather_desc = raw_desc.strip()

    main = _as_mapping(payload.get("main"))
    wind = _as_mapping(payload.get("wind"))
    clouds = _as_mapping(payload.get("clouds"))

    temp = _require_float(main.get("temp"), field="temperature(C)")

    return WeatherRecord(
        timestamp=timestamp.strip(),
        location=location.strip(),
        weather=weather_desc,
        temperature_c=temp,
        wind_speed_mps=_to_float(wind.get("speed"), field="wind_speed(mps)"),
        humidity_pct=_to_int(main.get("humidity"), field="humidity(%)"),
        pressure_hpa=_to_int(main.get("pressure"), field="pressure(hPa)"),
        feels_like_c=_to_float(main.get("feels_like"), field="feels_like(C)"),
        visibility_m=_to_int(payload.get("visibility"), field="visibility(m)"),
        clouds_pct=_to_int(clouds.get("all"), field="clouds(%)"),
    )


def records_to_dataframe(records: Sequence[WeatherRecord]) -> pd.DataFrame:
    """Convert records to a DataFrame ordered by the canonical COLUMNS."""
    if not records:
        return pd.DataFrame(columns=list(COLUMNS))
    return pd.DataFrame([record.to_row() for record in records], columns=list(COLUMNS))


def summarize_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    """Compute JSON-safe summary statistics using plain Python scalars."""
    if df.empty:
        return {}

    start_ts: str | None = None
    end_ts: str | None = None
    if "timestamp" in df.columns:
        parsed = pd.to_datetime(df["timestamp"], errors="coerce").dropna()
        if not parsed.empty:
            start_ts = parsed.min().strftime("%Y-%m-%d %H:%M:%S")
            end_ts = parsed.max().strftime("%Y-%m-%d %H:%M:%S")

    stats: dict[str, Any] = {
        "total_records": int(len(df)),
        "unique_locations": int(df["location"].nunique()) if "location" in df.columns else 0,
        "date_range": {"start": start_ts, "end": end_ts},
    }

    if "temperature(C)" in df.columns:
        temps = pd.to_numeric(df["temperature(C)"], errors="coerce").dropna()
        if not temps.empty:
            stats["temperature"] = {
                "mean": round(float(temps.mean()), 2),
                "min": round(float(temps.min()), 2),
                "max": round(float(temps.max()), 2),
            }

    if "weather" in df.columns:
        weather_series = df["weather"].fillna("").astype(str)
        rain_pct = float(weather_series.str.contains("rain", case=False, regex=False).mean() * 100.0)
        stats["rain_share_pct"] = round(rain_pct, 1)

    return stats
