"""Tests for centralized logging configuration and secret redaction."""
from __future__ import annotations

import logging
import unittest

from src.logging_utils import RedactingFormatter, configure_logging, redact_secrets, remove_handlers


class _CaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


class TestLoggingUtils(unittest.TestCase):
    def test_redact_secrets_strips_appid_and_literals(self) -> None:
        url = "GET https://api.openweathermap.org/data/2.5/weather?q=Seeta&appid=TOPSECRET99&units=metric"
        cleaned = redact_secrets(url, ("EXTRA_TOKEN",))
        self.assertNotIn("TOPSECRET99", cleaned)
        self.assertIn("appid=<REDACTED>&units=metric", cleaned)
        self.assertEqual(
            redact_secrets("boom EXTRA_TOKEN happened", ("EXTRA_TOKEN",)),
            "boom <REDACTED> happened",
        )

    def test_formatter_redacts_args_and_tracebacks(self) -> None:
        formatter = RedactingFormatter("%(levelname)s - %(message)s", secrets=("MYKEY123",))
        try:
            raise RuntimeError("failed url ?appid=MYKEY123&units=metric")
        except RuntimeError:
            import sys

            record = logging.LogRecord(
                name="test",
                level=logging.ERROR,
                pathname=__file__,
                lineno=1,
                msg="request error: %s",
                args=("MYKEY123 leaked",),
                exc_info=sys.exc_info(),
            )
        rendered = formatter.format(record)
        self.assertNotIn("MYKEY123", rendered)
        self.assertIn("appid=<REDACTED>", rendered)

    def test_configure_and_remove_handlers(self) -> None:
        capture = _CaptureHandler()
        handlers = configure_logging(
            "NOT_A_LEVEL",
            "%(levelname)s - %(message)s",
            extra_handlers=(capture,),
            secrets=("SECRET_VAL",),
            include_stdout=False,
        )
        try:
            logging.getLogger("test.redaction").error("token=SECRET_VAL appid=XYZ")
            self.assertEqual(len(capture.lines), 1)
            self.assertNotIn("SECRET_VAL", capture.lines[0])
            self.assertNotIn("XYZ", capture.lines[0])
        finally:
            remove_handlers(handlers)
        self.assertNotIn(capture, logging.getLogger().handlers)


if __name__ == "__main__":
    unittest.main()
