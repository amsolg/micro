"""Integration tests for transcription system."""

import queue
import time
import numpy as np
from unittest.mock import MagicMock, patch, Mock
import pytest

from src.audio_assistant.transcription.engine import TranscriptionEngine, TranscriptionSegment
from src.audio_assistant.transcription.config import TranscriptionConfig
from src.audio_assistant.audio.microphone import MicrophoneCapture
from src.audio_assistant.audio.system import SystemAudioCapture


class MockWhisperSegment:
    """Mock whisper segment for testing."""
    
    def __init__(self, text: str, start: float, end: float, avg_logprob: float = 0.5):
        self.text = text
        self.start = start
        self.end = end
        self.avg_logprob = avg_logprob


class MockWhisperInfo:
    """Mock whisper transcription info."""
    
    def __init__(self, language: str = "en"):
        self.language = language


class TestTranscriptionIntegration:
    """Integration tests for transcription system."""
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_end_to_end_microphone_transcription(self, mock_whisper_model):
        """Test complete microphone transcription flow."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        mock_segments = [
            MockWhisperSegment("Hello world", 0.0, 2.0, 0.9),
            MockWhisperSegment("How are you", 2.0, 4.0, 0.8)
        ]
        mock_info = MockWhisperInfo("en")
        mock_model.transcribe.return_value = (mock_segments, mock_info)
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock microphone capture
        mock_mic = MagicMock(spec=MicrophoneCapture)
        audio_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = audio_queue
        
        # Set up engine
        engine.set_audio_sources(mic_capture=mock_mic)
        
        # Callback to collect results
        transcription_results = []
        
        def mic_callback(segment: TranscriptionSegment):
            transcription_results.append(segment)
        
        engine.set_callbacks(mic_callback=mic_callback)
        
        # Create test audio data (1 second of 16-bit mono at 44.1kHz)
        sample_rate = 44100
        audio_samples = np.sin(2 * np.pi * 440 * np.linspace(0, 1, sample_rate)).astype(np.float32)
        audio_samples = (audio_samples * 16384).astype(np.int16)  # Convert to 16-bit
        
        # Split into chunks and add to queue
        chunk_size = 1024
        for i in range(0, len(audio_samples), chunk_size):
            chunk = audio_samples[i:i+chunk_size]
            audio_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait a bit for processing
        time.sleep(0.5)
        
        # Stop processing
        engine.stop_processing()
        
        # Verify results
        assert len(transcription_results) >= 1  # Should have some transcriptions
        
        for result in transcription_results:
            assert isinstance(result, TranscriptionSegment)
            assert result.source == "microphone"
            assert result.confidence > 0
            assert len(result.text) > 0
            assert result.language == "en"
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_end_to_end_system_audio_transcription(self, mock_whisper_model):
        """Test complete system audio transcription flow."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        mock_segments = [MockWhisperSegment("System audio test", 0.0, 3.0, 0.85)]
        mock_info = MockWhisperInfo("en")
        mock_model.transcribe.return_value = (mock_segments, mock_info)
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock system capture
        mock_system = MagicMock(spec=SystemAudioCapture)
        audio_queue = queue.Queue()
        mock_system.get_audio_queue.return_value = audio_queue
        
        # Set up engine
        engine.set_audio_sources(system_capture=mock_system)
        
        # Callback to collect results
        transcription_results = []
        
        def system_callback(segment: TranscriptionSegment):
            transcription_results.append(segment)
        
        engine.set_callbacks(system_callback=system_callback)
        
        # Create test stereo audio data (1 second of 16-bit stereo at 48kHz)
        sample_rate = 48000
        duration = 1.0
        t = np.linspace(0, duration, int(sample_rate * duration))
        left_channel = (np.sin(2 * np.pi * 440 * t) * 16384).astype(np.int16)
        right_channel = (np.sin(2 * np.pi * 880 * t) * 16384).astype(np.int16)
        stereo_samples = np.column_stack([left_channel, right_channel]).flatten()
        
        # Split into chunks and add to queue
        chunk_size = 2048  # Larger chunks for system audio
        for i in range(0, len(stereo_samples), chunk_size):
            chunk = stereo_samples[i:i+chunk_size]
            audio_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait a bit for processing
        time.sleep(0.5)
        
        # Stop processing
        engine.stop_processing()
        
        # Verify results
        assert len(transcription_results) >= 1  # Should have some transcriptions
        
        for result in transcription_results:
            assert isinstance(result, TranscriptionSegment)
            assert result.source == "system"
            assert result.confidence > 0
            assert len(result.text) > 0
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_dual_source_transcription(self, mock_whisper_model):
        """Test transcribing from both microphone and system audio simultaneously."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        
        def mock_transcribe_side_effect(audio, **kwargs):
            # Return different text based on audio characteristics
            if len(audio) > 50000:  # Longer audio assumed to be system
                return ([MockWhisperSegment("System audio content", 0.0, 2.0, 0.8)], MockWhisperInfo())
            else:  # Shorter audio assumed to be microphone
                return ([MockWhisperSegment("Microphone content", 0.0, 1.0, 0.9)], MockWhisperInfo())
        
        mock_model.transcribe.side_effect = mock_transcribe_side_effect
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock captures
        mock_mic = MagicMock(spec=MicrophoneCapture)
        mic_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = mic_queue
        
        mock_system = MagicMock(spec=SystemAudioCapture)
        system_queue = queue.Queue()
        mock_system.get_audio_queue.return_value = system_queue
        
        # Set up engine
        engine.set_audio_sources(mic_capture=mock_mic, system_capture=mock_system)
        
        # Collect results
        mic_results = []
        system_results = []
        
        def mic_callback(segment: TranscriptionSegment):
            mic_results.append(segment)
        
        def system_callback(segment: TranscriptionSegment):
            system_results.append(segment)
        
        engine.set_callbacks(mic_callback=mic_callback, system_callback=system_callback)
        
        # Add different audio to each queue
        # Microphone: smaller chunks, mono
        mic_samples = np.sin(2 * np.pi * 440 * np.linspace(0, 1, 22050)).astype(np.float32)
        mic_samples = (mic_samples * 16384).astype(np.int16)
        for i in range(0, len(mic_samples), 1024):
            chunk = mic_samples[i:i+1024]
            mic_queue.put(chunk.tobytes())
        
        # System: larger chunks, stereo
        system_samples = np.sin(2 * np.pi * 880 * np.linspace(0, 2, 96000)).astype(np.float32)
        system_samples = (system_samples * 16384).astype(np.int16)
        stereo_samples = np.column_stack([system_samples, system_samples]).flatten()
        for i in range(0, len(stereo_samples), 4096):
            chunk = stereo_samples[i:i+4096]
            system_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait for processing
        time.sleep(1.0)
        
        # Stop processing
        engine.stop_processing()
        
        # Verify both sources produced results
        assert len(mic_results) > 0, "Microphone should produce transcription results"
        assert len(system_results) > 0, "System audio should produce transcription results"
        
        # Verify source attribution
        for result in mic_results:
            assert result.source == "microphone"
        
        for result in system_results:
            assert result.source == "system"
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_result_queue_integration(self, mock_whisper_model):
        """Test integration with result queue."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        mock_segments = [MockWhisperSegment("Queue test", 0.0, 1.0, 0.9)]
        mock_info = MockWhisperInfo("en")
        mock_model.transcribe.return_value = (mock_segments, mock_info)
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock microphone capture
        mock_mic = MagicMock(spec=MicrophoneCapture)
        audio_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = audio_queue
        
        # Set up engine (no callbacks this time, use queue directly)
        engine.set_audio_sources(mic_capture=mock_mic)
        
        # Add audio data
        audio_samples = np.sin(2 * np.pi * 440 * np.linspace(0, 1, 44100)).astype(np.float32)
        audio_samples = (audio_samples * 16384).astype(np.int16)
        
        for i in range(0, len(audio_samples), 1024):
            chunk = audio_samples[i:i+1024]
            audio_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait for processing
        time.sleep(0.5)
        
        # Stop processing
        engine.stop_processing()
        
        # Check result queue
        result_queue = engine.get_transcription_results()
        results = []
        
        try:
            while True:
                result = result_queue.get_nowait()
                results.append(result)
        except queue.Empty:
            pass
        
        # Verify results in queue
        assert len(results) > 0
        for result in results:
            assert isinstance(result, TranscriptionSegment)
            assert result.source == "microphone"
            assert result.text == "Queue test"
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_error_handling_during_transcription(self, mock_whisper_model):
        """Test error handling during transcription processing."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model that raises an error
        mock_model = MagicMock()
        mock_model.transcribe.side_effect = RuntimeError("Transcription failed")
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock microphone capture
        mock_mic = MagicMock(spec=MicrophoneCapture)
        audio_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = audio_queue
        
        # Set up engine
        engine.set_audio_sources(mic_capture=mock_mic)
        
        # Track callback calls
        callback_calls = []
        
        def mic_callback(segment: TranscriptionSegment):
            callback_calls.append(segment)
        
        engine.set_callbacks(mic_callback=mic_callback)
        
        # Add audio data
        audio_samples = np.ones(44100, dtype=np.int16) * 1000  # Non-silent audio
        
        for i in range(0, len(audio_samples), 1024):
            chunk = audio_samples[i:i+1024]
            audio_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait for processing (errors should be handled gracefully)
        time.sleep(0.5)
        
        # Stop processing (should not hang or crash)
        engine.stop_processing()
        
        # Verify no callbacks were made due to errors
        assert len(callback_calls) == 0
        
        # Verify result queue is empty
        result_queue = engine.get_transcription_results()
        assert result_queue.qsize() == 0
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_empty_queue_handling(self, mock_whisper_model):
        """Test handling of empty audio queues."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock captures with empty queues
        mock_mic = MagicMock(spec=MicrophoneCapture)
        empty_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = empty_queue
        
        # Set up engine
        engine.set_audio_sources(mic_capture=mock_mic)
        
        # Start processing
        engine.start_processing()
        
        # Wait briefly (should handle empty queues gracefully)
        time.sleep(0.2)
        
        # Stop processing
        engine.stop_processing()
        
        # Verify no transcription attempts were made
        mock_model.transcribe.assert_not_called()
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_statistics_integration(self, mock_whisper_model):
        """Test statistics collection during processing."""
        # Setup
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock whisper model
        mock_model = MagicMock()
        mock_segments = [MockWhisperSegment("Stats test", 0.0, 1.0, 0.9)]
        mock_info = MockWhisperInfo("en")
        mock_model.transcribe.return_value = (mock_segments, mock_info)
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create mock captures
        mock_mic = MagicMock(spec=MicrophoneCapture)
        mic_queue = queue.Queue()
        mock_mic.get_audio_queue.return_value = mic_queue
        
        mock_system = MagicMock(spec=SystemAudioCapture)
        system_queue = queue.Queue()
        mock_system.get_audio_queue.return_value = system_queue
        
        # Set up engine
        engine.set_audio_sources(mic_capture=mock_mic, system_capture=mock_system)
        
        # Add audio to both queues
        audio_samples = np.ones(44100, dtype=np.int16) * 1000
        
        # Add multiple chunks to mic queue
        for i in range(0, len(audio_samples), 1024):
            chunk = audio_samples[i:i+1024]
            mic_queue.put(chunk.tobytes())
        
        # Add chunks to system queue (stereo)
        stereo_samples = np.column_stack([audio_samples, audio_samples]).flatten()
        for i in range(0, len(stereo_samples), 4096):
            chunk = stereo_samples[i:i+4096]
            system_queue.put(chunk.tobytes())
        
        # Start processing
        engine.start_processing()
        
        # Wait for processing
        time.sleep(0.5)
        
        # Stop processing
        engine.stop_processing()
        
        # Check statistics
        stats = engine.get_statistics()
        
        assert stats["mic_chunks_processed"] > 0
        assert stats["system_chunks_processed"] > 0
        assert stats["total_transcription_time"] > 0
        assert "uptime_seconds" in stats  # Should be calculated since start_time was set