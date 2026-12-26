"""
Desktop GUI for configuring, running, and monitoring the weather data pipeline.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from queue import Empty, Queue
from tkinter import messagebox, ttk

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd  # noqa: E402

from src.config import (  # noqa: E402
    DEFAULT_LOCATIONS,
    Settings,
    load_settings,
    save_env_settings,
)
from src.logging_utils import configure_logging, remove_handlers  # noqa: E402
from src.pipeline import IterationProgress, RunResult, run_pipeline  # noqa: E402
from src.schema import summarize_dataframe  # noqa: E402
from src.storage import WeatherStorage  # noqa: E402

MAX_LOG_LINES = 1000
LOG_POLL_MS = 150

# Theme palette (light surface hierarchy; input borders >= 4.8:1 contrast on white)
CANVAS_BG = "#F8FAFC"
CARD_BG = "#FFFFFF"
SUBTLE_BG = "#F1F5F9"
BORDER_SUBTLE = "#E2E8F0"
INPUT_BORDER = "#64748B"
FOCUS_COLOR = "#0F766E"

TEXT_PRIMARY = "#0F172A"
TEXT_SECONDARY = "#475569"
TEXT_MUTED = "#64748B"

ACCENT = "#0F766E"
ACCENT_HOVER = "#115E59"
ACCENT_PRESSED = "#134E4A"
DISABLED_BG = "#CBD5E1"
DISABLED_FG = "#475569"

DANGER = "#B91C1C"
DANGER_HOVER = "#991B1B"
DANGER_PRESSED = "#7F1D1D"

STATUS_STYLES: dict[str, tuple[str, str, str, str, str]] = {
    "idle": ("Idle", "#64748B", "#F1F5F9", "#334155", "#CBD5E1"),
    "running": ("Running", "#059669", "#ECFDF5", "#065F46", "#A7F3D0"),
    "stopping": ("Stopping", "#D97706", "#FFFBEB", "#92400E", "#FDE68A"),
    "failed": ("Failed", "#DC2626", "#FEF2F2", "#991B1B", "#FECACA"),
    "locked": ("Locked", "#DC2626", "#FEF2F2", "#991B1B", "#FECACA"),
}

LOG_BG = "#0F172A"
LOG_FG = "#E2E8F0"
LOG_INFO_FG = "#E2E8F0"
LOG_WARN_FG = "#FCD34D"
LOG_ERROR_FG = "#FCA5A5"

FONT_FAMILY = "Helvetica Neue" if sys.platform == "darwin" else "TkDefaultFont"
MONO_FAMILY = "Menlo" if sys.platform == "darwin" else "TkFixedFont"


def lines_to_trim(line_count: int, max_lines: int = MAX_LOG_LINES) -> int:
    """Return how many oldest log lines must be dropped to stay within max_lines."""
    if max_lines <= 0:
        return max(0, line_count)
    return max(0, line_count - max_lines)


def build_open_folder_command(path: Path, platform: str | None = None) -> list[str] | None:
    """Build a safe subprocess command to open a folder, or None on Windows (use os.startfile)."""
    target_platform = platform if platform is not None else sys.platform
    if target_platform == "darwin":
        return ["open", str(path)]
    if target_platform.startswith("win"):
        return None
    return ["xdg-open", str(path)]


def format_dataset_snapshot(filepath: Path) -> dict[str, str]:
    """Summarize the on-disk CSV into display-ready strings without throwing on bad files."""
    if not filepath.exists():
        return {
            "records": "0",
            "locations": "0",
            "latest": "No data yet",
            "state": "empty",
        }
    try:
        df = WeatherStorage(filepath).load(missing_ok=True)
    except (OSError, ValueError, pd.errors.ParserError):
        return {
            "records": "—",
            "locations": "—",
            "latest": "Unreadable CSV",
            "state": "error",
        }
    if df.empty:
        return {
            "records": "0",
            "locations": "0",
            "latest": "No data yet",
            "state": "empty",
        }

    stats = summarize_dataframe(df)
    latest = (stats.get("date_range") or {}).get("end") or "—"
    return {
        "records": f"{stats.get('total_records', 0):,}",
        "locations": str(stats.get("unique_locations", 0)),
        "latest": str(latest),
        "state": "ready",
    }


def _classify_log_level(line: str) -> str:
    if " - ERROR - " in line or " - CRITICAL - " in line:
        return "error"
    if " - WARNING - " in line:
        return "warning"
    return "info"


class QueueLogHandler(logging.Handler):
    """Forwards formatted log records from worker threads onto a thread-safe queue."""

    def __init__(self, log_queue: Queue[str]) -> None:
        super().__init__()
        self._queue = log_queue

    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record)
        self._queue.put_nowait(msg)


class WeatherGUI(tk.Tk):
    """Desktop interface driving the shared weather collection pipeline."""

    def __init__(self, *, settings: Settings | None = None, env_path: Path | None = None) -> None:
        super().__init__()
        self._env_path = env_path
        self._settings = settings if settings is not None else load_settings(env_path=env_path)
        self._log_queue: Queue[str] = Queue()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._log_handlers: list[logging.Handler] = []
        self._poll_after_id: str | None = None
        self._closing = False
        self._cleaned_up = False
        self._show_key = False
        self._status_key = "idle"
        self._total_saved_in_run = 0

        self.title("Geo-Weather Scraper")
        self.geometry("980x760")
        self.minsize(860, 660)
        self.configure(bg=CANVAS_BG)

        self._configure_styles()
        self._build_ui()
        self._setup_logging()
        self._refresh_snapshot()
        self._bind_shortcuts()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_after_id = self.after(LOG_POLL_MS, self._poll_logs)

    # ---------------- Styling ----------------
    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("App.TFrame", background=CANVAS_BG)
        style.configure("Card.TFrame", background=CARD_BG)

        style.configure(
            "Title.TLabel",
            background=CANVAS_BG,
            foreground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 19, "bold"),
        )
        style.configure(
            "Subtitle.TLabel",
            background=CANVAS_BG,
            foreground=TEXT_SECONDARY,
            font=(MONO_FAMILY, 10),
        )
        style.configure(
            "SectionTitle.TLabel",
            background=CARD_BG,
            foreground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 12, "bold"),
        )
        style.configure(
            "FieldLabel.TLabel",
            background=CARD_BG,
            foreground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 11),
        )
        style.configure(
            "Hint.TLabel",
            background=CARD_BG,
            foreground=TEXT_MUTED,
            font=(FONT_FAMILY, 10),
        )
        style.configure(
            "MetricLabel.TLabel",
            background=CARD_BG,
            foreground=TEXT_MUTED,
            font=(FONT_FAMILY, 9, "bold"),
        )
        style.configure(
            "MetricValue.TLabel",
            background=CARD_BG,
            foreground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 15, "bold"),
        )
        style.configure(
            "Progress.TLabel",
            background=CANVAS_BG,
            foreground=TEXT_SECONDARY,
            font=(FONT_FAMILY, 10),
        )

        # Inputs: high-contrast border (>= 4.8:1) + teal focus ring
        style.configure(
            "App.TEntry",
            fieldbackground=CARD_BG,
            foreground=TEXT_PRIMARY,
            bordercolor=INPUT_BORDER,
            lightcolor=INPUT_BORDER,
            darkcolor=INPUT_BORDER,
            padding=(8, 6),
        )
        style.map(
            "App.TEntry",
            bordercolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
            lightcolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
            darkcolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
        )
        style.configure(
            "App.TSpinbox",
            fieldbackground=CARD_BG,
            foreground=TEXT_PRIMARY,
            bordercolor=INPUT_BORDER,
            lightcolor=INPUT_BORDER,
            darkcolor=INPUT_BORDER,
            arrowcolor=TEXT_PRIMARY,
            padding=(6, 5),
        )
        style.map(
            "App.TSpinbox",
            bordercolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
            lightcolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
            darkcolor=[("focus", FOCUS_COLOR), ("!focus", INPUT_BORDER)],
        )

        # Primary button
        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="#FFFFFF",
            bordercolor=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            padding=(14, 7),
            font=(FONT_FAMILY, 11, "bold"),
        )
        style.map(
            "Primary.TButton",
            background=[
                ("disabled", DISABLED_BG),
                ("pressed", ACCENT_PRESSED),
                ("active", ACCENT_HOVER),
            ],
            foreground=[("disabled", DISABLED_FG)],
            bordercolor=[
                ("disabled", DISABLED_BG),
                ("focus", TEXT_PRIMARY),
                ("pressed", ACCENT_PRESSED),
                ("active", ACCENT_HOVER),
            ],
            lightcolor=[("disabled", DISABLED_BG), ("active", ACCENT_HOVER)],
            darkcolor=[("disabled", DISABLED_BG), ("active", ACCENT_PRESSED)],
        )

        # Secondary button
        style.configure(
            "Secondary.TButton",
            background=CARD_BG,
            foreground=TEXT_PRIMARY,
            bordercolor=INPUT_BORDER,
            lightcolor=INPUT_BORDER,
            darkcolor=INPUT_BORDER,
            padding=(12, 7),
            font=(FONT_FAMILY, 11),
        )
        style.map(
            "Secondary.TButton",
            background=[
                ("disabled", SUBTLE_BG),
                ("pressed", "#E2E8F0"),
                ("active", SUBTLE_BG),
            ],
            foreground=[("disabled", DISABLED_FG)],
            bordercolor=[("focus", FOCUS_COLOR), ("disabled", BORDER_SUBTLE)],
        )

        # Compact secondary button (card inline actions)
        style.configure(
            "Small.TButton",
            background=CARD_BG,
            foreground=TEXT_PRIMARY,
            bordercolor=INPUT_BORDER,
            lightcolor=INPUT_BORDER,
            darkcolor=INPUT_BORDER,
            padding=(10, 4),
            font=(FONT_FAMILY, 10),
        )
        style.map(
            "Small.TButton",
            background=[
                ("disabled", SUBTLE_BG),
                ("pressed", "#E2E8F0"),
                ("active", SUBTLE_BG),
            ],
            foreground=[("disabled", DISABLED_FG)],
            bordercolor=[("focus", FOCUS_COLOR), ("disabled", BORDER_SUBTLE)],
        )

        # Danger button (Stop)
        style.configure(
            "Danger.TButton",
            background=DANGER,
            foreground="#FFFFFF",
            bordercolor=DANGER,
            lightcolor=DANGER,
            darkcolor=DANGER,
            padding=(14, 7),
            font=(FONT_FAMILY, 11, "bold"),
        )
        style.map(
            "Danger.TButton",
            background=[
                ("disabled", "#E2E8F0"),
                ("pressed", DANGER_PRESSED),
                ("active", DANGER_HOVER),
            ],
            foreground=[("disabled", DISABLED_FG)],
            bordercolor=[
                ("disabled", "#E2E8F0"),
                ("focus", TEXT_PRIMARY),
                ("pressed", DANGER_PRESSED),
                ("active", DANGER_HOVER),
            ],
            lightcolor=[("disabled", "#E2E8F0"), ("active", DANGER_HOVER)],
            darkcolor=[("disabled", "#E2E8F0"), ("active", DANGER_PRESSED)],
        )

        style.configure(
            "Run.Horizontal.TProgressbar",
            troughcolor=BORDER_SUBTLE,
            background=ACCENT,
            bordercolor=BORDER_SUBTLE,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=8,
        )

    def _make_card(self, parent: tk.Misc, *, padding: tuple[int, int] = (16, 12)) -> tuple[tk.Frame, ttk.Frame]:
        shell = tk.Frame(
            parent,
            bg=CARD_BG,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_SUBTLE,
            bd=0,
        )
        inner = ttk.Frame(shell, style="Card.TFrame", padding=padding)
        inner.pack(fill="both", expand=True)
        return shell, inner

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)  # Logs card absorbs extra vertical space

        # Row 0: Header bar
        header = ttk.Frame(self, style="App.TFrame", padding=(16, 16, 16, 8))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        title_col = ttk.Frame(header, style="App.TFrame")
        title_col.grid(row=0, column=0, sticky="w")
        ttk.Label(title_col, text="Geo-Weather Scraper", style="Title.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            title_col,
            text=f"Repository root: {REPO_ROOT}",
            style="Subtitle.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        self.status_pill = tk.Frame(
            header,
            bg=STATUS_STYLES["idle"][2],
            highlightthickness=1,
            highlightbackground="#CBD5E1",
            bd=0,
            padx=10,
            pady=5,
        )
        self.status_pill.grid(row=0, column=1, sticky="e")
        self.status_dot_canvas = tk.Canvas(
            self.status_pill,
            width=10,
            height=10,
            bg=STATUS_STYLES["idle"][2],
            highlightthickness=0,
            bd=0,
        )
        self.status_dot_canvas.pack(side="left", padx=(0, 6))
        self._status_dot_id = self.status_dot_canvas.create_oval(
            1, 1, 9, 9, fill=STATUS_STYLES["idle"][1], outline=""
        )
        self.status_var = tk.StringVar(value="Idle")
        self.status_label = tk.Label(
            self.status_pill,
            textvariable=self.status_var,
            bg=STATUS_STYLES["idle"][2],
            fg=STATUS_STYLES["idle"][3],
            font=(FONT_FAMILY, 10, "bold"),
        )
        self.status_label.pack(side="left")
        self._set_status("idle")

        # Row 1: Dataset snapshot strip
        snapshot_row = ttk.Frame(self, style="App.TFrame", padding=(16, 4, 16, 8))
        snapshot_row.grid(row=1, column=0, sticky="ew")
        for col in range(3):
            snapshot_row.columnconfigure(col, weight=1, uniform="metrics")

        self.records_var = tk.StringVar(value="0")
        self.locations_count_var = tk.StringVar(value="0")
        self.latest_reading_var = tk.StringVar(value="No data yet")

        metrics = (
            ("COLLECTED RECORDS", self.records_var, (0, 6)),
            ("UNIQUE LOCATIONS", self.locations_count_var, (6, 6)),
            ("LATEST READING (EAT)", self.latest_reading_var, (6, 0)),
        )
        for idx, (label_text, var, pad_x) in enumerate(metrics):
            card, inner = self._make_card(snapshot_row, padding=(14, 10))
            card.grid(row=0, column=idx, sticky="ew", padx=pad_x)
            ttk.Label(inner, text=label_text, style="MetricLabel.TLabel").pack(anchor="w")
            ttk.Label(inner, textvariable=var, style="MetricValue.TLabel").pack(
                anchor="w", pady=(2, 0)
            )

        # Row 2: Settings card
        settings_shell, settings = self._make_card(self, padding=(16, 14))
        settings_shell.grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 8))
        settings.columnconfigure(1, weight=1)
        settings.columnconfigure(3, weight=1)

        ttk.Label(settings, text="Configuration", style="SectionTitle.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 10)
        )

        # API key row
        ttk.Label(settings, text="OpenWeather API key", style="FieldLabel.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 12)
        )
        key_frame = ttk.Frame(settings, style="Card.TFrame")
        key_frame.grid(row=1, column=1, columnspan=3, sticky="ew")
        key_frame.columnconfigure(0, weight=1)

        self.api_key_var = tk.StringVar(value=self._settings.api_key)
        self.api_key_entry = ttk.Entry(
            key_frame, textvariable=self.api_key_var, show="•", style="App.TEntry"
        )
        self.api_key_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.toggle_key_btn = ttk.Button(
            key_frame, text="Show", style="Small.TButton", command=self._toggle_api_key_visibility, width=6
        )
        self.toggle_key_btn.grid(row=0, column=1, padx=(0, 8))

        self.save_env_btn = ttk.Button(
            key_frame, text="Save to .env", style="Secondary.TButton", command=self._save_env
        )
        self.save_env_btn.grid(row=0, column=2)

        # Schedule row
        ttk.Label(settings, text="Delay (minutes)", style="FieldLabel.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 12), pady=(12, 0)
        )
        self.delay_var = tk.StringVar(value=str(self._settings.scrape_delay_minutes))
        self.delay_spin = ttk.Spinbox(
            settings, from_=0, to=1440, textvariable=self.delay_var, width=10, style="App.TSpinbox"
        )
        self.delay_spin.grid(row=2, column=1, sticky="w", pady=(12, 0))

        ttk.Label(settings, text="Iterations", style="FieldLabel.TLabel").grid(
            row=2, column=2, sticky="w", padx=(16, 12), pady=(12, 0)
        )
        iter_row = ttk.Frame(settings, style="Card.TFrame")
        iter_row.grid(row=2, column=3, sticky="w", pady=(12, 0))
        self.iter_var = tk.StringVar(value=str(self._settings.num_iterations))
        self.iter_spin = ttk.Spinbox(
            iter_row,
            from_=1,
            to=1_000_000,
            textvariable=self.iter_var,
            width=10,
            style="App.TSpinbox",
        )
        self.iter_spin.pack(side="left")
        ttk.Label(
            iter_row,
            text="cycles (0 min delay skips wait)",
            style="Hint.TLabel",
        ).pack(side="left", padx=(8, 0))

        # Locations header + editor
        locs_header = ttk.Frame(settings, style="Card.TFrame")
        locs_header.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(12, 4))
        locs_header.columnconfigure(0, weight=1)
        ttk.Label(
            locs_header,
            text="Locations (one per line)",
            style="FieldLabel.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            locs_header,
            text="Reset defaults",
            style="Small.TButton",
            command=self._reset_default_locations,
        ).grid(row=0, column=1, sticky="e")

        locs_box = tk.Frame(
            settings,
            bg=CARD_BG,
            highlightthickness=1,
            highlightbackground=INPUT_BORDER,
            highlightcolor=FOCUS_COLOR,
            bd=0,
        )
        locs_box.grid(row=4, column=0, columnspan=4, sticky="ew")
        locs_box.columnconfigure(0, weight=1)

        self.locations_text = tk.Text(
            locs_box,
            height=5,
            wrap="none",
            bg=CARD_BG,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            font=(MONO_FAMILY, 11),
            highlightthickness=0,
        )
        self.locations_text.grid(row=0, column=0, sticky="ew")
        self.locations_text.bind(
            "<FocusIn>", lambda _e: locs_box.configure(highlightbackground=FOCUS_COLOR)
        )
        self.locations_text.bind(
            "<FocusOut>", lambda _e: locs_box.configure(highlightbackground=INPUT_BORDER)
        )
        locs_scroll = ttk.Scrollbar(locs_box, orient="vertical", command=self.locations_text.yview)
        locs_scroll.grid(row=0, column=1, sticky="ns")
        self.locations_text.configure(yscrollcommand=locs_scroll.set)
        self.locations_text.insert("1.0", "\n".join(self._settings.locations))

        # Row 3: Action & progress bar
        controls = ttk.Frame(self, style="App.TFrame", padding=(16, 4, 16, 8))
        controls.grid(row=3, column=0, sticky="ew")
        controls.columnconfigure(3, weight=1)

        self.start_btn = ttk.Button(
            controls, text="Start collection", style="Primary.TButton", command=self._start
        )
        self.start_btn.grid(row=0, column=0, sticky="w")

        self.stop_btn = ttk.Button(
            controls, text="Stop", style="Danger.TButton", command=self._stop, state="disabled"
        )
        self.stop_btn.grid(row=0, column=1, sticky="w", padx=(8, 0))

        self.open_folder_btn = ttk.Button(
            controls,
            text="Open data folder",
            style="Secondary.TButton",
            command=self._open_output_folder,
        )
        self.open_folder_btn.grid(row=0, column=2, sticky="w", padx=(8, 0))

        progress_col = ttk.Frame(controls, style="App.TFrame")
        progress_col.grid(row=0, column=3, sticky="e")
        self.progress_var = tk.StringVar(value="Ready")
        ttk.Label(progress_col, textvariable=self.progress_var, style="Progress.TLabel").pack(
            anchor="e", pady=(0, 3)
        )
        self.progress_bar = ttk.Progressbar(
            progress_col,
            mode="determinate",
            length=220,
            maximum=100,
            style="Run.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(anchor="e")

        # Row 4: Logs card (expands with window)
        logs_shell, logs = self._make_card(self, padding=(16, 12))
        logs_shell.grid(row=4, column=0, sticky="nsew", padx=16, pady=(4, 16))
        logs.columnconfigure(0, weight=1)
        logs.rowconfigure(1, weight=1)

        logs_header = ttk.Frame(logs, style="Card.TFrame")
        logs_header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        logs_header.columnconfigure(0, weight=1)
        ttk.Label(logs_header, text="Live logs (credentials redacted)", style="SectionTitle.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Button(
            logs_header, text="Clear", style="Small.TButton", command=self._clear_logs
        ).grid(row=0, column=1, sticky="e")

        self.log_text = tk.Text(
            logs,
            height=12,
            wrap="word",
            state="disabled",
            bg=LOG_BG,
            fg=LOG_FG,
            insertbackground=LOG_FG,
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=(MONO_FAMILY, 10),
            highlightthickness=0,
        )
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.tag_configure("info", foreground=LOG_INFO_FG)
        self.log_text.tag_configure("warning", foreground=LOG_WARN_FG)
        self.log_text.tag_configure("error", foreground=LOG_ERROR_FG)

        log_scroll = ttk.Scrollbar(logs, orient="vertical", command=self.log_text.yview)
        log_scroll.grid(row=1, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_scroll.set)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-s>", lambda _e: self._save_env())
        self.bind("<Command-s>", lambda _e: self._save_env())
        self.bind("<Escape>", lambda _e: self._on_escape())

    # ---------------- Status & Snapshot ----------------
    def _set_status(self, key: str) -> None:
        label, dot_color, bg_color, fg_color, border_color = STATUS_STYLES.get(
            key, STATUS_STYLES["idle"]
        )
        self._status_key = key
        self.status_var.set(label)
        self.status_pill.configure(bg=bg_color, highlightbackground=border_color)
        self.status_dot_canvas.configure(bg=bg_color)
        self.status_dot_canvas.itemconfigure(self._status_dot_id, fill=dot_color)
        self.status_label.configure(bg=bg_color, fg=fg_color)

    def _refresh_snapshot(self) -> None:
        snap = format_dataset_snapshot(self._settings.output_path)
        self.records_var.set(snap["records"])
        self.locations_count_var.set(snap["locations"])
        self.latest_reading_var.set(snap["latest"])

    # ---------------- Logging ----------------
    def _setup_logging(self) -> None:
        handler = QueueLogHandler(self._log_queue)
        secrets = (self._settings.api_key,) if self._settings.api_key else ()
        self._log_handlers = configure_logging(
            self._settings.log_level,
            self._settings.log_format,
            extra_handlers=(handler,),
            secrets=secrets,
            include_stdout=False,
        )

    def _append_log(self, line: str) -> None:
        tag = _classify_log_level(line)
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n", tag)
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        trim_count = lines_to_trim(line_count, MAX_LOG_LINES)
        if trim_count > 0:
            self.log_text.delete("1.0", f"{trim_count + 1}.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_logs(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _poll_logs(self) -> None:
        if self._closing:
            return
        try:
            while True:
                self._append_log(self._log_queue.get_nowait())
        except Empty:
            pass
        self._poll_after_id = self.after(LOG_POLL_MS, self._poll_logs)

    # ---------------- Form Actions ----------------
    def _toggle_api_key_visibility(self) -> None:
        self._show_key = not self._show_key
        self.api_key_entry.configure(show="" if self._show_key else "•")
        self.toggle_key_btn.configure(text="Hide" if self._show_key else "Show")

    def _reset_default_locations(self) -> None:
        self.locations_text.delete("1.0", "end")
        self.locations_text.insert("1.0", "\n".join(DEFAULT_LOCATIONS))

    def _read_form_settings(self, *, require_key: bool = True) -> Settings | None:
        api_key = self.api_key_var.get().strip()
        if require_key and not api_key:
            messagebox.showerror("Missing API key", "Enter your OpenWeather API key first.")
            return None

        try:
            delay_minutes = int(self.delay_var.get().strip())
        except ValueError:
            messagebox.showerror("Invalid delay", "Delay (minutes) must be a whole number >= 0.")
            return None

        try:
            iterations = int(self.iter_var.get().strip())
        except ValueError:
            messagebox.showerror("Invalid iterations", "Iterations must be a whole number >= 1.")
            return None

        locations = tuple(
            line.strip()
            for line in self.locations_text.get("1.0", "end").splitlines()
            if line.strip()
        )
        if not locations:
            messagebox.showerror("Missing locations", "Add at least one location.")
            return None

        try:
            return replace(
                self._settings,
                api_key=api_key,
                scrape_delay_minutes=delay_minutes,
                num_iterations=iterations,
                locations=locations,
            )
        except ValueError as exc:
            messagebox.showerror("Invalid settings", str(exc))
            return None

    def _save_env(self) -> None:
        updated = self._read_form_settings(require_key=True)
        if updated is None:
            return
        try:
            target = save_env_settings(updated, env_path=self._env_path)
        except OSError as exc:
            messagebox.showerror("Save failed", f"Could not write {self._settings.env_path}: {exc}")
            return
        self._settings = updated
        self._reconfigure_log_secrets(updated.api_key)
        messagebox.showinfo("Saved", f"Saved settings to {target}")

    def _reconfigure_log_secrets(self, api_key: str) -> None:
        remove_handlers(self._log_handlers)
        handler = QueueLogHandler(self._log_queue)
        secrets = (api_key,) if api_key else ()
        self._log_handlers = configure_logging(
            self._settings.log_level,
            self._settings.log_format,
            extra_handlers=(handler,),
            secrets=secrets,
            include_stdout=False,
        )

    # ---------------- Run / Stop ----------------
    def _start(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        cfg = self._read_form_settings(require_key=True)
        if cfg is None:
            return

        self._settings = cfg
        self._reconfigure_log_secrets(cfg.api_key)
        self._stop_event.clear()
        self._total_saved_in_run = 0
        self.progress_bar.configure(maximum=cfg.num_iterations, value=0)
        self.progress_var.set(f"Iteration 0 / {cfg.num_iterations} · 0 saved")

        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.save_env_btn.configure(state="disabled")
        self._set_status("running")

        self._worker_thread = threading.Thread(
            target=self._run_worker,
            args=(cfg,),
            daemon=True,
        )
        self._worker_thread.start()

    def _stop(self) -> None:
        if self._worker_thread is None or not self._worker_thread.is_alive():
            return
        self._stop_event.set()
        self._set_status("stopping")
        self.stop_btn.configure(state="disabled")

    def _on_escape(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._stop()

    def _run_worker(self, cfg: Settings) -> None:
        def _on_progress(progress: IterationProgress) -> None:
            if not self._closing:
                self.after(0, self._handle_progress, progress)

        result = run_pipeline(
            cfg,
            stop_event=self._stop_event,
            on_progress=_on_progress,
        )
        if not self._closing:
            self.after(0, self._on_finished, result)

    def _handle_progress(self, progress: IterationProgress) -> None:
        self._total_saved_in_run += progress.saved
        self.progress_bar.configure(maximum=progress.total_iterations, value=progress.iteration)
        self.progress_var.set(
            f"Iteration {progress.iteration} / {progress.total_iterations} · "
            f"{self._total_saved_in_run} saved"
        )
        self._refresh_snapshot()

    def _on_finished(self, result: RunResult) -> None:
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.save_env_btn.configure(state="normal")

        if result.status in ("failed", "locked"):
            self._set_status(result.status)
            self.progress_var.set(result.error or result.status.capitalize())
        elif result.status == "stopped":
            self._set_status("idle")
            self.progress_var.set(f"Stopped · {result.records_saved} saved")
        else:
            self._set_status("idle")
            self.progress_var.set(f"Completed · {result.records_saved} saved")

        self._refresh_snapshot()

    def _open_output_folder(self) -> None:
        data_dir = self._settings.data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        cmd = build_open_folder_command(data_dir)
        try:
            if cmd is None:
                os.startfile(str(data_dir))  # type: ignore[attr-defined]
            else:
                subprocess.run(cmd, check=False)
        except OSError:
            messagebox.showinfo("Output folder", str(data_dir))

    # ---------------- Lifecycle ----------------
    def _cleanup_resources(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._closing = True
        self._stop_event.set()
        if self._poll_after_id is not None:
            try:
                self.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        remove_handlers(self._log_handlers)
        self._log_handlers = []

    def _on_close(self) -> None:
        self._cleanup_resources()
        super().destroy()

    def destroy(self) -> None:
        self._cleanup_resources()
        super().destroy()


if __name__ == "__main__":
    app = WeatherGUI()
    app.mainloop()
