"""AudioBlock data structure for representing continuous audio sequences."""

import time
import uuid
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class AudioBlock:
    """Represents a continuous sequence of audio chunks forming a complete utterance.
    
    An AudioBlock contains a series of audio chunks that represent a natural
    speech boundary (sentence/utterance). Blocks are created when audio level
    drops below threshold or when chunk count reaches maximum capacity.
    """
    
    chunks: List[bytes]           # List of audio chunks in this block
    timestamp: float              # Creation timestamp (when first chunk added)
    source: str                   # Audio source: "microphone" or "system"
    sample_rate: int              # Audio sample rate (Hz)
    channels: int                 # Number of audio channels
    format_bits: int              # Bit depth (8, 16, 24, or 32)
    block_id: str                 # Unique identifier for this block
    
    def __post_init__(self) -> None:
        """Validate block data after initialization."""
        if not self.chunks:
            raise ValueError("AudioBlock must contain at least one chunk")
        
        if self.source not in ("microphone", "system"):
            raise ValueError(f"Source must be 'microphone' or 'system', got '{self.source}'")
        
        if self.sample_rate <= 0:
            raise ValueError(f"Sample rate must be positive, got {self.sample_rate}")
        
        if self.channels not in (1, 2):
            raise ValueError(f"Channels must be 1 or 2, got {self.channels}")
        
        if self.format_bits not in (8, 16, 24, 32):
            raise ValueError(f"Format bits must be 8, 16, 24, or 32, got {self.format_bits}")
    
    @classmethod
    def create(cls, 
               source: str, 
               sample_rate: int, 
               channels: int, 
               format_bits: int,
               initial_chunk: Optional[bytes] = None) -> 'AudioBlock':
        """Create a new AudioBlock with optional initial chunk.
        
        Args:
            source: Audio source ("microphone" or "system").
            sample_rate: Audio sample rate in Hz.
            channels: Number of audio channels.
            format_bits: Bit depth (8, 16, 24, or 32).
            initial_chunk: Optional first chunk to add to block.
            
        Returns:
            New AudioBlock instance.
        """
        chunks = [initial_chunk] if initial_chunk else []
        
        return cls(
            chunks=chunks,
            timestamp=time.time(),
            source=source,
            sample_rate=sample_rate,
            channels=channels,
            format_bits=format_bits,
            block_id=str(uuid.uuid4())[:8]  # Short unique ID
        )
    
    def add_chunk(self, chunk: bytes) -> None:
        """Add an audio chunk to this block.
        
        Args:
            chunk: Raw audio data as bytes.
        """
        if not chunk:
            raise ValueError("Cannot add empty chunk to block")
        
        self.chunks.append(chunk)
    
    def to_audio_bytes(self) -> bytes:
        """Concatenate all chunks into a single audio buffer.
        
        Returns:
            Complete audio data as bytes.
        """
        if not self.chunks:
            return b""
        
        return b"".join(self.chunks)
    
    @property
    def chunk_count(self) -> int:
        """Get the number of chunks in this block."""
        return len(self.chunks)
    
    @property
    def total_bytes(self) -> int:
        """Get the total size in bytes of all chunks."""
        return sum(len(chunk) for chunk in self.chunks)
    
    @property
    def sample_width(self) -> int:
        """Get the sample width in bytes based on format_bits."""
        return self.format_bits // 8
    
    @property
    def bytes_per_sample(self) -> int:
        """Get bytes per sample including all channels."""
        return self.sample_width * self.channels
    
    @property
    def total_samples(self) -> int:
        """Get the total number of samples across all channels."""
        return self.total_bytes // self.bytes_per_sample
    
    @property
    def duration_seconds(self) -> float:
        """Calculate total duration in seconds based on audio format.
        
        Returns:
            Duration in seconds as a float.
        """
        if self.total_samples == 0:
            return 0.0
        
        # For stereo, samples are interleaved, so we divide by channels
        # to get the actual time-based sample count
        time_samples = self.total_samples // self.channels
        return time_samples / self.sample_rate
    
    @property
    def duration_ms(self) -> int:
        """Get duration in milliseconds as integer.
        
        Returns:
            Duration in milliseconds.
        """
        return int(self.duration_seconds * 1000)
    
    def get_info_dict(self) -> dict:
        """Get block information as dictionary.
        
        Returns:
            Dictionary containing block metadata.
        """
        return {
            "block_id": self.block_id,
            "source": self.source,
            "timestamp": self.timestamp,
            "chunk_count": self.chunk_count,
            "total_bytes": self.total_bytes,
            "duration_seconds": self.duration_seconds,
            "duration_ms": self.duration_ms,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "format_bits": self.format_bits,
            "total_samples": self.total_samples
        }
    
    def __str__(self) -> str:
        """String representation of the AudioBlock."""
        return (f"AudioBlock({self.block_id}, {self.source}, "
                f"{self.chunk_count} chunks, {self.duration_ms}ms)")
    
    def __repr__(self) -> str:
        """Detailed representation of the AudioBlock."""
        return (f"AudioBlock(block_id='{self.block_id}', source='{self.source}', "
                f"chunks={self.chunk_count}, duration={self.duration_ms}ms, "
                f"bytes={self.total_bytes}, timestamp={self.timestamp})")