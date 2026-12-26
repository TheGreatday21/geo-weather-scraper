"""Tests for unified settings loading, validation, and .env persistence."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from src.config import (
    DEFAULT_LOCATIONS,
    DEFAULT_SCRAPE_DELAY_MINUTES,
    Settings,
    load_settings,
    parse_locations,
    save_env_settings,
)


class TestConfig(unittest.TestCase):
    def test_load_defaults_without_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / ".env"
            settings = load_settings(env_path=missing, environ={})
            self.assertEqual(settings.api_key, "")
            self.assertEqual(settings.scrape_delay_minutes, DEFAULT_SCRAPE_DELAY_MINUTES)
            self.assertEqual(settings.locations, DEFAULT_LOCATIONS)
            self.assertEqual(settings.env_path, missing)

    def test_environ_overrides_env_file_without_mutating_os_environ(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            env_path.write_text(
                "OPENWEATHER_API_KEY=from_file\nSCRAPE_DELAY_MINUTES=8\nLOCATIONS=Seeta, Mukono, UG;Bugujju, Mukono, UG\n",
                encoding="utf-8",
            )
            sentinel = "TEST_GEO_WEATHER_SENTINEL"
            before = os.environ.copy()
            settings = load_settings(
                env_path=env_path,
                environ={"OPENWEATHER_API_KEY": "from_env", sentinel: "1"},
            )
            self.assertEqual(settings.api_key, "from_env")
            self.assertEqual(settings.scrape_delay_minutes, 8)
            self.assertEqual(settings.locations, ("Seeta, Mukono, UG", "Bugujju, Mukono, UG"))
            self.assertEqual(os.environ, before)

    def test_parse_locations_supports_escaped_newlines_and_semicolons(self) -> None:
        self.assertEqual(parse_locations(None), DEFAULT_LOCATIONS)
        self.assertEqual(parse_locations("   "), DEFAULT_LOCATIONS)
        self.assertEqual(parse_locations("A\\nB\nC; D"), ("A", "B", "C", "D"))

    def test_invalid_integer_raises_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError, "NUM_ITERATIONS"):
                load_settings(env_path=Path(td) / ".env", environ={"NUM_ITERATIONS": "abc"})

    def test_settings_validation(self) -> None:
        with self.assertRaises(ValueError):
            Settings(api_key="k", request_timeout=0)
        with self.assertRaises(ValueError):
            Settings(api_key="k", scrape_delay_minutes=-1)
        with self.assertRaises(ValueError):
            Settings(api_key="k", num_iterations=0)
        with self.assertRaises(ValueError):
            Settings(api_key="k", locations=("   ",))
        with self.assertRaises(ValueError):
            Settings(api_key="k", output_filename=" ")
        with self.assertRaises(ValueError):
            Settings(api_key="   ").require_api_key()

    def test_save_env_settings_round_trips_and_preserves_comments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            env_path.write_text("# header comment\nCUSTOM_FLAG=true\n", encoding="utf-8")
            original = Settings(
                api_key="secret_abc",
                scrape_delay_minutes=3,
                num_iterations=12,
                locations=("Seeta, Mukono, UG", "Bugembe, Jinja, UG"),
                env_path=env_path,
            )
            save_env_settings(original)
            raw = env_path.read_text(encoding="utf-8")
            self.assertIn("# header comment", raw)
            self.assertIn("CUSTOM_FLAG=true", raw)

            loaded = load_settings(env_path=env_path, environ={})
            self.assertEqual(loaded.api_key, "secret_abc")
            self.assertEqual(loaded.scrape_delay_minutes, 3)
            self.assertEqual(loaded.num_iterations, 12)
            self.assertEqual(loaded.locations, ("Seeta, Mukono, UG", "Bugembe, Jinja, UG"))


if __name__ == "__main__":
    unittest.main()
