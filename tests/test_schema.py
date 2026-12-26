"""Tests for the canonical weather record schema and summary stats."""
from __future__ import annotations

import math
import unittest

import pandas as pd

from src.schema import (
    COLUMNS,
    parse_openweather_payload,
    records_to_dataframe,
    summarize_dataframe,
)


class TestSchema(unittest.TestCase):
    def test_parse_valid_payload(self) -> None:
        record = parse_openweather_payload(
            {
                "name": "Seeta",
                "weather": [{"description": "light rain"}],
                "main": {"temp": 24.5, "humidity": 70, "pressure": 1012, "feels_like": 25.0},
                "wind": {"speed": 2.4},
                "visibility": 10000,
                "clouds": {"all": 80},
            },
            timestamp="2026-10-01 12:00:00",
        )
        self.assertEqual(tuple(record.to_row().keys()), COLUMNS)
        self.assertEqual(record.location, "Seeta")
        self.assertEqual(record.weather, "light rain")
        self.assertEqual(record.temperature_c, 24.5)

    def test_parse_handles_empty_weather_list_and_none_sections(self) -> None:
        record = parse_openweather_payload(
            {
                "name": "Bugujju",
                "weather": [],
                "main": {"temp": 20},
                "wind": None,
                "clouds": None,
            },
            timestamp="2026-10-01 08:00:00",
        )
        self.assertIsNone(record.weather)
        self.assertIsNone(record.wind_speed_mps)
        self.assertIsNone(record.clouds_pct)
        self.assertEqual(record.temperature_c, 20.0)

    def test_parse_rejects_invalid_payloads(self) -> None:
        bad_cases = [
            ("not-a-dict", "2026-10-01 12:00:00"),
            ({"name": "Seeta", "main": {"temp": 22.0}}, "not-a-timestamp"),
            ({"name": "   ", "main": {"temp": 22.0}}, "2026-10-01 12:00:00"),
            ({"name": "Seeta", "main": {}}, "2026-10-01 12:00:00"),
            ({"name": "Seeta", "main": {"temp": True}}, "2026-10-01 12:00:00"),
            ({"name": "Seeta", "main": {"temp": math.nan}}, "2026-10-01 12:00:00"),
            ({"name": "Seeta", "main": {"temp": math.inf}}, "2026-10-01 12:00:00"),
        ]
        for payload, ts in bad_cases:
            with self.subTest(payload=payload, ts=ts):
                with self.assertRaises(ValueError):
                    parse_openweather_payload(payload, timestamp=ts)  # type: ignore[arg-type]

    def test_records_to_dataframe_preserves_columns(self) -> None:
        empty = records_to_dataframe([])
        self.assertTrue(empty.empty)
        self.assertEqual(tuple(empty.columns), COLUMNS)

    def test_summarize_dataframe_returns_plain_scalars_and_chronological_dates(self) -> None:
        self.assertEqual(summarize_dataframe(pd.DataFrame()), {})
        df = pd.DataFrame(
            [
                {"timestamp": "2026-10-02 12:00:00", "location": "Seeta", "weather": "clear sky", "temperature(C)": 28.0},
                {"timestamp": "2026-02-01 09:00:00", "location": "Bugujju", "weather": "light rain", "temperature(C)": 20.0},
            ]
        )
        summary = summarize_dataframe(df)
        self.assertEqual(summary["total_records"], 2)
        self.assertEqual(summary["unique_locations"], 2)
        self.assertEqual(summary["date_range"], {"start": "2026-02-01 09:00:00", "end": "2026-10-02 12:00:00"})
        self.assertIs(type(summary["temperature"]["mean"]), float)
        self.assertEqual(summary["temperature"], {"mean": 24.0, "min": 20.0, "max": 28.0})
        self.assertEqual(summary["rain_share_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()
