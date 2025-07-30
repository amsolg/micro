"""CSV format definition and handling for transcription data."""

import csv
import datetime
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, TextIO
from uuid import uuid4

from ..transcription.engine import TranscriptionSegment


class CSVColumnSchema:
    """Define the CSV column schema for transcription data."""
    
    # Column definitions in order
    COLUMNS = [
        "block_id",           # Unique identifier for the audio block
        "timestamp_utc",      # ISO 8601 UTC timestamp when audio was captured  
        "timestamp_local",    # Local timestamp for easier human reading
        "text_raw",          # Raw transcribed text content
        "confidence",        # Transcription confidence score (0.0-1.0)
        "duration_ms",       # Length of audio segment in milliseconds
        "source_device",     # Audio source ("microphone" or "system")
        "model_name",        # Faster-whisper model used (e.g., "large-v3", "base")
        "language",          # Detected or configured language code
        "chunk_count",       # Number of audio chunks in the block
        "processing_stage"   # Stage of processing ("raw", "refined", "harmonized")
    ]
    
    @classmethod
    def get_header_row(cls) -> List[str]:
        """Get the CSV header row."""
        return cls.COLUMNS.copy()
    
    @classmethod
    def validate_record_dict(cls, record: Dict[str, Any]) -> bool:
        """Validate that a record dictionary has all required columns."""
        return all(column in record for column in cls.COLUMNS)


@dataclass
class TranscriptionCSVRecord:
    """Represents a single transcription record for CSV output."""
    
    block_id: str
    timestamp_utc: str  # ISO 8601 format
    timestamp_local: str  # Human-readable local time
    text_raw: str
    confidence: float
    duration_ms: int
    source_device: str  # "microphone" or "system"
    model_name: str
    language: str
    chunk_count: int
    processing_stage: str  # "raw", "refined", "harmonized"
    
    @classmethod
    def from_transcription_segment(cls, 
                                 segment: TranscriptionSegment,
                                 block_id: str = None,
                                 chunk_count: int = 0,
                                 model_name: str = "unknown",
                                 processing_stage: str = "raw") -> "TranscriptionCSVRecord":
        """Create a CSV record from a TranscriptionSegment.
        
        Args:
            segment: The transcription segment to convert.
            block_id: Unique identifier for the audio block (generates if None).
            chunk_count: Number of audio chunks in the block.
            model_name: The transcription model used.
            processing_stage: The processing stage ("raw", "refined", "harmonized").
            
        Returns:
            TranscriptionCSVRecord ready for CSV output.
        """
        if block_id is None:
            block_id = str(uuid4())[:8]  # Short UUID like audio blocks
            
        # Convert timestamp to both UTC and local
        utc_dt = datetime.datetime.fromtimestamp(segment.timestamp, tz=datetime.timezone.utc)
        local_dt = datetime.datetime.fromtimestamp(segment.timestamp)
        
        return cls(
            block_id=block_id,
            timestamp_utc=utc_dt.isoformat(),
            timestamp_local=local_dt.strftime("%Y-%m-%d %H:%M:%S"),
            text_raw=segment.text.strip(),
            confidence=segment.confidence,
            duration_ms=segment.duration_ms,
            source_device=segment.source,
            model_name=model_name,
            language=segment.language or "unknown",
            chunk_count=chunk_count,
            processing_stage=processing_stage
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert record to dictionary for CSV writing."""
        return asdict(self)
    
    def to_csv_row(self) -> List[str]:
        """Convert record to list of strings for CSV writing."""
        record_dict = self.to_dict()
        return [str(record_dict[column]) for column in CSVColumnSchema.COLUMNS]
    
    def validate(self) -> bool:
        """Validate the record has all required fields and proper types."""
        try:
            # Check all fields are present
            record_dict = self.to_dict()
            if not CSVColumnSchema.validate_record_dict(record_dict):
                return False
            
            # Validate specific field types and ranges
            if not 0.0 <= self.confidence <= 1.0:
                return False
            if self.duration_ms < 0:
                return False
            if self.chunk_count < 0:
                return False
            if self.source_device not in ("microphone", "system"):
                return False
            if self.processing_stage not in ("raw", "refined", "harmonized"):
                return False
                
            return True
        except Exception:
            return False


class CSVWriter:
    """Utility class for writing CSV records to files."""
    
    @staticmethod
    def write_header(file_handle: TextIO) -> None:
        """Write CSV header row to file."""
        writer = csv.writer(file_handle, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(CSVColumnSchema.get_header_row())
    
    @staticmethod
    def write_record(file_handle: TextIO, record: TranscriptionCSVRecord) -> None:
        """Write a single CSV record to file.
        
        Args:
            file_handle: Open file handle for writing.
            record: The transcription record to write.
            
        Raises:
            ValueError: If record validation fails.
        """
        if not record.validate():
            raise ValueError(f"Invalid CSV record: {record}")
        
        writer = csv.writer(file_handle, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(record.to_csv_row())
    
    @staticmethod
    def write_records(file_handle: TextIO, records: List[TranscriptionCSVRecord]) -> None:
        """Write multiple CSV records to file.
        
        Args:
            file_handle: Open file handle for writing.
            records: List of transcription records to write.
        """
        writer = csv.writer(file_handle, quoting=csv.QUOTE_MINIMAL)
        for record in records:
            if not record.validate():
                raise ValueError(f"Invalid CSV record: {record}")
            writer.writerow(record.to_csv_row())