"""Tests for version information."""

from audio_assistant import __author__, __version__


def test_version():
    """Test that version is properly set."""
    assert __version__ == "0.1.0"


def test_author():
    """Test that author is properly set."""
    assert __author__ == "Maxime"
