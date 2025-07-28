"""Pytest configuration and fixtures."""

from pathlib import Path

import pytest


@pytest.fixture
def test_data_dir():
    """Return the path to test data directory."""
    return Path(__file__).parent / "data"


@pytest.fixture
def temp_audio_file(tmp_path):
    """Create a temporary audio file path."""
    return tmp_path / "test_audio.wav"
