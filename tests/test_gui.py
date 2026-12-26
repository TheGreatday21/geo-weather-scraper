"""Tests for GUI helpers, withdrawn Tkinter lifecycle, and CLI error exit."""
from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main as cli_main
from gui_app.app import (
    MAX_LOG_LINES,
    WeatherGUI,
    build_open_folder_command,
    format_dataset_snapshot,
    lines_to_trim,
)
from src.config import DEFAULT_LOCATIONS, Settings


class TestGUIHelpersAndCLI(unittest.TestCase):
    def test_lines_to_trim(self) -> None:
        self.assertEqual(lines_to_trim(500, 1000), 0)
        self.assertEqual(lines_to_trim(1000, 1000), 0)
        self.assertEqual(lines_to_trim(1025, 1000), 25)

    def test_build_open_folder_command(self) -> None:
        p = Path("/tmp/weather data")
        self.assertEqual(build_open_folder_command(p, "darwin"), ["open", str(p)])
        self.assertEqual(build_open_folder_command(p, "linux"), ["xdg-open", str(p)])
        self.assertIsNone(build_open_folder_command(p, "win32"))

    def test_format_dataset_snapshot_states(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.csv"
            self.assertEqual(format_dataset_snapshot(missing)["state"], "empty")

            corrupt = Path(td) / "corrupt.csv"
            corrupt.write_text('a,b\n"unterminated\n', encoding="utf-8")
            self.assertEqual(format_dataset_snapshot(corrupt)["state"], "error")

            valid = Path(td) / "valid.csv"
            valid.write_text(
                "timestamp,location,weather,temperature(C),wind_speed(mps),humidity(%),pressure(hPa),feels_like(C),visibility(m),clouds(%)\n"
                "2026-10-01 12:00:00,Seeta,clear sky,26.0,2.0,50,1012,26.0,10000,20\n",
                encoding="utf-8",
            )
            snap = format_dataset_snapshot(valid)
            self.assertEqual(snap["state"], "ready")
            self.assertEqual(snap["records"], "1")
            self.assertEqual(snap["locations"], "1")
            self.assertEqual(snap["latest"], "2026-10-01 12:00:00")

    def test_cli_missing_api_key_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing_env = Path(td) / ".env"
            with patch.dict("os.environ", {"OPENWEATHER_API_KEY": ""}, clear=False):
                code = cli_main.main(["--env-file", str(missing_env)])
            self.assertEqual(code, 1)


class TestWeatherGUISmoke(unittest.TestCase):
    def test_withdrawn_gui_layout_validation_log_cap_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            settings = Settings(
                api_key="dummy_key",
                data_dir=Path(td),
                env_path=env_path,
            )
            handlers_before = len(logging.getLogger().handlers)
            app = WeatherGUI(settings=settings, env_path=env_path)
            app.withdraw()
            try:
                self.assertEqual(app.grid_rowconfigure(4)["weight"], 1)
                self.assertEqual(app.grid_rowconfigure(3)["weight"], 0)
                self.assertEqual(len(logging.getLogger().handlers), handlers_before + 1)

                app._toggle_api_key_visibility()
                self.assertEqual(app.api_key_entry.cget("show"), "")
                self.assertEqual(app.toggle_key_btn.cget("text"), "Hide")

                app.locations_text.delete("1.0", "end")
                app._reset_default_locations()
                restored = [
                    x.strip()
                    for x in app.locations_text.get("1.0", "end").splitlines()
                    if x.strip()
                ]
                self.assertEqual(tuple(restored), DEFAULT_LOCATIONS)

                app.delay_var.set("not-an-int")
                with patch("gui_app.app.messagebox.showerror") as mock_err:
                    self.assertIsNone(app._read_form_settings(require_key=True))
                    mock_err.assert_called_once()

                for i in range(MAX_LOG_LINES + 30):
                    app._append_log(f"2026-10-01 - INFO - line {i}")
                line_count = int(app.log_text.index("end-1c").split(".")[0])
                self.assertLessEqual(line_count, MAX_LOG_LINES)

                app._clear_logs()
                self.assertEqual(app.log_text.get("1.0", "end-1c"), "")
            finally:
                app.destroy()

            self.assertEqual(len(logging.getLogger().handlers), handlers_before)


if __name__ == "__main__":
    unittest.main()
