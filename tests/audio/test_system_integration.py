"""Integration tests for system audio capture."""

import queue
import threading
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

import pytest

from audio_assistant.audio import AudioConfig, SystemAudioCapture


class TestSystemAudioCaptureIntegration(unittest.TestCase):
    """Integration tests for SystemAudioCapture."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = AudioConfig(
            sample_rate=48000,
            channels=2,
            format_bits=16,
            chunk_size=2048,
            max_queue_size=50,
            capture_timeout=2.0,
            max_retry_attempts=3,
            retry_delay=0.5,
        )

        # Mock audio data
        self.mock_audio_chunk = b"\x00\x01" * 2048  # 16-bit stereo data

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_end_to_end_capture(self, mock_pyaudio_class):
        """Test complete capture flow from start to stop."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        # Mock loopback device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {
            "name": "System Audio"
        }
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "System Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Mock audio reading
        mock_stream.read.return_value = self.mock_audio_chunk

        with SystemAudioCapture(self.config) as capture:
            # Start capture
            capture.start_capture()

            # Verify capture is running
            assert capture.is_capturing()
            assert capture.capture_thread.is_alive()

            # Wait for some audio to be captured
            time.sleep(0.1)

            # Check audio is in queue
            audio_queue = capture.get_audio_queue()
            assert not audio_queue.empty()

            # Get captured audio
            captured_chunk = audio_queue.get(timeout=1.0)
            assert captured_chunk == self.mock_audio_chunk

            # Stop capture
            capture.stop_capture()

            # Verify stopped
            assert not capture.is_capturing()
            time.sleep(0.1)
            assert not capture.capture_thread.is_alive()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_concurrent_capture_and_processing(self, mock_pyaudio_class):
        """Test capturing while processing audio concurrently."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        # Mock device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Audio"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Generate unique chunks
        chunk_counter = 0

        def generate_chunk(*args, **kwargs):
            nonlocal chunk_counter
            chunk_counter += 1
            return f"chunk_{chunk_counter}".encode()

        mock_stream.read.side_effect = generate_chunk

        chunks_processed = []
        processing_done = threading.Event()

        def process_audio(audio_queue):
            """Simulate audio processing."""
            while not processing_done.is_set() or not audio_queue.empty():
                try:
                    chunk = audio_queue.get(timeout=0.1)
                    chunks_processed.append(chunk.decode())
                except queue.Empty:
                    continue

        capture = SystemAudioCapture(self.config)

        # Start capture
        capture.start_capture()

        # Start processing thread
        process_thread = threading.Thread(
            target=process_audio, args=(capture.get_audio_queue(),)
        )
        process_thread.start()

        # Let it run
        time.sleep(0.5)

        # Stop capture
        capture.stop_capture()
        processing_done.set()
        process_thread.join(timeout=2.0)

        # Verify chunks were processed
        assert len(chunks_processed) > 0
        assert all(chunk.startswith("chunk_") for chunk in chunks_processed)

        # Clean up
        if capture.audio:
            capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_device_disconnection_recovery(self, mock_pyaudio_class):
        """Test recovery when audio device disconnects."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        # Mock device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Audio"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Simulate device disconnection after 3 reads
        read_count = 0

        def mock_read(*args, **kwargs):
            nonlocal read_count
            read_count += 1
            if read_count == 3:
                raise Exception("Device disconnected")
            return self.mock_audio_chunk

        mock_stream.read.side_effect = mock_read

        capture = SystemAudioCapture(self.config)
        capture.start_capture()

        # Wait for disconnection and recovery
        time.sleep(0.5)

        # Should have attempted recovery
        assert mock_pyaudio.open.call_count >= 2  # Initial + retry

        capture.stop_capture()

        if capture.audio:
            capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_different_audio_configurations(self, mock_pyaudio_class):
        """Test capture with different audio configurations."""
        configurations = [
            (44100, 1, 16, 512),  # 44.1kHz mono
            (48000, 2, 16, 1024),  # 48kHz stereo
            (96000, 2, 24, 2048),  # 96kHz stereo 24-bit
        ]

        for sample_rate, channels, bits, chunk_size in configurations:
            with self.subTest(config=(sample_rate, channels, bits, chunk_size)):
                # Setup mocks
                mock_pyaudio = MagicMock()
                mock_pyaudio_class.return_value = mock_pyaudio

                mock_stream = MagicMock()
                mock_pyaudio.open.return_value = mock_stream

                # Mock device
                mock_pyaudio.get_device_count.return_value = 1
                mock_pyaudio.get_default_output_device_info.return_value = {
                    "name": "Audio"
                }
                mock_pyaudio.get_device_info_by_index.return_value = {
                    "name": "Audio",
                    "index": 0,
                    "isLoopbackDevice": True,
                    "maxInputChannels": channels,
                    "defaultSampleRate": float(sample_rate),
                }

                # Mock audio data
                mock_stream.read.return_value = b"\x00" * (
                    chunk_size * channels * (bits // 8)
                )

                # Create config
                config = AudioConfig(
                    sample_rate=sample_rate,
                    channels=channels,
                    format_bits=bits,
                    chunk_size=chunk_size,
                )

                # Test capture
                capture = SystemAudioCapture(config)
                capture.start_capture()

                time.sleep(0.1)

                # Verify stream opened with device's native settings
                mock_pyaudio.open.assert_called()
                call_args = mock_pyaudio.open.call_args
                assert call_args[1]["channels"] == channels
                assert call_args[1]["rate"] == sample_rate

                capture.stop_capture()

                if capture.audio:
                    capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_long_running_stability(self, mock_pyaudio_class):
        """Test stability during extended capture period."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        # Mock device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Audio"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Track memory usage
        chunks_generated = 0

        def generate_chunk(*args, **kwargs):
            nonlocal chunks_generated
            chunks_generated += 1
            return f"chunk_{chunks_generated:06d}".encode()

        mock_stream.read.side_effect = generate_chunk

        capture = SystemAudioCapture(self.config)
        capture.start_capture()

        # Simulate consumer that processes audio
        chunks_consumed = 0
        start_time = time.time()

        while time.time() - start_time < 1.0:  # Run for 1 second
            try:
                chunk = capture.audio_queue.get(timeout=0.1)
                chunks_consumed += 1
            except queue.Empty:
                continue

        capture.stop_capture()

        # Verify stable operation
        assert chunks_consumed > 0
        assert chunks_generated > 0
        assert capture.audio_queue.qsize() <= capture.config.max_queue_size

        if capture.audio:
            capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_resource_cleanup(self, mock_pyaudio_class):
        """Test proper resource cleanup on errors."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        # Mock device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Audio"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Make stream opening fail
        mock_pyaudio.open.side_effect = Exception("Failed to open stream")

        capture = SystemAudioCapture(self.config)

        # Should handle error gracefully
        with pytest.raises(RuntimeError, match="Failed to start audio capture"):
            capture.start_capture()

        # Resources should be cleaned up
        assert not capture.is_capturing()
        assert capture.stream is None

        if capture.audio:
            capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_device_switching(self, mock_pyaudio_class):
        """Test handling device switches during capture."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream
        mock_stream.read.return_value = self.mock_audio_chunk

        # Initial device
        device_name = "Speakers"

        def get_device_info(*args):
            return {
                "name": device_name,
                "index": 0,
                "isLoopbackDevice": True,
                "maxInputChannels": 2,
                "defaultSampleRate": 48000.0,
            }

        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.side_effect = lambda: {
            "name": device_name
        }
        mock_pyaudio.get_device_info_by_index.side_effect = get_device_info

        capture = SystemAudioCapture(self.config)
        capture.start_capture()

        # Verify initial device
        assert capture._loopback_device["name"] == "Speakers"

        # Switch device
        device_name = "Headphones"
        capture.refresh_devices()

        # Should have new device
        assert capture._loopback_device["name"] == "Headphones"
        assert capture.is_capturing()  # Should restart automatically

        capture.stop_capture()

        if capture.audio:
            capture.audio.terminate()

    @patch("audio_assistant.audio.system.pyaudio.PyAudio")
    def test_silent_audio_periods(self, mock_pyaudio_class):
        """Test handling periods of silence."""
        # Setup mocks
        mock_pyaudio = MagicMock()
        mock_pyaudio_class.return_value = mock_pyaudio

        mock_stream = MagicMock()
        mock_pyaudio.open.return_value = mock_stream

        # Mock device
        mock_pyaudio.get_device_count.return_value = 1
        mock_pyaudio.get_default_output_device_info.return_value = {"name": "Audio"}
        mock_pyaudio.get_device_info_by_index.return_value = {
            "name": "Audio",
            "index": 0,
            "isLoopbackDevice": True,
            "maxInputChannels": 2,
            "defaultSampleRate": 48000.0,
        }

        # Generate silence (all zeros)
        silence_chunk = b"\x00" * (self.config.chunk_size * 2 * 2)  # stereo 16-bit
        mock_stream.read.return_value = silence_chunk

        capture = SystemAudioCapture(self.config)
        capture.start_capture()

        # Capture some silent chunks
        time.sleep(0.2)

        # Should still be capturing
        assert capture.is_capturing()

        # Check we got silent audio
        audio_queue = capture.get_audio_queue()
        assert not audio_queue.empty()

        chunk = audio_queue.get()
        assert chunk == silence_chunk

        capture.stop_capture()

        if capture.audio:
            capture.audio.terminate()
