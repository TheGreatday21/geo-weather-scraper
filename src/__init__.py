"""
Public package exports for the geo-weather scraper pipeline.
"""
from .analytics import (
    correlation_matrix,
    dataset_overview,
    diurnal_profile,
    location_comparison,
    monthly_trends,
    prepare_dataset,
)
from .config import (
    DEFAULT_LOCATIONS,
    PROJECT_ROOT,
    Settings,
    load_settings,
    parse_locations,
    save_env_settings,
)
from .logging_utils import RedactingFormatter, configure_logging, redact_secrets, remove_handlers
from .pipeline import IterationProgress, RunResult, run_pipeline
from .schema import (
    COLUMNS,
    WeatherRecord,
    parse_openweather_payload,
    records_to_dataframe,
    summarize_dataframe,
)
from .scraper import EAT, ErrorKind, FetchBatchResult, FetchError, FetchFailure, WeatherFetcher
from .storage import WeatherStorage

__all__ = [
    "COLUMNS",
    "DEFAULT_LOCATIONS",
    "EAT",
    "ErrorKind",
    "FetchBatchResult",
    "FetchError",
    "FetchFailure",
    "IterationProgress",
    "PROJECT_ROOT",
    "RedactingFormatter",
    "RunResult",
    "Settings",
    "WeatherFetcher",
    "WeatherRecord",
    "WeatherStorage",
    "configure_logging",
    "correlation_matrix",
    "dataset_overview",
    "diurnal_profile",
    "load_settings",
    "location_comparison",
    "monthly_trends",
    "parse_locations",
    "parse_openweather_payload",
    "prepare_dataset",
    "records_to_dataframe",
    "redact_secrets",
    "remove_handlers",
    "run_pipeline",
    "save_env_settings",
    "summarize_dataframe",
]
