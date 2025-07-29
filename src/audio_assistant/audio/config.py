"""Audio configuration classes and constants."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class AudioConfig:
    """Configuration for audio capture settings.

    This class defines all configurable parameters for audio capture,
    including sample rate, channels, and buffer sizes.
    """

    # Basic audio parameters
    sample_rate: int = 44100  # 44.1kHz standard audio quality
    channels: int = 1  # Mono audio for speech recognition
    format_bits: int = 16  # 16-bit audio depth

    # PyAudio specific parameters
    chunk_size: int = 1024  # Number of frames per buffer
    input_device_index: Optional[int] = None  # Use default microphone if None

    # Threading and queue parameters
    max_queue_size: int = 300  # Maximum audio chunks in queue (reduced for block-based processing)
    capture_timeout: float = 1.0  # Timeout for capture operations in seconds

    # Block-based processing parameters
    max_block_queue_size: int = 100  # Maximum number of blocks in transcription queue
    max_chunks_per_block: int = 300  # Maximum chunks per block before forced completion

    # Error handling
    max_retry_attempts: int = 3  # Maximum retries for device recovery
    retry_delay: float = 1.0  # Delay between retry attempts in seconds

    # Audio level filtering
    audio_level_threshold: float = 0.01  # Minimum audio level (1%) to send to transcription queue

    @property
    def sample_width(self) -> int:
        """Get the sample width in bytes based on format_bits."""
        return self.format_bits // 8

    @property
    def bytes_per_chunk(self) -> int:
        """Calculate bytes per chunk based on configuration."""
        return self.chunk_size * self.channels * self.sample_width

    def validate(self) -> None:
        """Validate the audio configuration parameters.

        Raises:
            ValueError: If any configuration parameter is invalid.
        """
        if self.sample_rate <= 0:
            raise ValueError("Sample rate must be positive")

        if self.channels not in (1, 2):
            raise ValueError("Channels must be 1 (mono) or 2 (stereo)")

        if self.format_bits not in (8, 16, 24, 32):
            raise ValueError("Format bits must be 8, 16, 24, or 32")

        if self.chunk_size <= 0:
            raise ValueError("Chunk size must be positive")

        if self.max_queue_size <= 0:
            raise ValueError("Max queue size must be positive")

        if self.capture_timeout <= 0:
            raise ValueError("Capture timeout must be positive")

        if self.max_retry_attempts < 0:
            raise ValueError("Max retry attempts must be non-negative")

        if self.retry_delay < 0:
            raise ValueError("Retry delay must be non-negative")

        if not 0.0 <= self.audio_level_threshold <= 1.0:
            raise ValueError("Audio level threshold must be between 0.0 and 1.0")

        if self.max_block_queue_size <= 0:
            raise ValueError("Max block queue size must be positive")

        if self.max_chunks_per_block <= 0:
            raise ValueError("Max chunks per block must be positive")
