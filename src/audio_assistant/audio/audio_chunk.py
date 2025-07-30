"""Audio chunk with metadata for enhanced processing."""

import time
from dataclasses import dataclass
from typing import Optional


@dataclass
class AudioChunkMetadata:
    """Metadata associated with an audio chunk.
    
    This class contains timing and level information for each audio chunk,
    enabling more sophisticated audio processing and analysis.
    """
    
    # Timing information
    timestamp: float  # Unix timestamp when chunk was captured
    capture_time_ms: float  # Milliseconds since capture started
    sequence_number: int  # Sequential chunk number
    
    # Audio level information
    rms_level: float  # Raw RMS level
    normalized_level: float  # Normalized level (0.0 to 1.0)
    peak_level: float  # Peak amplitude in chunk
    
    # Processing flags
    is_high_level: Optional[bool] = None  # Whether chunk exceeds threshold (if applicable)
    is_silence: Optional[bool] = None  # Whether chunk is considered silence
    
    # Source information
    source: str = "microphone"  # Audio source identifier
    sample_rate: int = 44100  # Sample rate in Hz
    channels: int = 1  # Number of audio channels
    format_bits: int = 16  # Bit depth
    
    def __post_init__(self):
        """Post-initialization validation."""
        if self.timestamp <= 0:
            raise ValueError(f"Invalid timestamp: {self.timestamp}")
        if not 0.0 <= self.normalized_level <= 1.0:
            raise ValueError(f"Normalized level must be 0.0-1.0, got {self.normalized_level}")
        if self.sequence_number < 0:
            raise ValueError(f"Sequence number must be >= 0, got {self.sequence_number}")


@dataclass
class AudioChunk:
    """Audio data chunk with associated metadata.
    
    This class encapsulates raw audio data along with its metadata,
    providing a complete representation of captured audio information.
    """
    
    # Raw audio data
    data: bytes  # Raw audio bytes
    
    # Associated metadata
    metadata: AudioChunkMetadata
    
    def __post_init__(self):
        """Post-initialization validation."""
        if not isinstance(self.data, bytes):
            raise TypeError(f"Audio data must be bytes, got {type(self.data)}")
        if len(self.data) == 0:
            raise ValueError("Audio data cannot be empty")
        if not isinstance(self.metadata, AudioChunkMetadata):
            raise TypeError(f"Metadata must be AudioChunkMetadata, got {type(self.metadata)}")
    
    @property
    def size_bytes(self) -> int:
        """Get the size of audio data in bytes."""
        return len(self.data)
    
    @property
    def duration_ms(self) -> float:
        """Calculate the duration of this chunk in milliseconds."""
        bytes_per_sample = self.metadata.format_bits // 8
        bytes_per_second = self.metadata.sample_rate * self.metadata.channels * bytes_per_sample
        return (len(self.data) / bytes_per_second) * 1000.0
    
    @property
    def sample_count(self) -> int:
        """Get the number of audio samples in this chunk."""
        bytes_per_sample = self.metadata.format_bits // 8
        return len(self.data) // (bytes_per_sample * self.metadata.channels)
    
    def __str__(self) -> str:
        """String representation of the audio chunk."""
        return (f"AudioChunk(size={self.size_bytes}B, "
                f"level={self.metadata.normalized_level:.3f}, "
                f"timestamp={self.metadata.timestamp:.3f}, "
                f"seq={self.metadata.sequence_number})")
    
    def __repr__(self) -> str:
        """Detailed representation of the audio chunk."""
        return (f"AudioChunk(data=<{len(self.data)} bytes>, "
                f"metadata={self.metadata!r})")


def create_audio_chunk(
    audio_data: bytes,
    rms_level: float,
    normalized_level: float,
    peak_level: float,
    sequence_number: int,
    capture_start_time: float,
    source: str = "microphone",
    sample_rate: int = 44100,
    channels: int = 1,
    format_bits: int = 16,
    level_threshold: Optional[float] = None
) -> AudioChunk:
    """Create an AudioChunk with metadata.
    
    Args:
        audio_data: Raw audio bytes
        rms_level: Raw RMS level
        normalized_level: Normalized level (0.0 to 1.0)
        peak_level: Peak amplitude in chunk
        sequence_number: Sequential chunk number
        capture_start_time: Unix timestamp when capture started
        source: Audio source identifier
        sample_rate: Sample rate in Hz
        channels: Number of audio channels
        format_bits: Bit depth
        level_threshold: Optional threshold for high-level determination
        
    Returns:
        AudioChunk with complete metadata
    """
    current_time = time.time()
    
    # Create metadata
    metadata = AudioChunkMetadata(
        timestamp=current_time,
        capture_time_ms=(current_time - capture_start_time) * 1000.0,
        sequence_number=sequence_number,
        rms_level=rms_level,
        normalized_level=normalized_level,
        peak_level=peak_level,
        source=source,
        sample_rate=sample_rate,
        channels=channels,
        format_bits=format_bits
    )
    
    # Set processing flags if threshold provided
    if level_threshold is not None:
        metadata.is_high_level = normalized_level >= level_threshold
        metadata.is_silence = normalized_level < level_threshold
    
    return AudioChunk(data=audio_data, metadata=metadata)