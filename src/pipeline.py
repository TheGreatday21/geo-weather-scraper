"""
Shared collection pipeline runner used by the CLI, GUI, and tests.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Literal

from .config import Settings
from .schema import WeatherRecord, records_to_dataframe, summarize_dataframe
from .scraper import ErrorKind, FetchFailure, WeatherFetcher
from .storage import WeatherStorage

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

RunStatus = Literal["completed", "stopped", "failed", "locked"]


@dataclass(frozen=True)
class IterationProgress:
    iteration: int
    total_iterations: int
    collected: int
    saved: int
    failures: tuple[FetchFailure, ...]


@dataclass(frozen=True)
class RunResult:
    status: RunStatus
    iterations_completed: int
    records_collected: int
    records_saved: int
    failures: tuple[FetchFailure, ...]
    summary: dict[str, Any]
    output_path: Path
    error: str | None = None

    @property
    def exit_code(self) -> int:
        if self.status in ("completed", "stopped"):
            return 0
        if self.status == "locked":
            return 2
        return 1


@contextmanager
def _acquire_run_lock(lock_path: Path) -> Iterator[bool]:
    if fcntl is None:
        yield True
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


@contextmanager
def _resolve_fetcher(settings: Settings, fetcher: WeatherFetcher | None) -> Iterator[WeatherFetcher]:
    if fetcher is not None:
        yield fetcher
        return
    with WeatherFetcher(
        api_key=settings.require_api_key(),
        base_url=settings.base_url,
        timeout=settings.request_timeout,
    ) as owned:
        yield owned


def _wait_between_iterations(
    delay_seconds: int,
    stop_event: threading.Event | None,
    sleep_fn: Callable[[float], None] | None,
) -> None:
    if stop_event is not None:
        stop_event.wait(timeout=delay_seconds)
    elif sleep_fn is not None:
        sleep_fn(delay_seconds)
    else:
        time.sleep(delay_seconds)


def run_pipeline(
    settings: Settings,
    *,
    fetcher: WeatherFetcher | None = None,
    storage: WeatherStorage | None = None,
    stop_event: threading.Event | None = None,
    on_progress: Callable[[IterationProgress], None] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    use_lock: bool = True,
) -> RunResult:
    """Run the weather collection loop with per-iteration flushing and overlap protection."""
    active_storage = storage if storage is not None else WeatherStorage(settings.output_path)

    def _execute() -> RunResult:
        all_records: list[WeatherRecord] = []
        all_failures: list[FetchFailure] = []
        iterations_completed = 0
        total_saved = 0
        status: RunStatus = "completed"
        error: str | None = None

        logger.info(
            "Starting weather data pipeline (%d iterations, %d locations)",
            settings.num_iterations,
            len(settings.locations),
        )

        try:
            with _resolve_fetcher(settings, fetcher) as active_fetcher:
                for iteration in range(1, settings.num_iterations + 1):
                    if stop_event is not None and stop_event.is_set():
                        logger.info("Stop requested; ending collection run.")
                        status = "stopped"
                        break

                    logger.info("Reading %d of %d", iteration, settings.num_iterations)
                    batch = active_fetcher.fetch_locations(settings.locations)
                    iterations_completed += 1
                    all_failures.extend(batch.failures)

                    saved_now = 0
                    if batch.records:
                        all_records.extend(batch.records)
                        saved_now = active_storage.append_records(batch.records)
                        total_saved += saved_now
                        logger.info(
                            "Collected %d records (saved %d)", len(batch.records), saved_now
                        )
                    else:
                        logger.warning("No data collected in iteration %d", iteration)

                    if on_progress is not None:
                        on_progress(
                            IterationProgress(
                                iteration=iteration,
                                total_iterations=settings.num_iterations,
                                collected=len(batch.records),
                                saved=saved_now,
                                failures=tuple(batch.failures),
                            )
                        )

                    if (
                        not batch.records
                        and batch.failures
                        and all(failure.kind == ErrorKind.AUTH for failure in batch.failures)
                    ):
                        status = "failed"
                        error = "Authentication failed (check OPENWEATHER_API_KEY)"
                        logger.error(error)
                        break

                    has_next = iteration < settings.num_iterations
                    if has_next and settings.scrape_delay_seconds > 0:
                        logger.info(
                            "Waiting %d minute(s) before next reading...",
                            settings.scrape_delay_minutes,
                        )
                        _wait_between_iterations(
                            settings.scrape_delay_seconds, stop_event, sleep_fn
                        )
        except KeyboardInterrupt:
            logger.info("Pipeline interrupted; prior iterations are already saved.")
            status = "stopped"
        except (OSError, ValueError) as exc:
            logger.error("Pipeline failed: %s", exc)
            status = "failed"
            error = str(exc)

        summary = summarize_dataframe(records_to_dataframe(all_records))
        if summary:
            logger.info("Summary: %s", summary)

        if status == "completed" and total_saved == 0:
            status = "failed"
            error = "No weather data was collected"
            logger.error(error)
        elif status == "completed":
            logger.info(
                "Weather data pipeline completed (%d records saved to %s)",
                total_saved,
                active_storage.filepath,
            )

        return RunResult(
            status=status,
            iterations_completed=iterations_completed,
            records_collected=len(all_records),
            records_saved=total_saved,
            failures=tuple(all_failures),
            summary=summary,
            output_path=active_storage.filepath,
            error=error,
        )

    if not use_lock:
        return _execute()

    with _acquire_run_lock(settings.lock_path) as acquired:
        if not acquired:
            message = "Another collection run is already active"
            logger.warning("%s (lock: %s)", message, settings.lock_path)
            return RunResult(
                status="locked",
                iterations_completed=0,
                records_collected=0,
                records_saved=0,
                failures=(),
                summary={},
                output_path=active_storage.filepath,
                error=message,
            )
        return _execute()
