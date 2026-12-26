"""Seam-level tests for WeatherFetcher using fake transport and fixed clock."""
from __future__ import annotations

import unittest
from datetime import datetime
from typing import Any, Mapping

import requests

from src.scraper import EAT, ErrorKind, FetchError, WeatherFetcher


class _FakeResponse:
    def __init__(self, payload: Any = None, *, status_code: int = 200, json_error: Exception | None = None) -> None:
        self._payload = payload
        self.status_code = status_code
        self._json_error = json_error

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            err = requests.exceptions.HTTPError(
                f"{self.status_code} Error for url ?appid=SECRET_KEY",
                response=self,  # type: ignore[arg-type]
            )
            raise err

    def json(self) -> Any:
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class _FakeSession:
    def __init__(self, outcomes: list[Any]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[tuple[str, Mapping[str, Any], float]] = []
        self.closed = False

    def get(self, url: str, *, params: Mapping[str, Any], timeout: float) -> Any:
        self.calls.append((url, params, timeout))
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def close(self) -> None:
        self.closed = True


def _sample_payload(name: str = "Bugujju", temp: float = 25.5) -> dict[str, Any]:
    return {
        "name": name,
        "weather": [{"description": "clear sky"}],
        "main": {"temp": temp, "humidity": 60, "pressure": 1013, "feels_like": 26.0},
        "wind": {"speed": 3.2},
        "visibility": 10000,
        "clouds": {"all": 20},
    }


class TestWeatherFetcher(unittest.TestCase):
    def setUp(self) -> None:
        self.fixed_time = datetime(2026, 11, 5, 13, 15, 0, tzinfo=EAT)
        self.sleeps: list[float] = []

    def test_init_validation(self) -> None:
        with self.assertRaises(ValueError):
            WeatherFetcher("")
        with self.assertRaises(ValueError):
            WeatherFetcher("k", timeout=0)
        with self.assertRaises(ValueError):
            WeatherFetcher("k", max_retries=-1)

    def test_fetch_location_uses_clock_and_preserves_injected_session(self) -> None:
        session = _FakeSession([_FakeResponse(_sample_payload("Seeta", 27.1))])
        with WeatherFetcher(
            "SECRET_KEY",
            session=session,
            clock=lambda: self.fixed_time,
            sleep_fn=self.sleeps.append,
        ) as fetcher:
            record = fetcher.fetch_location("Seeta, Mukono, UG")

        self.assertFalse(session.closed)
        self.assertEqual(record.timestamp, "2026-11-05 13:15:00")
        self.assertEqual(record.location, "Seeta")
        self.assertEqual(record.temperature_c, 27.1)
        self.assertEqual(len(session.calls), 1)

    def test_retries_transient_errors_with_backoff_then_succeeds(self) -> None:
        session = _FakeSession(
            [
                requests.exceptions.Timeout("timed out appid=SECRET_KEY"),
                _FakeResponse(status_code=503),
                _FakeResponse(_sample_payload("Kyetume", 24.0)),
            ]
        )
        fetcher = WeatherFetcher(
            "SECRET_KEY",
            session=session,
            clock=lambda: self.fixed_time,
            max_retries=2,
            retry_backoff_seconds=1.5,
            sleep_fn=self.sleeps.append,
        )
        record = fetcher.fetch_location("Kyetume, Mukono, UG")
        self.assertEqual(record.location, "Kyetume")
        self.assertEqual(self.sleeps, [1.5, 3.0])

    def test_permanent_errors_do_not_retry_and_redact_secret(self) -> None:
        for status, expected_kind in ((401, ErrorKind.AUTH), (404, ErrorKind.NOT_FOUND)):
            with self.subTest(status=status):
                session = _FakeSession([_FakeResponse(status_code=status)])
                fetcher = WeatherFetcher(
                    "SECRET_KEY",
                    session=session,
                    clock=lambda: self.fixed_time,
                    max_retries=2,
                    sleep_fn=self.sleeps.append,
                )
                with self.assertRaises(FetchError) as ctx:
                    fetcher.fetch_location("Unknown, UG")
                self.assertEqual(ctx.exception.failure.kind, expected_kind)
                self.assertFalse(ctx.exception.failure.retryable)
                self.assertNotIn("SECRET_KEY", ctx.exception.failure.message)
                self.assertEqual(len(session.calls), 1)

    def test_network_error_redacts_secret_after_exhausting_retries(self) -> None:
        session = _FakeSession(
            [
                requests.exceptions.ConnectionError("Max retries exceeded ?appid=SECRET_KEY"),
                requests.exceptions.ConnectionError("Max retries exceeded ?appid=SECRET_KEY"),
            ]
        )
        fetcher = WeatherFetcher(
            "SECRET_KEY",
            session=session,
            max_retries=1,
            retry_backoff_seconds=0.5,
            sleep_fn=self.sleeps.append,
        )
        with self.assertRaises(FetchError) as ctx:
            fetcher.fetch_location("Bugembe, Jinja, UG")
        self.assertEqual(ctx.exception.failure.kind, ErrorKind.NETWORK)
        self.assertNotIn("SECRET_KEY", ctx.exception.failure.message)
        self.assertIn("appid=<REDACTED>", ctx.exception.failure.message)
        self.assertEqual(len(session.calls), 2)

    def test_fetch_locations_logs_each_failure_once_and_skips_blanks(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(_sample_payload("Bugujju", 23.0)),
                _FakeResponse(status_code=404),
            ]
        )
        fetcher = WeatherFetcher("SECRET_KEY", session=session, max_retries=0)
        with self.assertLogs("src.scraper", level="WARNING") as logs:
            batch = fetcher.fetch_locations(["   ", "Bugujju, Mukono, UG", "Missing, UG"])

        self.assertEqual(len(batch.records), 1)
        self.assertEqual(len(batch.failures), 1)
        failure_logs = [line for line in logs.output if "Missing, UG" in line]
        self.assertEqual(len(failure_logs), 1)
        self.assertNotIn("SECRET_KEY", failure_logs[0])


if __name__ == "__main__":
    unittest.main()
