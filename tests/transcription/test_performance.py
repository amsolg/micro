"""Performance tests for transcription system."""

import time
import numpy as np
from unittest.mock import MagicMock, patch
import pytest

from src.audio_assistant.transcription.engine import TranscriptionEngine, TranscriptionSegment
from src.audio_assistant.transcription.config import TranscriptionConfig


class MockWhisperSegment:
    """Mock whisper segment for performance testing."""
    
    def __init__(self, text: str, start: float, end: float, avg_logprob: float = 0.5):
        self.text = text
        self.start = start
        self.end = end
        self.avg_logprob = avg_logprob


class MockWhisperInfo:
    """Mock whisper transcription info."""
    
    def __init__(self, language: str = "en"):
        self.language = language


class TestTranscriptionPerformance:
    """Performance tests for transcription system."""
    
    def test_audio_conversion_performance(self):
        """Test performance of audio format conversion."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Create large audio sample (10 seconds of 16-bit stereo at 48kHz)
        sample_rate = 48000
        duration = 10.0
        samples = int(sample_rate * duration * 2)  # Stereo
        audio_data = np.random.randint(-32768, 32767, samples, dtype=np.int16)
        audio_bytes = audio_data.tobytes()
        
        # Measure conversion time
        start_time = time.time()
        result = engine._convert_audio_to_array(audio_bytes, channels=2, bit_depth=16)
        conversion_time = time.time() - start_time
        
        # Performance assertions
        assert conversion_time < 0.1, f"Audio conversion took {conversion_time:.3f}s, should be < 0.1s"
        assert len(result) == samples // 2, "Should convert stereo to mono correctly"
        assert result.dtype == np.float32, "Should convert to float32"
        
        print(f"Audio conversion performance: {conversion_time:.3f}s for {duration}s of audio")
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_transcription_latency_benchmark(self, mock_whisper_model):
        """Benchmark transcription latency."""
        config = TranscriptionConfig(
            model_size="tiny.en",
            beam_size=1,  # Faster beam search
            temperature=0.0  # Deterministic
        )
        engine = TranscriptionEngine(config)
        
        # Mock fast transcription
        mock_model = MagicMock()
        
        def fast_transcribe(*args, **kwargs):
            # Simulate fast transcription (50ms)
            time.sleep(0.05)
            return ([MockWhisperSegment("Test transcription", 0.0, 1.0, 0.9)], MockWhisperInfo())
        
        mock_model.transcribe.side_effect = fast_transcribe
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Create 1 second of audio (target for real-time processing)
        sample_rate = 44100
        audio_samples = np.sin(2 * np.pi * 440 * np.linspace(0, 1, sample_rate)).astype(np.float32)
        audio_samples = (audio_samples * 16384).astype(np.int16)
        audio_bytes = audio_samples.tobytes()
        
        # Measure transcription time
        start_time = time.time()
        engine._transcribe_audio_chunk(audio_bytes, "microphone", sample_rate, 1, 16)
        transcription_time = time.time() - start_time
        
        # For real-time processing, transcription should be faster than audio duration
        audio_duration = 1.0  # 1 second of audio
        latency_ratio = transcription_time / audio_duration
        
        assert latency_ratio < 2.0, f"Transcription latency ratio {latency_ratio:.2f} should be < 2.0 for real-time processing"
        
        print(f"Transcription latency: {transcription_time:.3f}s for {audio_duration}s audio (ratio: {latency_ratio:.2f})")
    
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_memory_usage_estimation(self, mock_whisper_model):
        """Test memory usage estimation for different model sizes."""
        model_sizes = ["tiny.en", "base.en", "small.en", "medium.en"]
        
        for model_size in model_sizes:
            config = TranscriptionConfig(model_size=model_size)
            memory_mb = config.estimated_memory_mb
            
            # Memory estimates should be reasonable
            assert 30 <= memory_mb <= 2000, f"Memory estimate {memory_mb}MB for {model_size} seems unreasonable"
            
            print(f"Model {model_size}: estimated {memory_mb}MB memory usage")
    
    def test_configuration_validation_performance(self):
        """Test performance of configuration validation."""
        # Test many rapid config validations (simulating UI updates)
        start_time = time.time()
        
        for i in range(1000):
            config = TranscriptionConfig(
                model_size="small.en",
                beam_size=i % 10 + 1,
                vad_threshold=0.1 + (i % 9) * 0.1
            )
            config.validate()
        
        validation_time = time.time() - start_time
        
        # Validation should be very fast
        assert validation_time < 0.1, f"Config validation took {validation_time:.3f}s for 1000 configs"
        
        print(f"Configuration validation performance: {validation_time:.3f}s for 1000 validations")
    
    def test_segment_processing_performance(self):
        """Test performance of transcription segment processing."""
        # Create many segments rapidly
        segments = []
        start_time = time.time()
        
        for i in range(1000):
            segment = TranscriptionSegment(
                text=f"Test segment {i}",
                confidence=0.5 + (i % 5) * 0.1,
                source="microphone" if i % 2 == 0 else "system",
                timestamp=time.time(),
                start_time=float(i),
                end_time=float(i + 1),
                duration_ms=1000,
                language="en"
            )
            segments.append(segment)
        
        creation_time = time.time() - start_time
        
        # Test serialization performance
        start_time = time.time()
        
        for segment in segments:
            segment_dict = segment.to_dict()
            assert "text" in segment_dict
        
        serialization_time = time.time() - start_time
        
        # Performance assertions
        assert creation_time < 0.1, f"Segment creation took {creation_time:.3f}s for 1000 segments"
        assert serialization_time < 0.1, f"Segment serialization took {serialization_time:.3f}s for 1000 segments"
        
        print(f"Segment creation: {creation_time:.3f}s, serialization: {serialization_time:.3f}s for 1000 segments")
    
    @pytest.mark.slow
    @patch('src.audio_assistant.transcription.engine.WhisperModel')
    def test_sustained_processing_performance(self, mock_whisper_model):
        """Test performance under sustained processing load."""
        config = TranscriptionConfig(model_size="tiny.en")
        engine = TranscriptionEngine(config)
        
        # Mock model with realistic timing
        mock_model = MagicMock()
        
        def realistic_transcribe(*args, **kwargs):
            time.sleep(0.1)  # 100ms transcription time
            return ([MockWhisperSegment("Sustained test", 0.0, 1.0, 0.8)], MockWhisperInfo())
        
        mock_model.transcribe.side_effect = realistic_transcribe
        mock_whisper_model.return_value = mock_model
        
        # Initialize engine
        engine.initialize_model()
        
        # Process multiple chunks and measure performance
        chunk_times = []
        
        for i in range(10):  # Process 10 chunks
            # Create audio chunk
            audio_samples = np.random.randint(-16384, 16383, 22050, dtype=np.int16)  # 0.5s of audio
            audio_bytes = audio_samples.tobytes()
            
            # Measure processing time
            start_time = time.time()
            engine._transcribe_audio_chunk(audio_bytes, "microphone", 44100, 1, 16)
            chunk_time = time.time() - start_time
            chunk_times.append(chunk_time)
        
        # Analyze performance
        avg_time = sum(chunk_times) / len(chunk_times)
        max_time = max(chunk_times)
        min_time = min(chunk_times)
        
        # Performance assertions
        assert avg_time < 0.5, f"Average chunk processing time {avg_time:.3f}s should be < 0.5s"
        assert max_time < 1.0, f"Maximum chunk processing time {max_time:.3f}s should be < 1.0s"
        
        # Check for performance degradation (last chunk shouldn't be much slower than first)
        performance_degradation = chunk_times[-1] / chunk_times[0]
        assert performance_degradation < 2.0, f"Performance degradation {performance_degradation:.2f}x should be < 2.0x"
        
        print(f"Sustained processing - Avg: {avg_time:.3f}s, Min: {min_time:.3f}s, Max: {max_time:.3f}s")
        print(f"Performance degradation factor: {performance_degradation:.2f}x")
    
    def test_concurrent_format_conversion_performance(self):
        """Test performance of concurrent audio format conversions."""
        config = TranscriptionConfig()
        engine = TranscriptionEngine(config)
        
        # Test different audio formats concurrently
        formats = [
            (1, 16, 44100),   # Mono 16-bit 44.1kHz
            (2, 16, 48000),   # Stereo 16-bit 48kHz
            (1, 8, 22050),    # Mono 8-bit 22kHz
            (2, 24, 96000),   # Stereo 24-bit 96kHz
        ]
        
        conversion_times = []
        
        for channels, bit_depth, sample_rate in formats:
            # Create test audio
            samples = sample_rate  # 1 second
            if bit_depth == 8:
                audio_data = np.random.randint(0, 255, samples * channels, dtype=np.uint8)
            elif bit_depth == 16:
                audio_data = np.random.randint(-32768, 32767, samples * channels, dtype=np.int16)
            elif bit_depth == 24:
                # 24-bit as 3 bytes per sample
                audio_data = np.random.randint(-8388608, 8388607, samples * channels, dtype=np.int32)
                # Convert to 24-bit byte format (3 bytes per sample)
                audio_bytes = bytearray()
                for sample in audio_data:
                    # Convert to 24-bit little-endian
                    sample_bytes = (sample & 0xFFFFFF).to_bytes(3, byteorder='little', signed=True)
                    audio_bytes.extend(sample_bytes)
                audio_bytes = bytes(audio_bytes)
            else:
                audio_data = np.random.randint(-2147483648, 2147483647, samples * channels, dtype=np.int32)
            
            if bit_depth != 24:
                audio_bytes = audio_data.tobytes()
            
            # Measure conversion time
            start_time = time.time()
            result = engine._convert_audio_to_array(audio_bytes, channels, bit_depth)
            conversion_time = time.time() - start_time
            conversion_times.append(conversion_time)
            
            # Verify conversion
            assert isinstance(result, np.ndarray)
            assert result.dtype == np.float32
            expected_length = samples if channels == 1 else samples
            assert len(result) == expected_length
            
            print(f"Format {channels}ch/{bit_depth}bit/{sample_rate}Hz: {conversion_time:.3f}s")
        
        # All conversions should be fast
        max_conversion_time = max(conversion_times)
        assert max_conversion_time < 0.2, f"Maximum conversion time {max_conversion_time:.3f}s should be < 0.2s"