"""Tests for microphone audio capture."""

import queue
import time
from unittest.mock import Mock, patch

import pytest

from audio_assistant.audio.config import AudioConfig
from audio_assistant.audio.microphone import MicrophoneCapture


class TestMicrophoneCapture:
    """Test cases for MicrophoneCapture class."""

    @pytest.fixture
    def config(self):
        """Create a test audio configuration."""
        return AudioConfig(
            sample_rate=44100,
            channels=1,
            format_bits=16,
            chunk_size=1024,
            max_queue_size=10,
            capture_timeout=0.1,
            max_retry_attempts=2,
            retry_delay=0.1,
        )

    @pytest.fixture
    def mock_pyaudio(self):
        """Create a mock PyAudio instance."""
        with patch("audio_assistant.audio.microphone.pyaudio") as mock_pa:
            # Mock PyAudio class
            mock_pyaudio_instance = Mock()
            mock_pa.PyAudio.return_value = mock_pyaudio_instance

            # Mock stream
            mock_stream = Mock()
            mock_stream.is_active.return_value = True
            mock_stream.read.return_value = b"audio_data_chunk"
            mock_pyaudio_instance.open.return_value = mock_stream

            # Mock device info
            mock_pyaudio_instance.get_device_count.return_value = 2
            mock_pyaudio_instance.get_device_info_by_index.return_value = {
                "name": "Test Microphone",
                "maxInputChannels": 1,
            }

            # Mock format constants
            mock_pa.paInt16 = 8  # Arbitrary constant for testing
            mock_pa.paInt8 = 16
            mock_pa.paInt24 = 24
            mock_pa.paInt32 = 32

            yield mock_pa, mock_pyaudio_instance, mock_stream

    def test_init(self, config):
        """Test MicrophoneCapture initialization."""
        capture = MicrophoneCapture(config)

        assert capture._config == config
        assert capture._pyaudio is None
        assert capture._stream is None
        assert capture._capture_thread is None
        assert not capture._stop_event.is_set()
        assert capture._audio_queue.maxsize == config.max_queue_size
        assert not capture._is_capturing

    def test_init_invalid_config(self):
        """Test MicrophoneCapture initialization with invalid config."""
        invalid_config = AudioConfig(sample_rate=-1)

        with pytest.raises(ValueError, match="Sample rate must be positive"):
            MicrophoneCapture(invalid_config)

    def test_start_capture_success(self, config, mock_pyaudio):
        """Test successful capture start."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Verify PyAudio was initialized
        mock_pa.PyAudio.assert_called_once()
        mock_pyaudio_instance.open.assert_called_once()

        # Verify capture state
        assert capture._is_capturing
        assert capture._capture_thread is not None
        assert capture._capture_thread.is_alive()

        # Cleanup
        capture.stop_capture()

    def test_start_capture_already_running(self, config, mock_pyaudio):
        """Test starting capture when already running."""
        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Try to start again
        capture.start_capture()  # Should not raise or create new thread

        assert capture._is_capturing

        # Cleanup
        capture.stop_capture()

    def test_start_capture_pyaudio_failure(self, config):
        """Test capture start failure during PyAudio initialization."""
        with patch("audio_assistant.audio.microphone.pyaudio.PyAudio") as mock_pa:
            mock_pa.side_effect = Exception("PyAudio init failed")

            capture = MicrophoneCapture(config)

            with pytest.raises(
                RuntimeError, match="Failed to start microphone capture"
            ):
                capture.start_capture()

            assert not capture._is_capturing

    def test_stop_capture(self, config, mock_pyaudio):
        """Test stopping capture."""
        capture = MicrophoneCapture(config)
        capture.start_capture()

        assert capture._is_capturing

        capture.stop_capture()

        assert not capture._is_capturing
        assert capture._pyaudio is None
        assert capture._stream is None

    def test_stop_capture_not_running(self, config):
        """Test stopping capture when not running."""
        capture = MicrophoneCapture(config)

        # Should not raise
        capture.stop_capture()

        assert not capture._is_capturing

    def test_get_audio_queue(self, config):
        """Test getting the audio queue."""
        capture = MicrophoneCapture(config)
        audio_queue = capture.get_audio_queue()

        assert isinstance(audio_queue, queue.Queue)
        assert audio_queue is capture._audio_queue

    def test_is_capturing(self, config, mock_pyaudio):
        """Test is_capturing method."""
        capture = MicrophoneCapture(config)

        assert not capture.is_capturing()

        capture.start_capture()
        assert capture.is_capturing()

        capture.stop_capture()
        assert not capture.is_capturing()

    def test_clear_queue(self, config):
        """Test clearing the audio queue."""
        capture = MicrophoneCapture(config)

        # Add some items to the queue
        capture._audio_queue.put(b"chunk1")
        capture._audio_queue.put(b"chunk2")
        capture._audio_queue.put(b"chunk3")

        assert capture._audio_queue.qsize() == 3

        cleared_count = capture.clear_queue()

        assert cleared_count == 3
        assert capture._audio_queue.empty()

    def test_clear_empty_queue(self, config):
        """Test clearing an empty queue."""
        capture = MicrophoneCapture(config)

        cleared_count = capture.clear_queue()

        assert cleared_count == 0
        assert capture._audio_queue.empty()

    def test_audio_format_conversion(self, config, mock_pyaudio):
        """Test PyAudio format conversion for different bit depths."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Test 16-bit format
        config.format_bits = 16
        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Verify format was set correctly
        call_args = mock_pyaudio_instance.open.call_args
        assert call_args[1]["format"] == mock_pa.paInt16

        capture.stop_capture()

        # Test 8-bit format
        config.format_bits = 8
        capture = MicrophoneCapture(config)
        capture.start_capture()

        call_args = mock_pyaudio_instance.open.call_args
        assert call_args[1]["format"] == mock_pa.paInt8

        capture.stop_capture()

    def test_capture_loop_data_flow(self, config, mock_pyaudio):
        """Test that audio data flows through the capture loop."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Configure mock stream to return test data
        test_data = [b"chunk1", b"chunk2", b"chunk3"]
        mock_stream.read.side_effect = test_data + [Exception("End test")]

        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Wait for some data to be captured
        for i in range(len(test_data)):
            try:
                chunk = capture._audio_queue.get(timeout=1.0)
                assert chunk in test_data
            except queue.Empty:
                pytest.fail(f"Expected audio chunk {i} not received")

        capture.stop_capture()

    def test_capture_loop_queue_full_handling(self, config, mock_pyaudio):
        """Test behavior when audio queue becomes full."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Use a small queue for testing
        config.max_queue_size = 2
        capture = MicrophoneCapture(config)

        # Fill the queue manually
        capture._audio_queue.put(b"existing1")
        capture._audio_queue.put(b"existing2")

        # Configure mock to return new data
        mock_stream.read.return_value = b"new_chunk"

        capture.start_capture()

        # Wait a bit for capture loop to process
        time.sleep(0.2)

        # Queue should still have 2 items, but content may have changed
        assert capture._audio_queue.qsize() == 2

        capture.stop_capture()

    def test_capture_loop_error_recovery(self, config, mock_pyaudio):
        """Test error recovery in capture loop."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Configure stream to fail once, then succeed
        mock_stream.read.side_effect = [
            Exception("Temporary error"),
            b"recovered_chunk",
        ]

        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Wait for error recovery
        time.sleep(0.3)

        # Should have recovered and captured data
        assert capture._is_capturing

        capture.stop_capture()

    def test_capture_loop_max_retries_exceeded(self, config, mock_pyaudio):
        """Test capture loop stops after max retries."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Configure stream to always fail
        mock_stream.read.side_effect = Exception("Persistent error")

        config.max_retry_attempts = 1
        config.retry_delay = 0.05

        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Wait for retries to exhaust
        time.sleep(0.5)

        # Thread should have stopped due to max retries
        assert not capture._capture_thread.is_alive()

        capture.stop_capture()

    def test_context_manager(self, config, mock_pyaudio):
        """Test using MicrophoneCapture as context manager."""
        with MicrophoneCapture(config) as capture:
            assert capture.is_capturing()

        # Should be stopped after exiting context
        assert not capture.is_capturing()

    def test_device_info_logging(self, config, mock_pyaudio):
        """Test that device information is logged during initialization."""
        mock_pa, mock_pyaudio_instance, mock_stream = mock_pyaudio

        # Configure multiple devices
        mock_pyaudio_instance.get_device_count.return_value = 3
        mock_pyaudio_instance.get_device_info_by_index.side_effect = [
            {"name": "Device 0", "maxInputChannels": 0},  # Not an input device
            {"name": "Microphone 1", "maxInputChannels": 1},  # Input device
            {"name": "Microphone 2", "maxInputChannels": 2},  # Input device
        ]

        capture = MicrophoneCapture(config)
        capture.start_capture()

        # Verify device info was queried
        assert mock_pyaudio_instance.get_device_count.called
        assert mock_pyaudio_instance.get_device_info_by_index.call_count == 3

        capture.stop_capture()

    def test_cleanup_on_exception(self, config):
        """Test that resources are cleaned up when exceptions occur."""
        with patch("audio_assistant.audio.microphone.pyaudio.PyAudio") as mock_pa:
            mock_pyaudio_instance = Mock()
            mock_pa.return_value = mock_pyaudio_instance

            # Make stream opening fail
            mock_pyaudio_instance.open.side_effect = Exception("Stream open failed")

            capture = MicrophoneCapture(config)

            with pytest.raises(RuntimeError):
                capture.start_capture()

            # Verify cleanup was called
            mock_pyaudio_instance.terminate.assert_called_once()
            assert not capture.is_capturing()
