"""Integration tests for audio capture functionality."""

import queue
import threading
import time
from unittest.mock import Mock, patch

import pytest

from audio_assistant.audio.config import AudioConfig
from audio_assistant.audio.microphone import MicrophoneCapture


class TestAudioIntegration:
    """Integration tests for audio capture components."""

    @pytest.fixture
    def config(self):
        """Create a test audio configuration."""
        return AudioConfig(
            sample_rate=44100,
            channels=1,
            format_bits=16,
            chunk_size=512,
            max_queue_size=20,
            capture_timeout=0.1,
            max_retry_attempts=3,
            retry_delay=0.05,
        )

    @pytest.fixture
    def mock_audio_environment(self):
        """Create a complete mock audio environment."""
        with patch("audio_assistant.audio.microphone.pyaudio") as mock_pa:
            # Mock PyAudio class and instance
            mock_pyaudio_instance = Mock()
            mock_pa.PyAudio.return_value = mock_pyaudio_instance

            # Mock audio stream
            mock_stream = Mock()
            mock_stream.is_active.return_value = True
            mock_pyaudio_instance.open.return_value = mock_stream

            # Mock device enumeration
            mock_pyaudio_instance.get_device_count.return_value = 3
            mock_pyaudio_instance.get_device_info_by_index.side_effect = [
                {
                    "name": "Default Output",
                    "maxInputChannels": 0,
                    "maxOutputChannels": 2,
                },
                {
                    "name": "Test Microphone",
                    "maxInputChannels": 1,
                    "maxOutputChannels": 0,
                },
                {"name": "USB Headset", "maxInputChannels": 1, "maxOutputChannels": 2},
            ]

            # Mock format constants
            mock_pa.paInt8 = 1
            mock_pa.paInt16 = 2
            mock_pa.paInt24 = 3
            mock_pa.paInt32 = 4

            yield {
                "pyaudio_module": mock_pa,
                "pyaudio_instance": mock_pyaudio_instance,
                "stream": mock_stream,
            }

    def test_end_to_end_capture_flow(self, config, mock_audio_environment):
        """Test complete audio capture flow from start to finish."""
        stream = mock_audio_environment["stream"]

        # Simulate realistic audio data
        audio_chunks = [
            b"\x01\x02" * 256,  # 512 bytes of mock audio data
            b"\x03\x04" * 256,
            b"\x05\x06" * 256,
            b"\x07\x08" * 256,
        ]

        stream.read.side_effect = (
            audio_chunks + [b"\x00\x00" * 256] * 100
        )  # Continue with silence

        capture = MicrophoneCapture(config)

        try:
            # Start capture
            capture.start_capture()
            assert capture.is_capturing()

            # Collect captured audio chunks
            captured_chunks = []
            for _ in range(len(audio_chunks)):
                try:
                    chunk = capture.get_audio_queue().get(timeout=2.0)
                    captured_chunks.append(chunk)
                except queue.Empty:
                    pytest.fail("Audio chunk not received within timeout")

            # Verify all chunks were captured
            assert len(captured_chunks) == len(audio_chunks)
            for original, captured in zip(audio_chunks, captured_chunks):
                assert captured == original

        finally:
            capture.stop_capture()
            assert not capture.is_capturing()

    def test_concurrent_capture_and_processing(self, config, mock_audio_environment):
        """Test concurrent audio capture and processing simulation."""
        stream = mock_audio_environment["stream"]

        # Generate continuous audio data stream
        def generate_audio_chunk(*args, **kwargs):
            return b"\x10\x20" * (config.chunk_size // 2)

        stream.read.side_effect = generate_audio_chunk

        capture = MicrophoneCapture(config)
        processed_chunks = []
        processing_complete = threading.Event()

        def audio_processor():
            """Simulate audio processing in separate thread."""
            audio_queue = capture.get_audio_queue()
            chunk_count = 0

            while chunk_count < 10 and not processing_complete.is_set():
                try:
                    chunk = audio_queue.get(timeout=1.0)
                    processed_chunks.append(len(chunk))
                    chunk_count += 1
                except queue.Empty:
                    continue

            processing_complete.set()

        try:
            # Start capture and processing
            capture.start_capture()
            processor_thread = threading.Thread(target=audio_processor, daemon=True)
            processor_thread.start()

            # Wait for processing to complete
            processing_complete.wait(timeout=5.0)

            # Verify processing occurred
            assert len(processed_chunks) == 10
            expected_chunk_size = config.chunk_size
            assert all(size == expected_chunk_size for size in processed_chunks)

        finally:
            processing_complete.set()
            capture.stop_capture()

    def test_device_disconnection_recovery(self, config, mock_audio_environment):
        """Test recovery from simulated device disconnection."""
        stream = mock_audio_environment["stream"]

        # Simulate device working, then failing, then working again
        call_count = 0

        def simulate_device_behavior(*args, **kwargs):
            nonlocal call_count
            call_count += 1

            if 5 <= call_count <= 7:  # Simulate temporary failure
                raise Exception("Device disconnected")
            return b"\x30\x40" * (config.chunk_size // 2)

        stream.read.side_effect = simulate_device_behavior

        capture = MicrophoneCapture(config)

        try:
            capture.start_capture()

            # Wait for initial capture, error, and recovery
            time.sleep(1.0)

            # Verify capture is still running after recovery
            assert capture.is_capturing()

            # Verify we can still get audio data after recovery
            try:
                chunk = capture.get_audio_queue().get(timeout=2.0)
                assert len(chunk) > 0
            except queue.Empty:
                pytest.fail("No audio data received after recovery")

        finally:
            capture.stop_capture()

    def test_different_audio_configurations(self, mock_audio_environment):
        """Test capture with different audio configurations."""
        stream = mock_audio_environment["stream"]
        pyaudio_instance = mock_audio_environment["pyaudio_instance"]

        configurations = [
            AudioConfig(sample_rate=22050, channels=1, format_bits=8, chunk_size=256),
            AudioConfig(sample_rate=44100, channels=1, format_bits=16, chunk_size=1024),
            AudioConfig(sample_rate=48000, channels=2, format_bits=24, chunk_size=2048),
        ]

        def generate_chunk(chunk_size, sample_width, channels):
            return b"\xff" * (chunk_size * sample_width * channels)

        for i, config in enumerate(configurations):
            expected_chunk_size = config.bytes_per_chunk
            stream.read.return_value = generate_chunk(
                config.chunk_size, config.sample_width, config.channels
            )

            capture = MicrophoneCapture(config)

            try:
                capture.start_capture()

                # Verify stream was opened with correct parameters
                call_args = pyaudio_instance.open.call_args
                assert call_args[1]["channels"] == config.channels
                assert call_args[1]["rate"] == config.sample_rate
                assert call_args[1]["frames_per_buffer"] == config.chunk_size

                # Verify audio data has correct size
                chunk = capture.get_audio_queue().get(timeout=1.0)
                assert len(chunk) == expected_chunk_size

            finally:
                capture.stop_capture()

    def test_long_running_stability(self, config, mock_audio_environment):
        """Test capture stability over extended periods."""
        stream = mock_audio_environment["stream"]

        # Simulate consistent audio stream
        chunk_counter = 0

        def generate_sequential_chunk(*args, **kwargs):
            nonlocal chunk_counter
            chunk_counter += 1
            # Create unique data for each chunk
            return (chunk_counter % 256).to_bytes(1, "big") * config.bytes_per_chunk

        stream.read.side_effect = generate_sequential_chunk

        capture = MicrophoneCapture(config)

        try:
            capture.start_capture()

            # Simulate extended operation
            chunks_received = 0
            start_time = time.time()

            while chunks_received < 50 and (time.time() - start_time) < 10.0:
                try:
                    chunk = capture.get_audio_queue().get(timeout=0.5)
                    chunks_received += 1

                    # Verify chunk integrity
                    assert len(chunk) == config.bytes_per_chunk

                except queue.Empty:
                    continue

            # Verify we received expected number of chunks
            assert chunks_received >= 45  # Allow some tolerance

            # Verify capture is still active
            assert capture.is_capturing()

        finally:
            capture.stop_capture()

    def test_resource_cleanup_integration(self, config, mock_audio_environment):
        """Test that all resources are properly cleaned up."""
        pyaudio_instance = mock_audio_environment["pyaudio_instance"]
        stream = mock_audio_environment["stream"]

        capture = MicrophoneCapture(config)

        # Start and stop capture multiple times
        for _ in range(3):
            capture.start_capture()
            assert capture.is_capturing()

            # Wait briefly for capture to start
            time.sleep(0.1)

            capture.stop_capture()
            assert not capture.is_capturing()

        # Verify final cleanup
        assert stream.close.called
        assert pyaudio_instance.terminate.called

    def test_queue_overflow_handling(self, config, mock_audio_environment):
        """Test behavior when audio queue overflows."""
        stream = mock_audio_environment["stream"]

        # Use small queue for testing overflow
        config.max_queue_size = 3

        # Generate audio faster than it can be consumed
        stream.read.return_value = b"\x55" * config.bytes_per_chunk

        capture = MicrophoneCapture(config)

        try:
            capture.start_capture()

            # Wait for queue to fill and overflow
            time.sleep(0.5)

            # Queue should be full but capture should still be running
            assert capture.is_capturing()
            assert capture.get_audio_queue().qsize() <= config.max_queue_size

            # Verify we can still get data (queue management is working)
            chunk = capture.get_audio_queue().get(timeout=1.0)
            assert len(chunk) == config.bytes_per_chunk

        finally:
            capture.stop_capture()

    def test_context_manager_integration(self, config, mock_audio_environment):
        """Test context manager integration with full capture flow."""
        stream = mock_audio_environment["stream"]
        stream.read.return_value = b"\xaa" * config.bytes_per_chunk

        captured_data = []

        # Use context manager
        with MicrophoneCapture(config) as capture:
            assert capture.is_capturing()

            # Capture some audio data
            for _ in range(5):
                try:
                    chunk = capture.get_audio_queue().get(timeout=1.0)
                    captured_data.append(chunk)
                except queue.Empty:
                    break

        # Verify capture was properly stopped
        assert not capture.is_capturing()
        assert len(captured_data) > 0
