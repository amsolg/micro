"""Tests for transcription engine."""

import queue
import time
import threading
from unittest.mock import MagicMock, patch, Mock
import numpy as np
import pytest

from src.audio_assistant.transcription.engine import TranscriptionEngine, TranscriptionSegment
from src.audio_assistant.transcription.config import TranscriptionConfig
from src.audio_assistant.audio.microphone import MicrophoneCapture
from src.audio_assistant.audio.system import SystemAudioCapture


class TestTranscriptionSegment:
    """Test TranscriptionSegment data class."""
    
    def test_valid_segment(self):
        """Test creating a valid transcription segment."""
        segment = TranscriptionSegment(
            text="Hello world",
            confidence=0.95,
            source="microphone",
            timestamp=time.time(),
            start_time=0.0,
            end_time=2.0,
            duration_ms=2000,
            language="en"
        )
        
        assert segment.text == "Hello world"
        assert segment.confidence == 0.95
        assert segment.source == "microphone"
        assert segment.duration_ms == 2000
        assert segment.language == "en"
    
    def test_validation_confidence(self):
        """Test confidence validation."""
        # Valid confidence values
        segment = TranscriptionSegment(
            text="test", confidence=0.0, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
        )
        assert segment.confidence == 0.0
        
        segment = TranscriptionSegment(
            text="test", confidence=1.0, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
        )
        assert segment.confidence == 1.0
        
        # Invalid confidence values
        with pytest.raises(ValueError, match="Confidence must be 0.0-1.0"):
            TranscriptionSegment(
                text="test", confidence=-0.1, source="microphone",
                timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
            )
        
        with pytest.raises(ValueError, match="Confidence must be 0.0-1.0"):
            TranscriptionSegment(
                text="test", confidence=1.1, source="microphone",
                timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
            )
    
    def test_validation_duration(self):
        """Test duration validation."""
        # Valid duration
        segment = TranscriptionSegment(
            text="test", confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=0
        )
        assert segment.duration_ms == 0
        
        # Invalid duration
        with pytest.raises(ValueError, match="Duration must be >= 0"):
            TranscriptionSegment(
                text="test", confidence=0.5, source="microphone",
                timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=-1
            )
    
    def test_validation_timing(self):
        """Test timing validation."""
        # Valid timing
        segment = TranscriptionSegment(
            text="test", confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
        )
        assert segment.start_time == 0.0
        assert segment.end_time == 1.0
        
        # Equal start and end times (valid)
        segment = TranscriptionSegment(
            text="test", confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=1.0, end_time=1.0, duration_ms=0
        )
        assert segment.start_time == segment.end_time
        
        # Invalid timing (end < start)
        with pytest.raises(ValueError, match="End time .* must be >= start time"):
            TranscriptionSegment(
                text="test", confidence=0.5, source="microphone",
                timestamp=time.time(), start_time=2.0, end_time=1.0, duration_ms=1000
            )
    
    def test_validation_source(self):
        """Test source validation."""
        # Valid sources
        for source in ["microphone", "system"]:
            segment = TranscriptionSegment(
                text="test", confidence=0.5, source=source,
                timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
            )
            assert segment.source == source
        
        # Invalid source
        with pytest.raises(ValueError, match="Source must be 'microphone' or 'system'"):
            TranscriptionSegment(
                text="test", confidence=0.5, source="invalid",
                timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
            )
    
    def test_words_per_second(self):
        """Test words per second calculation."""
        # Normal case
        segment = TranscriptionSegment(
            text="Hello world test message",  # 4 words
            confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=2.0, duration_ms=2000  # 2 seconds
        )
        assert segment.words_per_second == 2.0  # 4 words / 2 seconds
        
        # Short duration (< 100ms)
        segment = TranscriptionSegment(
            text="Hello world",
            confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=0.05, duration_ms=50
        )
        assert segment.words_per_second == 0.0  # Should return 0 for very short durations
        
        # Single word
        segment = TranscriptionSegment(
            text="Hello",
            confidence=0.5, source="microphone",
            timestamp=time.time(), start_time=0.0, end_time=1.0, duration_ms=1000
        )
        assert segment.words_per_second == 1.0
    
    def test_to_dict(self):
        """Test segment serialization to dictionary."""
        timestamp = time.time()
        segment = TranscriptionSegment(
            text="Hello world",
            confidence=0.95,
            source="microphone",
            timestamp=timestamp,
            start_time=0.0,
            end_time=2.0,
            duration_ms=2000,
            language="en"
        )
        
        segment_dict = segment.to_dict()
        
        expected_keys = {
            "text", "confidence", "source", "timestamp",
            "start_time", "end_time", "duration_ms", "language", "words_per_second"
        }
        assert set(segment_dict.keys()) == expected_keys
        
        assert segment_dict["text"] == "Hello world"
        assert segment_dict["confidence"] == 0.95
        assert segment_dict["source"] == "microphone"
        assert segment_dict["timestamp"] == timestamp
        assert segment_dict["start_time"] == 0.0
        assert segment_dict["end_time"] == 2.0
        assert segment_dict["duration_ms"] == 2000
        assert segment_dict["language"] == "en"
        assert segment_dict["words_per_second"] == 1.0  # 2 words / 2 seconds


class TestTranscriptionEngine:
    """Test TranscriptionEngine class."""
    
    def test_initialization(self):
        """Test engine initialization."""
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        assert engine.config == config
        assert engine._model is None
        assert engine._is_processing is False
        assert engine._mic_capture is None
        assert engine._system_capture is None
        assert isinstance(engine._result_queue, queue.Queue)
    
    def test_initialization_invalid_config(self):
        """Test initialization with invalid config."""
        config = TranscriptionConfig(beam_size=0)  # Invalid
        
        # This should raise during config validation in __init__
        with pytest.raises(ValueError):
            TranscriptionEngine(config)
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_initialize_model_success(self, mock_whisper_model):
        """Test successful model initialization."""
        config = TranscriptionConfig(model_size="tiny.en", device="cpu")
        engine = TranscriptionEngine(config)
        
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        
        engine.initialize_model()
        
        assert engine._model == mock_model
        mock_whisper_model.assert_called_once_with(
            "tiny.en",
            device="cpu",
            compute_type="float16",
            download_root=None,
            local_files_only=False
        )
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_initialize_model_auto_device(self, mock_whisper_model):
        """Test model initialization with auto device detection."""
        config = TranscriptionConfig(device="auto")
        engine = TranscriptionEngine(config)
        
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        
        # Mock torch availability
        with patch('src.audio_assistant.transcription.engine.torch') as mock_torch:
            mock_torch.cuda.is_available.return_value = True
            engine.initialize_model()
            
            # Should use CUDA when available
            mock_whisper_model.assert_called_once()
            call_args = mock_whisper_model.call_args
            assert call_args[1]["device"] == "cuda"
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_initialize_model_auto_device_no_cuda(self, mock_whisper_model):
        """Test model initialization with auto device detection (no CUDA)."""
        config = TranscriptionConfig(device="auto")
        engine = TranscriptionEngine(config)
        
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        
        # Mock torch not available
        with patch('src.audio_assistant.transcription.engine.torch', side_effect=ImportError):
            engine.initialize_model()
            
            # Should fall back to CPU
            mock_whisper_model.assert_called_once()
            call_args = mock_whisper_model.call_args
            assert call_args[1]["device"] == "cpu"
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_initialize_model_failure(self, mock_whisper_model):
        """Test model initialization failure."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        mock_whisper_model.side_effect = RuntimeError("Model loading failed")
        
        with pytest.raises(RuntimeError, match="Failed to load transcription model"):
            engine.initialize_model()
        
        assert engine._model is None
    
    def test_set_audio_sources(self):
        """Test setting audio sources."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        mock_mic = MagicMock(spec=MicrophoneCapture)
        mock_system = MagicMock(spec=SystemAudioCapture)
        
        engine.set_audio_sources(mic_capture=mock_mic, system_capture=mock_system)
        
        assert engine._mic_capture == mock_mic
        assert engine._system_capture == mock_system
    
    def test_set_callbacks(self):
        """Test setting callbacks."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        mic_callback = MagicMock()
        system_callback = MagicMock()
        
        engine.set_callbacks(mic_callback=mic_callback, system_callback=system_callback)
        
        assert engine._mic_callback == mic_callback
        assert engine._system_callback == system_callback
    
    def test_start_processing_no_model(self):
        """Test starting processing without model initialization."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        with pytest.raises(RuntimeError, match="Model not initialized"):
            engine.start_processing()
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_start_processing_already_active(self, mock_whisper_model):
        """Test starting processing when already active."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Initialize model
        mock_whisper_model.return_value = MagicMock()
        engine.initialize_model()
        
        # Set processing flag
        engine._is_processing = True
        
        # This should not raise and should not start new threads
        engine.start_processing()
        
        # Verify no threads were started
        assert engine._mic_thread is None
        assert engine._system_thread is None
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_start_stop_processing(self, mock_whisper_model):
        """Test starting and stopping processing."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Initialize model
        mock_whisper_model.return_value = MagicMock()
        engine.initialize_model()
        
        # Set mock audio sources
        mock_mic = MagicMock(spec=MicrophoneCapture)
        mock_system = MagicMock(spec=SystemAudioCapture)
        engine.set_audio_sources(mic_capture=mock_mic, system_capture=mock_system)
        
        # Start processing
        engine.start_processing()
        
        assert engine._is_processing is True
        assert engine._mic_thread is not None
        assert engine._system_thread is not None
        
        # Stop processing
        engine.stop_processing()
        
        assert engine._is_processing is False
    
    def test_get_transcription_results(self):
        """Test getting transcription results queue."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        result_queue = engine.get_transcription_results()
        assert isinstance(result_queue, queue.Queue)
        assert result_queue == engine._result_queue
    
    def test_is_processing(self):
        """Test processing status check."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        assert engine.is_processing() is False
        
        engine._is_processing = True
        assert engine.is_processing() is True
    
    def test_get_statistics(self):
        """Test getting statistics."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        stats = engine.get_statistics()
        
        expected_keys = {
            "mic_chunks_processed", "system_chunks_processed",
            "total_transcription_time", "model_load_time", "start_time"
        }
        assert set(stats.keys()) >= expected_keys
        
        # Test with start_time set
        engine._stats["start_time"] = time.time()
        stats = engine.get_statistics()
        assert "uptime_seconds" in stats
    
    def test_convert_audio_to_array_16bit_mono(self):
        """Test audio conversion for 16-bit mono audio."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Create test audio data (16-bit mono)
        audio_samples = np.array([100, -200, 300, -400], dtype=np.int16)
        audio_bytes = audio_samples.tobytes()
        
        result = engine._convert_audio_to_array(audio_bytes, channels=1, bit_depth=16)
        
        # Should be normalized to [-1, 1] range
        expected = audio_samples.astype(np.float32) / 32768.0
        np.testing.assert_array_almost_equal(result, expected)
    
    def test_convert_audio_to_array_16bit_stereo(self):
        """Test audio conversion for 16-bit stereo audio."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Create test audio data (16-bit stereo)
        left_channel = np.array([100, 300], dtype=np.int16)
        right_channel = np.array([-200, -400], dtype=np.int16)
        stereo_samples = np.column_stack([left_channel, right_channel]).flatten()
        audio_bytes = stereo_samples.tobytes()
        
        result = engine._convert_audio_to_array(audio_bytes, channels=2, bit_depth=16)
        
        # Should be averaged to mono and normalized
        expected_mono = (left_channel + right_channel) / 2
        expected = expected_mono.astype(np.float32) / 32768.0
        np.testing.assert_array_almost_equal(result, expected)
    
    def test_convert_audio_to_array_8bit(self):
        """Test audio conversion for 8-bit audio."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Create test audio data (8-bit unsigned)
        audio_samples = np.array([100, 200, 50, 150], dtype=np.uint8)
        audio_bytes = audio_samples.tobytes()
        
        result = engine._convert_audio_to_array(audio_bytes, channels=1, bit_depth=8)
        
        # Should be converted to signed and normalized
        expected = (audio_samples.astype(np.int16) - 128).astype(np.float32) / 128.0
        np.testing.assert_array_almost_equal(result, expected)
    
    def test_convert_audio_to_array_unsupported_bit_depth(self):
        """Test audio conversion with unsupported bit depth."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        audio_bytes = b'\x00\x01\x02\x03'
        
        with pytest.raises(ValueError, match="Unsupported bit depth: 12"):
            engine._convert_audio_to_array(audio_bytes, channels=1, bit_depth=12)
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_transcribe_audio_chunk_silent(self, mock_whisper_model):
        """Test transcribing silent audio chunk."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Initialize model
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        engine.initialize_model()
        
        # Create silent audio (all zeros)
        silent_audio = np.zeros(1000, dtype=np.int16)
        audio_bytes = silent_audio.tobytes()
        
        # This should skip transcription due to silence detection
        engine._transcribe_audio_chunk(audio_bytes, "microphone", 44100, 1, 16)
        
        # Model should not be called for silent audio
        mock_model.transcribe.assert_not_called()
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_transcribe_audio_chunk_too_short(self, mock_whisper_model):
        """Test transcribing audio chunk that's too short."""
        config = TranscriptionConfig(min_audio_length_ms=1000)  # 1 second minimum
        engine = TranscriptionEngine(config)
        
        # Initialize model
        mock_model = MagicMock()
        mock_whisper_model.return_value = mock_model
        engine.initialize_model()
        
        # Create short audio (less than minimum)
        short_audio = np.array([100, -200, 300], dtype=np.int16)  # Very short
        audio_bytes = short_audio.tobytes()
        
        # This should skip transcription due to length
        engine._transcribe_audio_chunk(audio_bytes, "microphone", 44100, 1, 16)
        
        # Model should not be called for too-short audio
        mock_model.transcribe.assert_not_called()