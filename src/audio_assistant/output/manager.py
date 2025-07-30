"""Transcription output manager for organized CSV storage."""

import csv
import datetime
import logging
import os
import threading
from pathlib import Path
from typing import Optional, Dict, Any

from .csv_format import TranscriptionCSVRecord, CSVWriter
from ..transcription.engine import TranscriptionSegment

logger = logging.getLogger(__name__)


class TranscriptionOutputManager:
    """Manages structured CSV output for transcription results.
    
    Organizes transcription data in a hierarchical folder structure:
    transcriptions/
    ├── raw/
    │   ├── microphone/
    │   │   ├── 2025/
    │   │   │   ├── 01/
    │   │   │   │   ├── 2025-01-15.csv
    │   │   │   │   └── 2025-01-16.csv
    │   │   │   └── 02/
    │   │   └── 2026/  
    │   └── system/
    ├── refined/
    └── harmonized/
    """
    
    def __init__(self, base_transcriptions_dir: str = None):
        """Initialize the transcription output manager.
        
        Args:
            base_transcriptions_dir: Base directory for transcriptions.
                                   Defaults to 'transcriptions' in project root.
        """
        if base_transcriptions_dir is None:
            # Default to transcriptions/ in project root
            project_root = Path(__file__).parent.parent.parent.parent
            base_transcriptions_dir = project_root / "transcriptions"
        
        self.base_dir = Path(base_transcriptions_dir)
        self._lock = threading.Lock()
        self._file_handles: Dict[str, Any] = {}  # Cache open file handles
        self._current_date = None  # Track date changes for file rotation
        
        # Create base directory structure
        self._ensure_base_structure()
        
        logger.info(f"TranscriptionOutputManager initialized with base directory: {self.base_dir}")
    
    def _ensure_base_structure(self) -> None:
        """Create the base folder structure if it doesn't exist."""
        try:
            # Create main processing stage directories
            processing_stages = ["raw", "refined", "harmonized"]
            sources = ["microphone", "system"]
            
            for stage in processing_stages:
                for source in sources:
                    stage_source_dir = self.base_dir / stage / source
                    stage_source_dir.mkdir(parents=True, exist_ok=True)
                    
            logger.info("Base transcription folder structure created")
            
        except Exception as e:
            logger.error(f"Error creating base folder structure: {e}")
            raise
    
    def _ensure_date_structure(self, 
                             date: datetime.date, 
                             source: str, 
                             processing_stage: str) -> Path:
        """Ensure year/month folder structure exists for given date.
        
        Args:
            date: The date for which to create structure.
            source: Audio source ("microphone" or "system").
            processing_stage: Processing stage ("raw", "refined", "harmonized").
            
        Returns:
            Path to the month directory where daily files should be stored.
        """
        year_dir = self.base_dir / processing_stage / source / str(date.year)
        month_dir = year_dir / f"{date.month:02d}"
        
        try:
            month_dir.mkdir(parents=True, exist_ok=True)
            return month_dir
        except Exception as e:
            logger.error(f"Error creating date structure for {date}: {e}")
            raise
    
    def _get_daily_file_path(self, 
                           date: datetime.date,
                           source: str,
                           processing_stage: str) -> Path:
        """Get the file path for a specific date's transcription file.
        
        Args:
            date: The date for the transcription.
            source: Audio source ("microphone" or "system").
            processing_stage: Processing stage ("raw", "refined", "harmonized").
            
        Returns:
            Path to the daily CSV file.
        """
        month_dir = self._ensure_date_structure(date, source, processing_stage)
        filename = f"{date.strftime('%Y-%m-%d')}.csv"
        return month_dir / filename
    
    def _get_file_key(self, date: datetime.date, source: str, processing_stage: str) -> str:
        """Generate a unique key for file handle caching."""
        return f"{processing_stage}_{source}_{date.strftime('%Y-%m-%d')}"
    
    def _ensure_file_with_header(self, file_path: Path) -> None:
        """Ensure file exists with proper CSV header."""
        if not file_path.exists():
            try:
                with open(file_path, 'w', newline='', encoding='utf-8') as f:
                    CSVWriter.write_header(f)
                logger.debug(f"Created new CSV file with header: {file_path}")
            except Exception as e:
                logger.error(f"Error creating CSV file {file_path}: {e}")
                raise
    
    def write_transcription(self, 
                          segment: TranscriptionSegment,
                          block_id: str = None,
                          chunk_count: int = 0,
                          model_name: str = "unknown",
                          processing_stage: str = "raw") -> None:
        """Write a transcription segment to the appropriate CSV file.
        
        Args:
            segment: The transcription segment to write.
            block_id: Unique identifier for the audio block.
            chunk_count: Number of audio chunks in the block.
            model_name: The transcription model used.
            processing_stage: Processing stage ("raw", "refined", "harmonized").
        """
        with self._lock:
            try:
                # Create CSV record
                csv_record = TranscriptionCSVRecord.from_transcription_segment(
                    segment=segment,
                    block_id=block_id,
                    chunk_count=chunk_count,
                    model_name=model_name,
                    processing_stage=processing_stage
                )
                
                # Determine file path
                timestamp_dt = datetime.datetime.fromtimestamp(segment.timestamp)
                date = timestamp_dt.date()
                file_path = self._get_daily_file_path(date, segment.source, processing_stage)
                
                # Ensure file exists with header
                self._ensure_file_with_header(file_path)
                
                # Append record to file
                with open(file_path, 'a', newline='', encoding='utf-8') as f:
                    CSVWriter.write_record(f, csv_record)
                
                logger.debug(f"Wrote transcription to {file_path}: {segment.text[:50]}...")
                
            except Exception as e:
                logger.error(f"Error writing transcription segment: {e}")
                logger.error(f"Segment details: source={segment.source}, "
                           f"timestamp={segment.timestamp}, text_length={len(segment.text)}")
                raise
    
    def get_current_file_path(self, 
                            source: str, 
                            processing_stage: str = "raw") -> Path:
        """Get the current daily file path for a source and processing stage.
        
        Args:
            source: Audio source ("microphone" or "system").
            processing_stage: Processing stage ("raw", "refined", "harmonized").
            
        Returns:
            Path to today's CSV file for the given source and stage.
        """
        today = datetime.date.today()
        return self._get_daily_file_path(today, source, processing_stage)
    
    def list_files_for_date_range(self,
                                 source: str,
                                 processing_stage: str,
                                 start_date: datetime.date,
                                 end_date: datetime.date) -> list[Path]:
        """List all CSV files for a date range.
        
        Args:
            source: Audio source ("microphone" or "system").
            processing_stage: Processing stage ("raw", "refined", "harmonized").
            start_date: Start date (inclusive).
            end_date: End date (inclusive).
            
        Returns:
            List of Path objects for CSV files in the date range.
        """
        files = []
        current_date = start_date
        
        while current_date <= end_date:
            file_path = self._get_daily_file_path(current_date, source, processing_stage)
            if file_path.exists():
                files.append(file_path)
            current_date += datetime.timedelta(days=1)
        
        return files
    
    def get_folder_structure_info(self) -> Dict[str, Any]:
        """Get information about the current folder structure.
        
        Returns:
            Dictionary with structure information and statistics.
        """
        info = {
            "base_directory": str(self.base_dir),
            "processing_stages": [],
            "total_files": 0,
            "total_size_bytes": 0
        }
        
        processing_stages = ["raw", "refined", "harmonized"]
        sources = ["microphone", "system"]
        
        for stage in processing_stages:
            stage_info = {
                "name": stage,
                "sources": []
            }
            
            for source in sources:
                source_dir = self.base_dir / stage / source
                source_info = {
                    "name": source,
                    "file_count": 0,
                    "size_bytes": 0,
                    "date_range": None
                }
                
                if source_dir.exists():
                    csv_files = list(source_dir.rglob("*.csv"))
                    source_info["file_count"] = len(csv_files)
                    
                    if csv_files:
                        source_info["size_bytes"] = sum(f.stat().st_size for f in csv_files)
                        dates = [f.stem for f in csv_files if f.stem.count('-') == 2]
                        if dates:
                            dates.sort()
                            source_info["date_range"] = {
                                "start": dates[0],
                                "end": dates[-1]
                            }
                
                info["total_files"] += source_info["file_count"]
                info["total_size_bytes"] += source_info["size_bytes"]
                stage_info["sources"].append(source_info)
            
            info["processing_stages"].append(stage_info)
        
        return info
    
    def cleanup_old_files(self, days_to_keep: int = 30) -> int:
        """Clean up CSV files older than specified days.
        
        Args:
            days_to_keep: Number of days of files to keep.
            
        Returns:
            Number of files deleted.
        """
        cutoff_date = datetime.date.today() - datetime.timedelta(days=days_to_keep)
        deleted_count = 0
        
        processing_stages = ["raw", "refined", "harmonized"]
        sources = ["microphone", "system"]
        
        with self._lock:
            for stage in processing_stages:
                for source in sources:
                    source_dir = self.base_dir / stage / source
                    if not source_dir.exists():
                        continue
                    
                    for csv_file in source_dir.rglob("*.csv"):
                        try:
                            # Parse date from filename (YYYY-MM-DD.csv)
                            date_str = csv_file.stem
                            file_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
                            
                            if file_date < cutoff_date:
                                csv_file.unlink()
                                deleted_count += 1
                                logger.info(f"Deleted old transcription file: {csv_file}")
                        except (ValueError, OSError) as e:
                            logger.warning(f"Error processing file {csv_file}: {e}")
        
        logger.info(f"Cleanup completed: deleted {deleted_count} old files")
        return deleted_count
    
    def __enter__(self):
        """Context manager entry."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - cleanup resources."""
        with self._lock:
            # Close any cached file handles
            for handle in self._file_handles.values():
                try:
                    if not handle.closed:
                        handle.close()
                except Exception as e:
                    logger.warning(f"Error closing file handle: {e}")
            self._file_handles.clear()