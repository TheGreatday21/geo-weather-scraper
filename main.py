"""
CLI entry point for the weather data collection pipeline.
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from src.config import load_settings
from src.logging_utils import configure_logging, remove_handlers
from src.pipeline import run_pipeline

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Collect weather observations from OpenWeatherMap and append them to CSV."
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=None,
        help="Override NUM_ITERATIONS from .env / environment.",
    )
    parser.add_argument(
        "--delay",
        type=int,
        default=None,
        help="Override SCRAPE_DELAY_MINUTES from .env / environment.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Collect a single cycle with zero delay (shorthand for --iterations 1 --delay 0).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to an alternate .env file (defaults to repository root .env).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(env_path=args.env_file, require_api_key=True)
        overrides: dict[str, int] = {}
        if args.once:
            overrides["num_iterations"] = 1
            overrides["scrape_delay_minutes"] = 0
        else:
            if args.iterations is not None:
                overrides["num_iterations"] = args.iterations
            if args.delay is not None:
                overrides["scrape_delay_minutes"] = args.delay
        if overrides:
            settings = replace(settings, **overrides)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    handlers = configure_logging(
        settings.log_level,
        settings.log_format,
        secrets=(settings.api_key,),
    )
    try:
        result = run_pipeline(settings)
        return result.exit_code
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
        return 130
    except Exception:
        logger.exception("Unexpected error during weather data pipeline run")
        return 1
    finally:
        remove_handlers(handlers)


if __name__ == "__main__":
    sys.exit(main())
