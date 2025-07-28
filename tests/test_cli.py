"""Tests for the command-line interface."""

import logging

from audio_assistant.cli import main, setup_logging


class TestCLI:
    """Test cases for CLI functionality."""

    def test_main_returns_zero(self):
        """Test that main function returns 0 on success."""
        result = main([])
        assert result == 0

    def test_verbose_flag(self):
        """Test that verbose flag is handled correctly."""
        result = main(["-v"])
        assert result == 0

        result = main(["-vv"])
        assert result == 0

    def test_setup_logging_default(self):
        """Test default logging configuration."""
        # Reset logging level before test
        logging.getLogger().setLevel(logging.WARNING)
        setup_logging(0)
        assert logging.getLogger().level == logging.WARNING

    def test_setup_logging_verbose(self):
        """Test verbose logging configuration."""
        # Reset logging level before test
        logging.getLogger().setLevel(logging.WARNING)
        setup_logging(1)
        assert logging.getLogger().level == logging.INFO

        # Reset and test debug level
        logging.getLogger().setLevel(logging.WARNING)
        setup_logging(2)
        assert logging.getLogger().level == logging.DEBUG
