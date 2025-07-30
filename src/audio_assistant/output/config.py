"""Configuration for transcription output management."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class OutputConfig:
    """Configuration for transcription output management."""
    
    # Base directory for transcription storage
    base_transcriptions_dir: Optional[str] = None  # Defaults to project_root/transcriptions
    
    # File management settings
    enable_csv_output: bool = True  # Enable CSV output
    enable_cleanup: bool = True     # Enable automatic cleanup of old files
    cleanup_days: int = 30          # Days to keep files before cleanup
    
    # Processing settings
    auto_create_folders: bool = True  # Automatically create folder structure
    buffer_writes: bool = False       # Buffer writes for performance (not recommended for 24/7)
    
    # Metadata enrichment
    include_chunk_count: bool = True    # Include chunk count in CSV records
    include_model_info: bool = True     # Include model name in CSV records
    include_local_timestamps: bool = True  # Include local time alongside UTC
    
    def __post_init__(self):
        """Validate configuration after initialization."""
        if self.cleanup_days < 1:
            raise ValueError("cleanup_days must be at least 1")
    
    @property
    def transcriptions_dir(self) -> Path:
        """Get the transcriptions directory path.
        
        Returns:
            Path object for the transcriptions directory.
        """
        if self.base_transcriptions_dir is None:
            # Default to transcriptions/ in project root
            project_root = Path(__file__).parent.parent.parent.parent
            return project_root / "transcriptions"
        return Path(self.base_transcriptions_dir)
    
    def to_dict(self) -> dict:
        """Convert configuration to dictionary.
        
        Returns:
            Dictionary representation of the configuration.
        """
        return {
            "base_transcriptions_dir": self.base_transcriptions_dir,
            "enable_csv_output": self.enable_csv_output,
            "enable_cleanup": self.enable_cleanup,
            "cleanup_days": self.cleanup_days,
            "auto_create_folders": self.auto_create_folders,
            "buffer_writes": self.buffer_writes,
            "include_chunk_count": self.include_chunk_count,
            "include_model_info": self.include_model_info,
            "include_local_timestamps": self.include_local_timestamps,
        }