"""Unit tests for system audio capture functionality."""

import queue
import threading
import time
import unittest
from unittest.mock import MagicMock, Mock, PropertyMock, patch

import pytest

from audio_assistant.audio import AudioConfig, SystemAudioCapture


class TestSystemAudioCapture(unittest.TestCase):
    """Test cases for SystemAudioCapture class."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = AudioConfig(
            sample_rate=44100,
            channels=2,  # System audio often stereo
            format_bits=16,
            chunk_size=1024,
            max_queue_size=10,
            capture_timeout=1.0,
            max_retry_attempts=2,
            retry_delay=0.1,
        )

    def test_init(self):
        """Test SystemAudioCapture initialization."""
        capture = SystemAudioCapture(self.config)

        assert capture.config == self.config
        assert capture.audio is None
        assert capture.stream is None
        assert capture.capture_thread is None
        assert isinstance(capture.audio_queue, queue.Queue)
        assert capture.audio_queue.maxsize == 10
        assert not capture.is_capturing()

    def test_init_invalid_config(self):
        """Test initialization with invalid config."""
        invalid_config = AudioConfig(sample_rate=-1)

        with pytest.raises(ValueError, match="Sample rate must be positive"):
            SystemAudioCapture(invalid_config)

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_find_loopback_device_success(self, mock_pyaudio_class):
        """Test finding loopback device successfully."""
        # Mock PyAudio instance
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        # Mock devices
        mock_pyaudio.get_device_count.return_value = 3
        mock_pyaudio.get_default_output_device_info.return_value = {
            "name": "Speakers (Realtek Audio)",
            "index": 0,
        }

        # Device info by index
        mock_pyaudio.get_device_info_by_index.side_effect = [
            {"name": "Microphone", "index": 0, "isLoopbackDevice": False},
            {"name": "Speakers (Realtek Audio)", "index": 1, "isLoopbackDevice": False},
            {
                "name": "Speakers (Realtek Audio)",
                "index": 2,
                "isLoopbackDevice": True,
                "maxInputChannels": 2,
                "defaultSampleRate": 48000.0,
            },
        ]

        capture = SystemAudioCapture(self.config)
        device = capture._find_loopback_device()

        assert device is not None
        assert device["isLoopbackDevice"] is True
        assert device["name"] == "Speakers (Realtek Audio)"
        assert capture.audio is not None

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_find_loopback_device_not_found(self, mock_pyaudio_class):
        """Test when no loopback device is found."""
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_pyaudio.get_device_count.return_value = 2
        mock_pyaudio.get_default_output_device_info.return_value = {
            "name": "Speakers",
            "index": 0,
        }

        # No loopback devices
        mock_pyaudio.get_device_info_by_index.side_effect = [
            {"name": "Microphone", "index": 0, "isLoopbackDevice": False},
            {"name": "Speakers", "index": 1, "isLoopbackDevice": False},
        ]

        capture = SystemAudioCapture(self.config)
        device = capture._find_loopback_device()

        assert device is None

    def test_get_pyaudio_format(self):
        """Test PyAudio format mapping."""
        capture = SystemAudioCapture(self.config)

        # Test valid formats
        test_cases = [
            (8, 16),  # paInt8 = 16
            (16, 8),  # paInt16 = 8
            (24, 4),  # paInt24 = 4
            (32, 2),  # paInt32 = 2
        ]

        for bits, expected in test_cases:
            capture.config.format_bits = bits
            assert capture._get_pyaudio_format() == expected

        # Test invalid format
        capture.config.format_bits = 64
        with pytest.raises(ValueError, match="Unsupported format_bits: 64"):
            capture._get_pyaudio_format()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_start_capture_no_device(self, mock_pyaudio_class):
        """Test start_capture when no loopback device found."""
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        # No devices found
        mock_pyaudio.get_device_count.return_value = 0

        capture = SystemAudioCapture(self.config)

        with pytest.raises(RuntimeError, match="No WASAPI loopback device found"):
            capture.start_capture()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_start_capture_already_capturing(self, mock_pyaudio_class):
        """Test start_capture when already capturing."""
        capture = SystemAudioCapture(self.config)
        capture._is_capturing.set()  # Simulate already capturing

        with pytest.raises(RuntimeError, match="Already capturing audio"):
            capture.start_capture()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    @patch("audio_assistant.audio.system.threading.Thread")
    def test_start_capture_success(self, mock_thread_class, mock_pyaudio_class):
        """Test successful start_capture."""
        # Mock PyAudio
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        # Mock loopback device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Speakers"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Speakers",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Mock thread
        mock_thread = MagicMock()
        mock_thread_class.return_value = mock_thread

        capture = SystemAudioCapture(self.config)

        # Simulate thread starting capture
        def set_capturing(*args):
            capture._is_capturing.set()

        mock_thread.start.side_effect = set_capturing

        capture.start_capture()

        assert capture._loopback_device is not None
        assert mock_thread.start.called
        assert capture.is_capturing()

    def test_stop_capture_not_capturing(self):
        """Test stop_capture when not capturing."""
        capture = SystemAudioCapture(self.config)

        # Should not raise exception
        capture.stop_capture()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_stop_capture_success(self, mock_pyaudio_class):
        """Test successful stop_capture."""
        capture = SystemAudioCapture(self.config)

        # Mock stream
        mock_stream = MagicMock()
        capture.stream = mock_stream

        # Mock thread
        mock_thread = MagicMock()
        mock_thread.is_alive.return_value = True
        capture.capture_thread = mock_thread

        # Set as capturing
        capture._is_capturing.set()

        capture.stop_capture()

        assert capture._stop_event.is_set()
        assert mock_stream.stop_stream.called
        assert mock_stream.close.called
        assert mock_thread.join.called
        assert not capture.is_capturing()
        assert capture.stream is None

    def test_clear_queue(self):
        """Test clearing the audio queue."""
        capture = SystemAudioCapture(self.config)

        # Add some items to queue
        for i in range(5):
            capture.audio_queue.put(f"chunk_{i}")

        count = capture.clear_queue()

        assert count == 5
        assert capture.audio_queue.empty()

    def test_clear_queue_empty(self):
        """Test clearing an empty queue."""
        capture = SystemAudioCapture(self.config)
        count = capture.clear_queue()

        assert count == 0
        assert capture.audio_queue.empty()

    def test_get_audio_queue(self):
        """Test getting the audio queue."""
        capture = SystemAudioCapture(self.config)
        q = capture.get_audio_queue()

        assert q is capture.audio_queue
        assert isinstance(q, queue.Queue)

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_refresh_devices_not_capturing(self, mock_pyaudio_class):
        """Test refresh_devices when not capturing."""
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        # Mock device discovery
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {
            "name": "New Device"
        }
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "New Device",
            "index": 0,
            "isLoopbackDevice": True,
        }

        capture = SystemAudioCapture(self.config)
        capture.refresh_devices()

        assert capture._loopback_device is not None
        assert capture._loopback_device["name"] == "New Device"

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_context_manager(self, mock_pyaudio_class):
        """Test context manager functionality."""
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        with SystemAudioCapture(self.config) as capture:
            capture.audio = mock_pyaudio
            capture._is_capturing.set()

        # Should stop capture and terminate
        assert not capture.is_capturing()
        assert mock_pyaudio.terminate.called

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_capture_loop_queue_overflow(self, mock_pyaudio_class):
        """Test capture loop handling queue overflow."""
        capture = SystemAudioCapture(self.config)

        # Mock stream
        mock_stream = MagicMock()
        capture.stream = mock_stream

        # Mock loopback device
        capture._loopback_device = {
            "index": 0,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000,
        }

        # Fill queue to capacity
        for i in range(capture.config.max_queue_size):
            capture.audio_queue.put(f"old_chunk_{i}")

        # Simulate reading new chunk
        mock_stream.read.return_value = b"new_audio_chunk"

        # Run one iteration of capture
        capture._is_capturing.set()
        capture._stop_event.clear()

        # Create a thread to run capture loop briefly
        def run_briefly():
            # Override the loop to run once
            original_is_set = capture._stop_event.is_set
            call_count = 0

            def is_set_once():
                nonlocal call_count
                call_count += 1
                if call_count > 2:  # Allow stream open + one read
                    return True
                return original_is_set()

            capture._stop_event.is_set = is_set_once
            capture._capture_loop()

        thread = threading.Thread(target=run_briefly)
        thread.start()
        thread.join(timeout=1.0)

        # Should have handled overflow
        assert capture.audio_queue.qsize() == capture.config.max_queue_size

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_open_stream_success(self, mock_pyaudio_class):
        """Test successful stream opening."""
        mock_pyaudio = MagicMock()
        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        capture = SystemAudioCapture(self.config)
        capture.audio = mock_pyaudio
        capture._loopback_device = {
            "index": 0,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        capture._open_stream()

        assert capture.stream is mock_stream
        mock_pyaudio.open.assert_called_once_with(
            format=8,  # paInt16
            channels=2,
            rate=48000,
            input=True,
            input_device_index=0,
            frames_per_buffer=1024,
            stream_callback=None,
        )

    def test_open_stream_no_device(self):
        """Test opening stream without device configured."""
        capture = SystemAudioCapture(self.config)

        with pytest.raises(RuntimeError, match="No loopback device configured"):
            capture._open_stream()
