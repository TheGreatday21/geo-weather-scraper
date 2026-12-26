"""Tests for lock-protected, honest CSV WeatherStorage."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.schema import COLUMNS, WeatherRecord
from src.storage import WeatherStorage


def _record(location: str = "Seeta", temp: float = 25.0) -> WeatherRecord:
    return WeatherRecord(
        timestamp="2026-10-01 12:00:00",
        location=location,
        weather="broken clouds",
        temperature_c=temp,
        wind_speed_mps=2.0,
        humidity_pct=55,
        pressure_hpa=1012,
        feels_like_c=25.5,
        visibility_m=10000,
        clouds_pct=60,
    )


class TestWeatherStorage(unittest.TestCase):
    def test_init_has_no_mkdir_side_effect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            nested = Path(td) / "new_dir" / "weather.csv"
            WeatherStorage(nested)
            self.assertFalse(nested.parent.exists())

    def test_append_empty_does_not_create_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "weather.csv"
            self.assertEqual(WeatherStorage(target).append_records([]), 0)
            self.assertFalse(target.exists())

    def test_append_writes_header_on_zero_byte_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "weather.csv"
            target.write_text("", encoding="utf-8")
            storage = WeatherStorage(target)
            self.assertEqual(storage.append_records([_record("Bugujju")]), 1)
            df = storage.load()
            self.assertEqual(len(df), 1)
            self.assertEqual(tuple(df.columns), COLUMNS)

    def test_append_aligns_permuted_existing_header(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "weather.csv"
            reversed_cols = list(reversed(COLUMNS))
            pd.DataFrame(columns=reversed_cols).to_csv(target, index=False)
            storage = WeatherStorage(target)
            storage.append_records([_record("Kyetume", 22.5)])
            df = storage.load()
            self.assertEqual(list(df.columns), reversed_cols)
            self.assertEqual(df.loc[0, "location"], "Kyetume")
            self.assertEqual(df.loc[0, "temperature(C)"], 22.5)

    def test_append_raises_on_header_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "weather.csv"
            target.write_text("bad_col,other_col\n1,2\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "CSV header mismatch"):
                WeatherStorage(target).append_records([_record()])

    def test_load_distinguishes_missing_empty_and_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.csv"
            with self.assertRaises(FileNotFoundError):
                WeatherStorage(missing).load()

            empty_df = WeatherStorage(missing).load(missing_ok=True)
            self.assertTrue(empty_df.empty)
            self.assertEqual(tuple(empty_df.columns), COLUMNS)

            zero_byte = Path(td) / "zero.csv"
            zero_byte.write_text("", encoding="utf-8")
            self.assertTrue(WeatherStorage(zero_byte).load().empty)

            corrupt = Path(td) / "corrupt.csv"
            corrupt.write_text('a,b\n"unterminated\n', encoding="utf-8")
            with self.assertRaises(pd.errors.ParserError):
                WeatherStorage(corrupt).load()


if __name__ == "__main__":
    unittest.main()
