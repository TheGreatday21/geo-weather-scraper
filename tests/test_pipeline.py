"""Tests for the shared pipeline runner."""
from __future__ import annotations

import fcntl
import tempfile
import threading
import unittest
from pathlib import Path

from src.config import Settings
from src.pipeline import IterationProgress, run_pipeline
from src.schema import WeatherRecord
from src.scraper import ErrorKind, FetchBatchResult, FetchFailure
from src.storage import WeatherStorage


def _record(location: str, ts: str, temp: float = 25.0) -> WeatherRecord:
    return WeatherRecord(
        timestamp=ts,
        location=location,
        weather="clear sky",
        temperature_c=temp,
        wind_speed_mps=1.5,
        humidity_pct=50,
        pressure_hpa=1013,
        feels_like_c=temp,
        visibility_m=10000,
        clouds_pct=10,
    )


class _StubFetcher:
    def __init__(self, batches: list[FetchBatchResult | BaseException]) -> None:
        self._batches = list(batches)
        self.calls = 0

    def fetch_locations(self, _locations: tuple[str, ...]) -> FetchBatchResult:
        self.calls += 1
        item = self._batches.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class TestPipeline(unittest.TestCase):
    def _settings(self, td: str, *, iterations: int = 2, delay: int = 1) -> Settings:
        return Settings(
            api_key="test_key",
            data_dir=Path(td),
            num_iterations=iterations,
            scrape_delay_minutes=delay,
            locations=("Seeta, Mukono, UG",),
            env_path=Path(td) / ".env",
        )

    def test_flushes_each_iteration_and_skips_wait_after_last(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=2, delay=5)
            storage = WeatherStorage(settings.output_path)
            observed_rows_on_progress: list[int] = []
            sleeps: list[float] = []

            def _on_progress(progress: IterationProgress) -> None:
                observed_rows_on_progress.append(len(storage.load()))
                self.assertEqual(progress.saved, 1)

            fetcher = _StubFetcher(
                [
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:00:00")], []),
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:05:00")], []),
                ]
            )
            result = run_pipeline(
                settings,
                fetcher=fetcher,  # type: ignore[arg-type]
                storage=storage,
                on_progress=_on_progress,
                sleep_fn=sleeps.append,
            )
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.records_saved, 2)
            self.assertEqual(observed_rows_on_progress, [1, 2])
            self.assertEqual(sleeps, [300])

    def test_delay_zero_skips_wait(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=2, delay=0)
            sleeps: list[float] = []
            fetcher = _StubFetcher(
                [
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:00:00")], []),
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:00:01")], []),
                ]
            )
            result = run_pipeline(
                settings,
                fetcher=fetcher,  # type: ignore[arg-type]
                sleep_fn=sleeps.append,
            )
            self.assertEqual(result.status, "completed")
            self.assertEqual(sleeps, [])

    def test_keyboard_interrupt_keeps_prior_iterations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=3, delay=0)
            fetcher = _StubFetcher(
                [
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:00:00")], []),
                    KeyboardInterrupt(),
                ]
            )
            result = run_pipeline(settings, fetcher=fetcher)  # type: ignore[arg-type]
            self.assertEqual(result.status, "stopped")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.records_saved, 1)
            self.assertEqual(len(WeatherStorage(settings.output_path).load()), 1)

    def test_stop_event_cancels_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=3, delay=5)
            stop_event = threading.Event()

            def _stop_after_first(_progress: IterationProgress) -> None:
                stop_event.set()

            fetcher = _StubFetcher(
                [
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:00:00")], []),
                    FetchBatchResult([_record("Seeta", "2026-10-01 12:05:00")], []),
                ]
            )
            result = run_pipeline(
                settings,
                fetcher=fetcher,  # type: ignore[arg-type]
                stop_event=stop_event,
                on_progress=_stop_after_first,
            )
            self.assertEqual(result.status, "stopped")
            self.assertEqual(result.iterations_completed, 1)
            self.assertEqual(result.records_saved, 1)

    def test_auth_failure_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=5, delay=0)
            failure = FetchFailure("Seeta", ErrorKind.AUTH, "401", False, 401)
            fetcher = _StubFetcher([FetchBatchResult([], [failure])])
            result = run_pipeline(settings, fetcher=fetcher)  # type: ignore[arg-type]
            self.assertEqual(result.status, "failed")
            self.assertEqual(result.exit_code, 1)
            self.assertEqual(fetcher.calls, 1)

    def test_zero_records_returns_failed_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=1, delay=0)
            failure = FetchFailure("Seeta", ErrorKind.NETWORK, "down", True)
            fetcher = _StubFetcher([FetchBatchResult([], [failure])])
            result = run_pipeline(settings, fetcher=fetcher)  # type: ignore[arg-type]
            self.assertEqual(result.status, "failed")
            self.assertEqual(result.exit_code, 1)

    def test_storage_header_error_returns_failed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=1, delay=0)
            settings.output_path.parent.mkdir(parents=True, exist_ok=True)
            settings.output_path.write_text("bad,cols\n1,2\n", encoding="utf-8")
            fetcher = _StubFetcher([FetchBatchResult([_record("Seeta", "2026-10-01 12:00:00")], [])])
            result = run_pipeline(settings, fetcher=fetcher)  # type: ignore[arg-type]
            self.assertEqual(result.status, "failed")
            self.assertEqual(result.exit_code, 1)
            self.assertIn("CSV header mismatch", result.error or "")

    def test_overlap_lock_blocks_second_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            settings = self._settings(td, iterations=1, delay=0)
            settings.lock_path.parent.mkdir(parents=True, exist_ok=True)
            with settings.lock_path.open("a+", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    fetcher = _StubFetcher([])
                    result = run_pipeline(settings, fetcher=fetcher)  # type: ignore[arg-type]
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            self.assertEqual(result.status, "locked")
            self.assertEqual(result.exit_code, 2)
            self.assertEqual(fetcher.calls, 0)


if __name__ == "__main__":
    unittest.main()
