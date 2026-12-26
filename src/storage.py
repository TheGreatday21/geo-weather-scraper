"""
Honest, lock-protected CSV storage with lazy directory creation and schema checks.
"""
from __future__ import annotations

import csv
import logging
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence

import pandas as pd

from .schema import COLUMNS, WeatherRecord, records_to_dataframe

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


class WeatherStorage:
    """Reads and appends canonical weather records to a CSV file."""

    def __init__(self, filepath: Path | str) -> None:
        self.filepath = Path(filepath)

    @property
    def _lock_path(self) -> Path:
        return self.filepath.with_name(f".{self.filepath.name}.lock")

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        if fcntl is None:
            yield
            return
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _read_existing_header(self) -> list[str]:
        with self.filepath.open("r", encoding="utf-8", newline="") as handle:
            return next(csv.reader(handle), [])

    def append_records(self, records: Sequence[WeatherRecord]) -> int:
        """Append canonical records safely, writing headers for missing or empty files."""
        if not records:
            return 0

        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        df = records_to_dataframe(records)

        with self._file_lock():
            has_content = self.filepath.exists() and self.filepath.stat().st_size > 0
            if has_content:
                existing_header = self._read_existing_header()
                if set(existing_header) != set(COLUMNS) or len(existing_header) != len(COLUMNS):
                    raise ValueError(
                        f"CSV header mismatch in {self.filepath}: "
                        f"expected {list(COLUMNS)}, found {existing_header}"
                    )
                df = df[existing_header]

            mode = "a" if has_content else "w"
            with self.filepath.open(mode, encoding="utf-8", newline="") as handle:
                df.to_csv(handle, header=not has_content, index=False, lineterminator="\n")
                handle.flush()
                os.fsync(handle.fileno())

        logger.info("Appended %d records to %s", len(records), self.filepath)
        return len(records)

    def load(self, *, missing_ok: bool = False) -> pd.DataFrame:
        """Load the CSV file, letting corrupt CSV or I/O errors surface honestly."""
        if not self.filepath.exists():
            if missing_ok:
                return pd.DataFrame(columns=list(COLUMNS))
            raise FileNotFoundError(self.filepath)

        if self.filepath.stat().st_size == 0:
            return pd.DataFrame(columns=list(COLUMNS))

        return pd.read_csv(self.filepath)
