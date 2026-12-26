"""
Deep weather fetcher module with injectable transport/clock seams and secret redaction.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Mapping, Protocol, Sequence

import requests

from .config import DEFAULT_BASE_URL, DEFAULT_REQUEST_TIMEOUT
from .logging_utils import redact_secrets
from .schema import WeatherRecord, parse_openweather_payload

logger = logging.getLogger(__name__)

# East African Time (UTC+3)
EAT = timezone(timedelta(hours=3))


class ErrorKind(str, Enum):
    TIMEOUT = "timeout"
    NETWORK = "network"
    AUTH = "auth"
    NOT_FOUND = "not_found"
    RATE_LIMIT = "rate_limit"
    HTTP = "http"
    INVALID_PAYLOAD = "invalid_payload"


@dataclass(frozen=True)
class FetchFailure:
    location: str
    kind: ErrorKind
    message: str
    retryable: bool
    status_code: int | None = None


class FetchError(Exception):
    """Typed, redacted failure raised when fetching a single location fails."""

    def __init__(self, failure: FetchFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure


@dataclass(frozen=True)
class FetchBatchResult:
    records: list[WeatherRecord]
    failures: list[FetchFailure]


class HttpTransport(Protocol):
    def get(self, url: str, *, params: Mapping[str, Any], timeout: float) -> Any: ...


def _default_clock() -> datetime:
    return datetime.now(EAT)


def _classify_status(status_code: int) -> tuple[ErrorKind, bool]:
    if status_code in (401, 403):
        return ErrorKind.AUTH, False
    if status_code == 404:
        return ErrorKind.NOT_FOUND, False
    if status_code == 429:
        return ErrorKind.RATE_LIMIT, True
    if 500 <= status_code < 600:
        return ErrorKind.HTTP, True
    return ErrorKind.HTTP, False


class WeatherFetcher:
    """Fetches and normalizes current weather observations from OpenWeatherMap."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        session: HttpTransport | None = None,
        clock: Callable[[], datetime] | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("API key is required. Set OPENWEATHER_API_KEY in .env file.")
        if timeout <= 0:
            raise ValueError(f"timeout must be > 0, got {timeout}")
        if max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {max_retries}")

        self._api_key = api_key.strip()
        self._base_url = base_url
        self._timeout = timeout
        self._clock = clock or _default_clock
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleep_fn = sleep_fn
        self._owns_session = session is None
        self._session: HttpTransport = requests.Session() if session is None else session

    def __enter__(self) -> WeatherFetcher:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_session and hasattr(self._session, "close"):
            self._session.close()

    def _redact(self, message: str) -> str:
        return redact_secrets(message, (self._api_key,))

    def _attempt_fetch(self, location: str) -> WeatherRecord:
        params = {"q": location, "appid": self._api_key, "units": "metric"}
        response: Any = None
        try:
            response = self._session.get(
                self._base_url,
                params=params,
                timeout=self._timeout,
            )
            response.raise_for_status()
        except requests.exceptions.Timeout as exc:
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=ErrorKind.TIMEOUT,
                    message=self._redact(f"Request timed out: {exc}"),
                    retryable=True,
                )
            ) from exc
        except requests.exceptions.HTTPError as exc:
            status_code = getattr(exc.response, "status_code", None)
            if status_code is None and response is not None:
                status_code = getattr(response, "status_code", None)
            if isinstance(status_code, int):
                kind, retryable = _classify_status(status_code)
            else:
                kind, retryable = ErrorKind.HTTP, False
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=kind,
                    message=self._redact(f"HTTP error: {exc}"),
                    retryable=retryable,
                    status_code=status_code if isinstance(status_code, int) else None,
                )
            ) from exc
        except requests.exceptions.RequestException as exc:
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=ErrorKind.NETWORK,
                    message=self._redact(f"Network error: {exc}"),
                    retryable=True,
                )
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=ErrorKind.INVALID_PAYLOAD,
                    message=self._redact(f"Invalid JSON response: {exc}"),
                    retryable=False,
                )
            ) from exc

        timestamp = self._clock().strftime("%Y-%m-%d %H:%M:%S")
        try:
            return parse_openweather_payload(payload, timestamp=timestamp)
        except ValueError as exc:
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=ErrorKind.INVALID_PAYLOAD,
                    message=self._redact(f"Invalid weather payload: {exc}"),
                    retryable=False,
                )
            ) from exc

    def fetch_location(self, location: str) -> WeatherRecord:
        """Fetch and normalize weather for one location, retrying transient errors."""
        if not location or not location.strip():
            raise FetchError(
                FetchFailure(
                    location=location,
                    kind=ErrorKind.INVALID_PAYLOAD,
                    message="Location name must be non-empty",
                    retryable=False,
                )
            )

        target = location.strip()
        for attempt in range(self._max_retries + 1):
            try:
                return self._attempt_fetch(target)
            except FetchError as exc:
                if not exc.failure.retryable or attempt >= self._max_retries:
                    raise
                delay = self._retry_backoff_seconds * (2**attempt)
                if delay > 0:
                    self._sleep_fn(delay)

        raise RuntimeError("unreachable")

    def fetch_locations(self, locations: Sequence[str]) -> FetchBatchResult:
        """Fetch observations for multiple locations, logging each failure once."""
        records: list[WeatherRecord] = []
        failures: list[FetchFailure] = []

        for raw_location in locations:
            location = raw_location.strip() if isinstance(raw_location, str) else ""
            if not location:
                logger.warning("Skipping empty location entry")
                continue

            try:
                record = self.fetch_location(location)
            except FetchError as exc:
                failures.append(exc.failure)
                logger.error(
                    "Failed to fetch %s [%s]: %s",
                    location,
                    exc.failure.kind.value,
                    exc.failure.message,
                )
                continue

            records.append(record)
            logger.info("Weather data for %s fetched successfully", record.location)

        return FetchBatchResult(records=records, failures=failures)
