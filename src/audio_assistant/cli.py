"""Command-line interface for the audio assistant."""

import argparse
import logging
from typing import Optional


def setup_logging(verbosity: int) -> None:
    """Configure logging based on verbosity level."""
    level = logging.WARNING - (verbosity * 10)
    level = max(level, logging.DEBUG)

    # Get the root logger
    logger = logging.getLogger()
    logger.setLevel(level)

    # Configure handler if not already configured
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(handler)


def main(argv: Optional[list[str]] = None) -> int:
    """Main entry point for the CLI."""
    parser = argparse.ArgumentParser(
        description="Audio Assistant - Capture and transcribe audio"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity (can be used multiple times)",
    )

    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    logger = logging.getLogger(__name__)
    logger.info("Audio Assistant starting...")

    print("Audio Assistant v0.1.0")
    print("Ready for audio capture implementation!")

    return 0
