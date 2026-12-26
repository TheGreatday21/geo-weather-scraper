"""
Centralized logging setup with secret redaction for all handlers and tracebacks.
"""
from __future__ import annotations

import logging
import re
import sys
from typing import Iterable, Sequence

from .config import DEFAULT_LOG_FORMAT, DEFAULT_LOG_LEVEL

_APPID_PATTERN = re.compile(r"(appid=)[^&\s'\"\)\]]+", re.IGNORECASE)


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Strip OpenWeatherMap appid query values and any explicit secret literals."""
    redacted = _APPID_PATTERN.sub(r"\1<REDACTED>", text)
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "<REDACTED>")
    return redacted


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts credentials from messages, args, and tracebacks."""

    def __init__(
        self,
        fmt: str = DEFAULT_LOG_FORMAT,
        *,
        secrets: Iterable[str] = (),
    ) -> None:
        super().__init__(fmt)
        self._secrets = tuple(s for s in secrets if s)

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record), self._secrets)


def configure_logging(
    level: str = DEFAULT_LOG_LEVEL,
    fmt: str = DEFAULT_LOG_FORMAT,
    *,
    extra_handlers: Sequence[logging.Handler] = (),
    secrets: Iterable[str] = (),
    include_stdout: bool = True,
) -> list[logging.Handler]:
    """Configure the root logger and return attached handlers for later cleanup."""
    root = logging.getLogger()
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    if not isinstance(numeric_level, int):
        numeric_level = logging.INFO
    root.setLevel(numeric_level)

    formatter = RedactingFormatter(fmt, secrets=secrets)
    attached: list[logging.Handler] = []

    if include_stdout:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)
        attached.append(stream_handler)

    for handler in extra_handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)
        attached.append(handler)

    return attached


def remove_handlers(handlers: Iterable[logging.Handler]) -> None:
    """Detach and close previously attached handlers from the root logger."""
    root = logging.getLogger()
    for handler in handlers:
        root.removeHandler(handler)
        handler.close()
