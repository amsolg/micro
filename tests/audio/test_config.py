"""Tests for audio configuration."""

import pytest

from audio_assistant.audio.config import AudioConfig


class TestAudioConfig:
    """Test cases for AudioConfig class."""

    def test_default_config(self):
        """Test default configuration values."""
        config = AudioConfig()

        assert config.sample_rate == 44100
        assert config.channels == 1
        assert config.format_bits == 16
        assert config.chunk_size == 1024
        assert config.input_device_index is None
        assert config.max_queue_size == 1000
        assert config.capture_timeout == 1.0
        assert config.max_retry_attempts == 3
        assert config.retry_delay == 1.0

    def test_custom_config(self):
        """Test custom configuration values."""
        config = AudioConfig(
            sample_rate=48000,
            channels=2,
            format_bits=24,
            chunk_size=2048,
            input_device_index=1,
            max_queue_size=50,
            capture_timeout=2.0,
            max_retry_attempts=5,
            retry_delay=0.5,
        )

        assert config.sample_rate == 48000
        assert config.channels == 2
        assert config.format_bits == 24
        assert config.chunk_size == 2048
        assert config.input_device_index == 1
        assert config.max_queue_size == 50
        assert config.capture_timeout == 2.0
        assert config.max_retry_attempts == 5
        assert config.retry_delay == 0.5

    def test_sample_width_property(self):
        """Test sample_width property calculation."""
        config_8bit = AudioConfig(format_bits=8)
        assert config_8bit.sample_width == 1

        config_16bit = AudioConfig(format_bits=16)
        assert config_16bit.sample_width == 2

        config_24bit = AudioConfig(format_bits=24)
        assert config_24bit.sample_width == 3

        config_32bit = AudioConfig(format_bits=32)
        assert config_32bit.sample_width == 4

    def test_bytes_per_chunk_property(self):
        """Test bytes_per_chunk property calculation."""
        config = AudioConfig(chunk_size=1024, channels=1, format_bits=16)
        assert config.bytes_per_chunk == 1024 * 1 * 2  # 2048

        config = AudioConfig(chunk_size=2048, channels=2, format_bits=24)
        assert config.bytes_per_chunk == 2048 * 2 * 3  # 12288

    def test_validate_valid_config(self):
        """Test validation with valid configuration."""
        config = AudioConfig()
        config.validate()  # Should not raise

    def test_validate_invalid_sample_rate(self):
        """Test validation with invalid sample rate."""
        config = AudioConfig(sample_rate=0)
        with pytest.raises(ValueError, match="Sample rate must be positive"):
            config.validate()

        config = AudioConfig(sample_rate=-1000)
        with pytest.raises(ValueError, match="Sample rate must be positive"):
            config.validate()

    def test_validate_invalid_channels(self):
        """Test validation with invalid channels."""
        config = AudioConfig(channels=0)
        with pytest.raises(
            ValueError, match="Channels must be 1 \\(mono\\) or 2 \\(stereo\\)"
        ):
            config.validate()

        config = AudioConfig(channels=3)
        with pytest.raises(
            ValueError, match="Channels must be 1 \\(mono\\) or 2 \\(stereo\\)"
        ):
            config.validate()

    def test_validate_invalid_format_bits(self):
        """Test validation with invalid format bits."""
        config = AudioConfig(format_bits=12)
        with pytest.raises(ValueError, match="Format bits must be 8, 16, 24, or 32"):
            config.validate()

        config = AudioConfig(format_bits=64)
        with pytest.raises(ValueError, match="Format bits must be 8, 16, 24, or 32"):
            config.validate()

    def test_validate_invalid_chunk_size(self):
        """Test validation with invalid chunk size."""
        config = AudioConfig(chunk_size=0)
        with pytest.raises(ValueError, match="Chunk size must be positive"):
            config.validate()

        config = AudioConfig(chunk_size=-1024)
        with pytest.raises(ValueError, match="Chunk size must be positive"):
            config.validate()

    def test_validate_invalid_max_queue_size(self):
        """Test validation with invalid max queue size."""
        config = AudioConfig(max_queue_size=0)
        with pytest.raises(ValueError, match="Max queue size must be positive"):
            config.validate()

        config = AudioConfig(max_queue_size=-10)
        with pytest.raises(ValueError, match="Max queue size must be positive"):
            config.validate()

    def test_validate_invalid_capture_timeout(self):
        """Test validation with invalid capture timeout."""
        config = AudioConfig(capture_timeout=0)
        with pytest.raises(ValueError, match="Capture timeout must be positive"):
            config.validate()

        config = AudioConfig(capture_timeout=-1.0)
        with pytest.raises(ValueError, match="Capture timeout must be positive"):
            config.validate()

    def test_validate_invalid_max_retry_attempts(self):
        """Test validation with invalid max retry attempts."""
        config = AudioConfig(max_retry_attempts=-1)
        with pytest.raises(ValueError, match="Max retry attempts must be non-negative"):
            config.validate()

    def test_validate_invalid_retry_delay(self):
        """Test validation with invalid retry delay."""
        config = AudioConfig(retry_delay=-1.0)
        with pytest.raises(ValueError, match="Retry delay must be non-negative"):
            config.validate()
