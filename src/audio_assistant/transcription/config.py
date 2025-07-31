"""Configuration for transcription engine settings."""

import logging
from dataclasses import dataclass
from typing import Optional, Literal

logger = logging.getLogger(__name__)


DeviceType = Literal["cpu", "cuda", "auto"]
ModelSize = Literal["tiny", "tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en", "large-v1", "large-v2", "large-v3", "distil-large-v2", "distil-large-v3"]
LanguageCode = Literal["fr", "en", "auto"]  # French, English, or Auto-detect


@dataclass
class TranscriptionConfig:
    """Configuration for transcription engine.
    
    This configuration class manages all settings for the faster-whisper
    transcription engine including model selection, device settings, and
    processing parameters for optimal performance.
    """
    
    # Model settings - optimized for 24/7 operation
    model_size: ModelSize = "base"  # Use base model like examples (not base.en for better language detection)
    device: DeviceType = "cuda"  # Use CUDA by default for GPU acceleration
    compute_type: str = "int8_float16"  # Optimal GPU compute type for speed/memory balance
    
    # Processing settings
    beam_size: int = 5
    best_of: int = 5
    patience: float = 1.0
    length_penalty: float = 1.0
    repetition_penalty: float = 1.0
    no_repeat_ngram_size: int = 0
    temperature: float = 0.0
    
    # Audio processing - match internet examples
    chunk_length_s: float = 30.0  # Maximum chunk length in seconds  
    vad_filter: bool = True  # Enable VAD to prevent hallucinations on silence
    vad_threshold: float = 0.5  # Standard threshold like examples
    min_silence_duration_ms: int = 500  # Standard like examples
    
    # Performance settings - match internet examples  
    max_concurrent_chunks: int = 2  # Allow some concurrency like examples
    min_audio_length_ms: int = 100  # Lower threshold like examples
    processing_timeout_s: float = 10.0  # Standard timeout like examples
    
    # Model caching
    download_root: Optional[str] = None  # Custom model download directory
    local_files_only: bool = False  # Only use local model files
    
    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        self.validate()
    
    def validate(self) -> None:
        """Validate all configuration parameters.
        
        Raises:
            ValueError: If any configuration parameter is invalid.
        """
        # Validate beam_size and best_of
        if self.beam_size < 1:
            raise ValueError(f"beam_size must be >= 1, got {self.beam_size}")
        if self.best_of < 1:
            raise ValueError(f"best_of must be >= 1, got {self.best_of}")
        if self.best_of < self.beam_size:
            raise ValueError(f"best_of ({self.best_of}) must be >= beam_size ({self.beam_size})")
        
        # Validate probability thresholds
        if not 0.0 <= self.vad_threshold <= 1.0:
            raise ValueError(f"vad_threshold must be 0.0-1.0, got {self.vad_threshold}")
        
        # Validate timing parameters
        if self.chunk_length_s <= 0:
            raise ValueError(f"chunk_length_s must be > 0, got {self.chunk_length_s}")
        if self.min_silence_duration_ms < 0:
            raise ValueError(f"min_silence_duration_ms must be >= 0, got {self.min_silence_duration_ms}")
        if self.min_audio_length_ms < 0:
            raise ValueError(f"min_audio_length_ms must be >= 0, got {self.min_audio_length_ms}")
        if self.processing_timeout_s <= 0:
            raise ValueError(f"processing_timeout_s must be > 0, got {self.processing_timeout_s}")
        
        # Validate concurrent processing
        if self.max_concurrent_chunks < 1:
            raise ValueError(f"max_concurrent_chunks must be >= 1, got {self.max_concurrent_chunks}")
        
        logger.debug(f"TranscriptionConfig validated: model={self.model_size}, device={self.device}")
    
    @property
    def is_english_only(self) -> bool:
        """Check if the model is English-only.
        
        Returns:
            True if model is English-only, False otherwise.
        """
        return self.model_size.endswith(".en")
    
    @property
    def estimated_memory_mb(self) -> int:
        """Estimate memory usage for the model.
        
        Returns:
            Estimated memory usage in MB.
        """
        # Rough memory estimates for different model sizes
        memory_estimates = {
            "tiny": 39,
            "tiny.en": 39,
            "base": 74,
            "base.en": 74,
            "small": 244,
            "small.en": 244,
            "medium": 769,
            "medium.en": 769,
            "large-v1": 1550,
            "large-v2": 1550,
            "large-v3": 1550,
        }
        
        # Adjust memory estimates based on compute type
        base_memory = memory_estimates.get(self.model_size, 1550)
        
        if self.compute_type == "float32":
            return int(base_memory * 1.5)  # 50% more memory for float32
        elif self.compute_type == "int8":
            return int(base_memory * 0.75)  # 25% less memory for int8
        else:  # float16 or other
            return int(base_memory)
    
    def to_dict(self) -> dict:
        """Convert configuration to dictionary.
        
        Returns:
            Configuration as dictionary.
        """
        return {
            "model_size": self.model_size,
            "device": self.device,
            "compute_type": self.compute_type,
            "beam_size": self.beam_size,
            "best_of": self.best_of,
            "patience": self.patience,
            "length_penalty": self.length_penalty,
            "repetition_penalty": self.repetition_penalty,
            "no_repeat_ngram_size": self.no_repeat_ngram_size,
            "temperature": self.temperature,
            "chunk_length_s": self.chunk_length_s,
            "vad_filter": self.vad_filter,
            "vad_threshold": self.vad_threshold,
            "min_silence_duration_ms": self.min_silence_duration_ms,
            "max_concurrent_chunks": self.max_concurrent_chunks,
            "min_audio_length_ms": self.min_audio_length_ms,
            "processing_timeout_s": self.processing_timeout_s,
            "download_root": self.download_root,
            "local_files_only": self.local_files_only,
        }


@dataclass
class DualTranscriptionConfig:
    """Configuration for dual transcription engines (microphone and system audio).
    
    This configuration allows separate model and language settings for
    microphone and system audio transcription, enabling optimized settings
    for each audio source.
    """
    
    # Microphone transcription settings
    mic_model_size: ModelSize = "large-v3"  # High quality for microphone
    mic_language: LanguageCode = "fr"  # Default to French for microphone
    mic_device: DeviceType = "cpu"  # Force CPU for 24/7 reliability
    mic_compute_type: str = "auto"
    
    # System audio transcription settings
    system_model_size: ModelSize = "base"  # Lightweight for system audio
    system_language: LanguageCode = "auto"  # Default to auto-detect for system audio
    system_device: DeviceType = "cpu"  # Force CPU for 24/7 reliability
    system_compute_type: str = "auto"
    
    # Shared processing settings
    beam_size: int = 5
    best_of: int = 5
    patience: float = 1.0
    length_penalty: float = 1.0
    repetition_penalty: float = 1.0
    no_repeat_ngram_size: int = 0
    temperature: float = 0.0
    
    # Audio processing
    chunk_length_s: float = 30.0
    vad_filter: bool = True
    vad_threshold: float = 0.5
    min_silence_duration_ms: int = 500
    
    # Performance settings
    max_concurrent_chunks: int = 2
    min_audio_length_ms: int = 100
    processing_timeout_s: float = 10.0
    
    # Model caching
    download_root: Optional[str] = None
    local_files_only: bool = False
    
    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        self.validate()
    
    def validate(self) -> None:
        """Validate all configuration parameters.
        
        Raises:
            ValueError: If any configuration parameter is invalid.
        """
        # Validate language settings
        if self.mic_language not in ["fr", "en", "auto"]:
            raise ValueError(f"mic_language must be 'fr', 'en', or 'auto', got {self.mic_language}")
        if self.system_language not in ["fr", "en", "auto"]:
            raise ValueError(f"system_language must be 'fr', 'en', or 'auto', got {self.system_language}")
        
        # Check English-only models with non-English language
        if self.mic_model_size.endswith(".en") and self.mic_language == "fr":
            raise ValueError(f"English-only model {self.mic_model_size} cannot be used with French language")
        if self.system_model_size.endswith(".en") and self.system_language == "fr":
            raise ValueError(f"English-only model {self.system_model_size} cannot be used with French language")
        
        # Check distil-large-v3 (English-only) with French language
        if self.mic_model_size == "distil-large-v3" and self.mic_language == "fr":
            logger.warning(f"Model {self.mic_model_size} is English-only but French language specified. Use 'large-v3' for multilingual support including French.")
        if self.system_model_size == "distil-large-v3" and self.system_language == "fr":
            logger.warning(f"Model {self.system_model_size} is English-only but French language specified. Use 'large-v3' for multilingual support including French.")
        
        # Validate other parameters
        if self.beam_size < 1:
            raise ValueError(f"beam_size must be >= 1, got {self.beam_size}")
        if self.best_of < 1:
            raise ValueError(f"best_of must be >= 1, got {self.best_of}")
        if self.best_of < self.beam_size:
            raise ValueError(f"best_of ({self.best_of}) must be >= beam_size ({self.beam_size})")
        
        if not 0.0 <= self.vad_threshold <= 1.0:
            raise ValueError(f"vad_threshold must be 0.0-1.0, got {self.vad_threshold}")
        
        if self.chunk_length_s <= 0:
            raise ValueError(f"chunk_length_s must be > 0, got {self.chunk_length_s}")
        if self.min_silence_duration_ms < 0:
            raise ValueError(f"min_silence_duration_ms must be >= 0, got {self.min_silence_duration_ms}")
        if self.min_audio_length_ms < 0:
            raise ValueError(f"min_audio_length_ms must be >= 0, got {self.min_audio_length_ms}")
        if self.processing_timeout_s <= 0:
            raise ValueError(f"processing_timeout_s must be > 0, got {self.processing_timeout_s}")
        
        if self.max_concurrent_chunks < 1:
            raise ValueError(f"max_concurrent_chunks must be >= 1, got {self.max_concurrent_chunks}")
        
        logger.debug(f"DualTranscriptionConfig validated")
    
    def get_mic_config(self) -> TranscriptionConfig:
        """Get TranscriptionConfig for microphone transcription.
        
        Returns:
            TranscriptionConfig configured for microphone.
        """
        return TranscriptionConfig(
            model_size=self.mic_model_size,
            device=self.mic_device,
            compute_type=self.mic_compute_type,
            beam_size=self.beam_size,
            best_of=self.best_of,
            patience=self.patience,
            length_penalty=self.length_penalty,
            repetition_penalty=self.repetition_penalty,
            no_repeat_ngram_size=self.no_repeat_ngram_size,
            temperature=self.temperature,
            chunk_length_s=self.chunk_length_s,
            vad_filter=self.vad_filter,
            vad_threshold=self.vad_threshold,
            min_silence_duration_ms=self.min_silence_duration_ms,
            max_concurrent_chunks=self.max_concurrent_chunks,
            min_audio_length_ms=self.min_audio_length_ms,
            processing_timeout_s=self.processing_timeout_s,
            download_root=self.download_root,
            local_files_only=self.local_files_only,
        )
    
    def get_system_config(self) -> TranscriptionConfig:
        """Get TranscriptionConfig for system audio transcription.
        
        Returns:
            TranscriptionConfig configured for system audio.
        """
        return TranscriptionConfig(
            model_size=self.system_model_size,
            device=self.system_device,
            compute_type=self.system_compute_type,
            beam_size=self.beam_size,
            best_of=self.best_of,
            patience=self.patience,
            length_penalty=self.length_penalty,
            repetition_penalty=self.repetition_penalty,
            no_repeat_ngram_size=self.no_repeat_ngram_size,
            temperature=self.temperature,
            chunk_length_s=self.chunk_length_s,
            vad_filter=self.vad_filter,
            vad_threshold=self.vad_threshold,
            min_silence_duration_ms=self.min_silence_duration_ms,
            max_concurrent_chunks=self.max_concurrent_chunks,
            min_audio_length_ms=self.min_audio_length_ms,
            processing_timeout_s=self.processing_timeout_s,
            download_root=self.download_root,
            local_files_only=self.local_files_only,
        )
    
    def get_language_code(self, source: str) -> Optional[str]:
        """Get the language code for transcription.
        
        Args:
            source: Audio source ("microphone" or "system").
            
        Returns:
            Language code ("fr", "en") or None for auto-detect.
        """
        if source == "microphone":
            return self.mic_language if self.mic_language != "auto" else None
        elif source == "system":
            return self.system_language if self.system_language != "auto" else None
        else:
            return None