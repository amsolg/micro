"""Tests for transcription configuration."""

import pytest
from src.audio_assistant.transcription.config import TranscriptionConfig


class TestTranscriptionConfig:
    """Test TranscriptionConfig class."""
    
    def test_default_config(self):
        """Test default configuration values."""
        config = TranscriptionConfig()
        
        assert config.model_size == "small.en"
        assert config.device == "auto"
        assert config.compute_type == "int8"
        assert config.beam_size == 5
        assert config.best_of == 5
        assert config.vad_filter is True
        assert config.chunk_length_s == 30.0
        assert config.max_concurrent_chunks == 2
        assert config.min_audio_length_ms == 100
        assert config.processing_timeout_s == 10.0
    
    def test_custom_config(self):
        """Test custom configuration values.""" 
        config = TranscriptionConfig(
            model_size="base.en",
            device="cpu",
            beam_size=3,
            vad_filter=False,
            chunk_length_s=15.0
        )
        
        assert config.model_size == "base.en"
        assert config.device == "cpu"
        assert config.beam_size == 3
        assert config.vad_filter is False
        assert config.chunk_length_s == 15.0
    
    def test_validation_beam_size(self):
        """Test beam_size validation."""
        # Valid beam_size
        config = TranscriptionConfig(beam_size=1)
        config.validate()  # Should not raise
        
        # Invalid beam_size
        with pytest.raises(ValueError, match="beam_size must be >= 1"):
            TranscriptionConfig(beam_size=0)
    
    def test_validation_best_of(self):
        """Test best_of validation."""
        # Valid best_of
        config = TranscriptionConfig(best_of=1, beam_size=1)
        config.validate()  # Should not raise
        
        # Invalid best_of (less than beam_size)
        with pytest.raises(ValueError, match="best_of .* must be >= beam_size"):
            TranscriptionConfig(best_of=1, beam_size=2)
    
    def test_validation_vad_threshold(self):
        """Test VAD threshold validation."""
        # Valid thresholds
        config = TranscriptionConfig(vad_threshold=0.0)
        config.validate()  # Should not raise
        
        config = TranscriptionConfig(vad_threshold=1.0)
        config.validate()  # Should not raise
        
        # Invalid thresholds
        with pytest.raises(ValueError, match="vad_threshold must be 0.0-1.0"):
            TranscriptionConfig(vad_threshold=-0.1)
        
        with pytest.raises(ValueError, match="vad_threshold must be 0.0-1.0"):
            TranscriptionConfig(vad_threshold=1.1)
    
    def test_validation_timing_parameters(self):
        """Test timing parameter validation."""
        # Invalid chunk_length_s
        with pytest.raises(ValueError, match="chunk_length_s must be > 0"):
            TranscriptionConfig(chunk_length_s=0)
        
        # Invalid min_silence_duration_ms
        with pytest.raises(ValueError, match="min_silence_duration_ms must be >= 0"):
            TranscriptionConfig(min_silence_duration_ms=-1)
        
        # Invalid min_audio_length_ms
        with pytest.raises(ValueError, match="min_audio_length_ms must be >= 0"):
            TranscriptionConfig(min_audio_length_ms=-1)
        
        # Invalid processing_timeout_s
        with pytest.raises(ValueError, match="processing_timeout_s must be > 0"):
            TranscriptionConfig(processing_timeout_s=0)
    
    def test_validation_concurrent_chunks(self):
        """Test concurrent chunks validation."""
        # Valid concurrent chunks
        config = TranscriptionConfig(max_concurrent_chunks=1)
        config.validate()  # Should not raise
        
        # Invalid concurrent chunks
        with pytest.raises(ValueError, match="max_concurrent_chunks must be >= 1"):
            TranscriptionConfig(max_concurrent_chunks=0)
    
    def test_is_english_only(self):
        """Test English-only model detection."""
        # English-only models
        config = TranscriptionConfig(model_size="tiny.en")
        assert config.is_english_only is True
        
        config = TranscriptionConfig(model_size="small.en")
        assert config.is_english_only is True
        
        # Multilingual models
        config = TranscriptionConfig(model_size="tiny")
        assert config.is_english_only is False
        
        config = TranscriptionConfig(model_size="large-v3")
        assert config.is_english_only is False
    
    def test_estimated_memory_mb(self):
        """Test memory estimation."""
        # Small model with default int8
        config = TranscriptionConfig(model_size="small.en")
        memory = config.estimated_memory_mb
        assert memory == int(244 * 0.75)  # Expected value for small model with int8
        
        # Small model with float32
        config = TranscriptionConfig(model_size="small.en", compute_type="float32")
        memory = config.estimated_memory_mb
        assert memory == int(244 * 1.5)  # 1.5x multiplier for float32
        
        # Small model with int8 (default)
        config = TranscriptionConfig(model_size="small.en", compute_type="int8")
        memory = config.estimated_memory_mb
        assert memory == int(244 * 0.75)  # 0.75x multiplier for int8
        
        # Large model with default int8
        config = TranscriptionConfig(model_size="large-v3")
        memory = config.estimated_memory_mb
        assert memory == int(1550 * 0.75)  # Expected value for large model with int8
    
    def test_to_dict(self):
        """Test configuration serialization to dictionary."""
        config = TranscriptionConfig(
            model_size="base.en",
            device="cpu",
            beam_size=3,
            vad_filter=False
        )
        
        config_dict = config.to_dict()
        
        # Check that all expected keys are present
        expected_keys = {
            "model_size", "device", "compute_type", "beam_size", "best_of",
            "patience", "length_penalty", "repetition_penalty", "no_repeat_ngram_size",
            "temperature", "chunk_length_s", "vad_filter", "vad_threshold",
            "min_silence_duration_ms", "max_concurrent_chunks", "min_audio_length_ms",
            "processing_timeout_s", "download_root", "local_files_only"
        }
        
        assert set(config_dict.keys()) == expected_keys
        
        # Check specific values
        assert config_dict["model_size"] == "base.en"
        assert config_dict["device"] == "cpu"
        assert config_dict["beam_size"] == 3
        assert config_dict["vad_filter"] is False
    
    def test_post_init_validation(self):
        """Test that validation is called during initialization."""
        # This should raise during __post_init__
        with pytest.raises(ValueError, match="beam_size must be >= 1"):
            TranscriptionConfig(beam_size=0)
    
    def test_all_model_sizes_supported(self):
        """Test that all supported model sizes can be initialized."""
        supported_models = [
            "tiny", "tiny.en", "base", "base.en", "small", "small.en",
            "medium", "medium.en", "large-v1", "large-v2", "large-v3"
        ]
        
        for model_size in supported_models:
            config = TranscriptionConfig(model_size=model_size)
            assert config.model_size == model_size
            config.validate()  # Should not raise
    
    def test_all_devices_supported(self):
        """Test that all supported devices can be initialized."""
        supported_devices = ["cpu", "cuda", "auto"]
        
        for device in supported_devices:
            config = TranscriptionConfig(device=device)
            assert config.device == device
            config.validate()  # Should not raise