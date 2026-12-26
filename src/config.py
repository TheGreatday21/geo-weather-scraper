"""
Unified configuration and .env persistence anchored to the repository root.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values, set_key

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_BASE_URL = "https://api.openweathermap.org/data/2.5/weather"
DEFAULT_REQUEST_TIMEOUT = 10
DEFAULT_SCRAPE_DELAY_MINUTES = 5
DEFAULT_NUM_ITERATIONS = 10
DEFAULT_OUTPUT_FILENAME = "weather_data.csv"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

DEFAULT_LOCATIONS: tuple[str, ...] = (
    "Kyaliwajjala, Kampala, UG",
    "Bugujju, Mukono, UG",
    "Seeta, Mukono, UG",
    "Namilyango, Mukono, UG",
    "Kyetume, Mukono, UG",
    "Nakasero, Kampala, UG",
    "Bugembe, Jinja, UG",
)


@dataclass(frozen=True)
class Settings:
    """Validated runtime configuration for the weather data pipeline."""

    api_key: str
    base_url: str = DEFAULT_BASE_URL
    request_timeout: int = DEFAULT_REQUEST_TIMEOUT
    scrape_delay_minutes: int = DEFAULT_SCRAPE_DELAY_MINUTES
    num_iterations: int = DEFAULT_NUM_ITERATIONS
    data_dir: Path = PROJECT_ROOT / "data"
    output_filename: str = DEFAULT_OUTPUT_FILENAME
    locations: tuple[str, ...] = DEFAULT_LOCATIONS
    log_level: str = DEFAULT_LOG_LEVEL
    log_format: str = DEFAULT_LOG_FORMAT
    env_path: Path = PROJECT_ROOT / ".env"

    def __post_init__(self) -> None:
        if self.request_timeout <= 0:
            raise ValueError(f"request_timeout must be > 0, got {self.request_timeout}")
        if self.scrape_delay_minutes < 0:
            raise ValueError(
                f"scrape_delay_minutes must be >= 0, got {self.scrape_delay_minutes}"
            )
        if self.num_iterations < 1:
            raise ValueError(f"num_iterations must be >= 1, got {self.num_iterations}")

        cleaned_locations = tuple(loc.strip() for loc in self.locations if loc and loc.strip())
        if not cleaned_locations:
            raise ValueError("locations must contain at least one non-empty location")
        object.__setattr__(self, "locations", cleaned_locations)

        if not self.output_filename or not self.output_filename.strip():
            raise ValueError("output_filename must be non-empty")

        object.__setattr__(self, "api_key", self.api_key.strip())
        object.__setattr__(self, "base_url", self.base_url.strip() or DEFAULT_BASE_URL)
        object.__setattr__(self, "output_filename", self.output_filename.strip())
        object.__setattr__(self, "data_dir", Path(self.data_dir))
        object.__setattr__(self, "env_path", Path(self.env_path))

    @property
    def output_path(self) -> Path:
        return self.data_dir / self.output_filename

    @property
    def scrape_delay_seconds(self) -> int:
        return self.scrape_delay_minutes * 60

    @property
    def lock_path(self) -> Path:
        return self.data_dir / ".weather_pipeline.lock"

    def require_api_key(self) -> str:
        if not self.api_key:
            raise ValueError(
                f"API key is required. Set OPENWEATHER_API_KEY in {self.env_path} or environment."
            )
        return self.api_key


def parse_locations(raw: str | None) -> tuple[str, ...]:
    """Parse locations from literal '\\n', newline, or ';' separated text."""
    if not raw:
        return DEFAULT_LOCATIONS
    normalized = raw.replace("\\n", "\n").replace(";", "\n")
    locations = tuple(item.strip() for item in normalized.splitlines() if item.strip())
    return locations or DEFAULT_LOCATIONS


def _parse_int(key: str, raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {key}: {raw!r}") from exc


def load_settings(
    env_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
    *,
    require_api_key: bool = False,
) -> Settings:
    """Load settings from .env overlaid with environment variables without mutating os.environ."""
    resolved_env_path = Path(env_path) if env_path is not None else PROJECT_ROOT / ".env"
    file_values: dict[str, str] = {}
    if resolved_env_path.exists():
        for key, value in dotenv_values(resolved_env_path).items():
            if value is not None:
                file_values[key] = value

    env_source = os.environ if environ is None else environ
    merged: dict[str, str] = dict(file_values)
    for key, value in env_source.items():
        if value is not None:
            merged[key] = value

    raw_data_dir = merged.get("DATA_DIR", "").strip()
    data_dir = Path(raw_data_dir) if raw_data_dir else PROJECT_ROOT / "data"

    settings = Settings(
        api_key=merged.get("OPENWEATHER_API_KEY", ""),
        base_url=merged.get("OPENWEATHER_BASE_URL") or DEFAULT_BASE_URL,
        request_timeout=_parse_int(
            "REQUEST_TIMEOUT", merged.get("REQUEST_TIMEOUT"), DEFAULT_REQUEST_TIMEOUT
        ),
        scrape_delay_minutes=_parse_int(
            "SCRAPE_DELAY_MINUTES",
            merged.get("SCRAPE_DELAY_MINUTES"),
            DEFAULT_SCRAPE_DELAY_MINUTES,
        ),
        num_iterations=_parse_int(
            "NUM_ITERATIONS", merged.get("NUM_ITERATIONS"), DEFAULT_NUM_ITERATIONS
        ),
        data_dir=data_dir,
        output_filename=merged.get("OUTPUT_FILENAME") or DEFAULT_OUTPUT_FILENAME,
        locations=parse_locations(merged.get("LOCATIONS")),
        log_level=(merged.get("LOG_LEVEL") or DEFAULT_LOG_LEVEL).upper(),
        log_format=merged.get("LOG_FORMAT") or DEFAULT_LOG_FORMAT,
        env_path=resolved_env_path,
    )
    if require_api_key:
        settings.require_api_key()
    return settings


def save_env_settings(settings: Settings, env_path: Path | None = None) -> Path:
    """Persist user-editable settings to the .env file while preserving other entries."""
    target = Path(env_path) if env_path is not None else settings.env_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_text("", encoding="utf-8")

    entries = (
        ("OPENWEATHER_API_KEY", settings.api_key),
        ("SCRAPE_DELAY_MINUTES", str(settings.scrape_delay_minutes)),
        ("NUM_ITERATIONS", str(settings.num_iterations)),
        ("LOCATIONS", "\\n".join(settings.locations)),
    )
    for key, value in entries:
        set_key(str(target), key, value, quote_mode="auto")
    return target
