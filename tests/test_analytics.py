"""Tests for exploratory weather analytics helpers."""
from __future__ import annotations

import unittest

import pandas as pd

from src.analytics import (
    build_insights_markdown,
    correlation_matrix,
    dataset_overview,
    diurnal_profile,
    location_comparison,
    monthly_trends,
    prepare_dataset,
)


def _fixture_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"timestamp": "2026-02-01 08:00:00", "location": "Seeta", "weather": "light rain", "temperature(C)": 19.0, "wind_speed(mps)": 1.0, "humidity(%)": 85, "pressure(hPa)": 1015, "feels_like(C)": 19.2, "visibility(m)": 8000, "clouds(%)": 90},
            {"timestamp": "2026-02-01 08:00:00", "location": "Seeta", "weather": "light rain", "temperature(C)": 19.0, "wind_speed(mps)": 1.0, "humidity(%)": 85, "pressure(hPa)": 1015, "feels_like(C)": 19.2, "visibility(m)": 8000, "clouds(%)": 90},
            {"timestamp": "2026-02-01 12:00:00", "location": "Seeta", "weather": "clear sky", "temperature(C)": 27.0, "wind_speed(mps)": 2.5, "humidity(%)": 45, "pressure(hPa)": 1010, "feels_like(C)": 27.1, "visibility(m)": 10000, "clouds(%)": 10},
            {"timestamp": "2026-04-01 12:00:00", "location": "Bugembe", "weather": "broken clouds", "temperature(C)": 29.0, "wind_speed(mps)": 3.0, "humidity(%)": 40, "pressure(hPa)": 1009, "feels_like(C)": 29.0, "visibility(m)": 10000, "clouds(%)": 50},
            {"timestamp": "2026-04-01 13:00:00", "location": "Bugembe", "weather": "scattered clouds", "temperature(C)": 30.0, "wind_speed(mps)": 3.5, "humidity(%)": 38, "pressure(hPa)": 1008, "feels_like(C)": 29.8, "visibility(m)": 10000, "clouds(%)": 40},
            {"timestamp": "2026-04-01 12:00:00", "location": "LegacyTown", "weather": "overcast clouds", "temperature(C)": 18.0, "wind_speed(mps)": 1.2, "humidity(%)": 80, "pressure(hPa)": 1014, "feels_like(C)": 18.0, "visibility(m)": 10000, "clouds(%)": 100},
        ]
    )


class TestAnalytics(unittest.TestCase):
    def test_prepare_dataset_handles_empty_and_deduplicates(self) -> None:
        self.assertTrue(prepare_dataset(pd.DataFrame()).empty)
        raw = _fixture_df()
        raw_len = len(raw)
        prepared = prepare_dataset(raw, core_min_records=2)
        self.assertEqual(len(raw), raw_len)
        self.assertEqual(len(prepared), 5)
        self.assertEqual(set(prepared.loc[prepared["is_core_location"], "location"]), {"Seeta", "Bugembe"})
        self.assertEqual(int(prepared["is_rain"].sum()), 1)

    def test_overview_detects_missing_months_and_duplicates(self) -> None:
        overview = dataset_overview(_fixture_df())
        self.assertEqual(overview["raw_records"], 6)
        self.assertEqual(overview["clean_records"], 5)
        self.assertEqual(overview["duplicates_removed"], 1)
        self.assertEqual(overview["missing_months"], ["2026-03"])

    def test_trends_comparison_diurnal_corr_and_markdown(self) -> None:
        raw = _fixture_df()
        prepared = prepare_dataset(raw, core_min_records=2)
        raw_monthly = monthly_trends(prepared, core_only=True, midday_only=False)
        mid_monthly = monthly_trends(prepared, core_only=True, midday_only=True)
        self.assertEqual(raw_monthly.loc["2026-02", "mean_temp_c"], 23.0)
        self.assertEqual(mid_monthly.loc["2026-02", "mean_temp_c"], 27.0)

        locs = location_comparison(prepared, core_only=True, midday_only=True)
        self.assertEqual(list(locs.index), ["Bugembe", "Seeta"])

        diurnal = diurnal_profile(prepared, core_only=True, min_obs=1)
        self.assertIn(12, diurnal.index)

        corr = correlation_matrix(prepared, core_only=True)
        self.assertLess(corr.loc["temperature(C)", "humidity(%)"], -0.9)

        md = build_insights_markdown(raw, core_min_records=2)
        self.assertIn("# Weather Data Insights", md)
        self.assertIn("2026-03", md)
        self.assertIn("Bugembe", md)


if __name__ == "__main__":
    unittest.main()
