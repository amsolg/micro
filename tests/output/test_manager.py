"""Tests for TranscriptionOutputManager."""

import csv
import datetime
import tempfile
import shutil
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from src.audio_assistant.output.manager import TranscriptionOutputManager
from src.audio_assistant.transcription.engine import TranscriptionSegment


class TestTranscriptionOutputManager:
    """Test TranscriptionOutputManager functionality."""
    
    def setup_method(self):
        """Set up test environment."""
        # Create temporary directory for testing
        self.temp_dir = tempfile.mkdtemp()
        self.manager = TranscriptionOutputManager(self.temp_dir)
    
    def teardown_method(self):
        """Clean up test environment."""
        # Remove temporary directory
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def create_test_segment(self, source: str = "microphone", timestamp: float = None) -> TranscriptionSegment:
        """Create a test transcription segment."""
        if timestamp is None:
            timestamp = datetime.datetime.now().timestamp()
        
        return TranscriptionSegment(
            text="Hello, this is a test transcription.",
            confidence=0.95,
            source=source,
            timestamp=timestamp,
            start_time=0.0,
            end_time=2.5,
            duration_ms=2500,
            language="en"
        )
    
    def test_initialization(self):
        """Test manager initialization."""
        assert self.manager.base_dir == Path(self.temp_dir)
        assert self.manager.base_dir.exists()
        
        # Check base folder structure was created
        expected_paths = [
            "raw/microphone",
            "raw/system", 
            "refined/microphone",
            "refined/system",
            "harmonized/microphone",
            "harmonized/system"
        ]
        
        for path in expected_paths:
            full_path = self.manager.base_dir / path
            assert full_path.exists(), f"Expected path {full_path} was not created"
            assert full_path.is_dir(), f"Expected {full_path} to be a directory"
    
    def test_ensure_date_structure(self):
        """Test automatic date structure creation."""
        test_date = datetime.date(2025, 7, 15)
        
        month_dir = self.manager._ensure_date_structure(test_date, "microphone", "raw")
        
        expected_path = self.manager.base_dir / "raw" / "microphone" / "2025" / "07"
        assert month_dir == expected_path
        assert month_dir.exists()
        assert month_dir.is_dir()
    
    def test_get_daily_file_path(self):
        """Test daily file path generation."""
        test_date = datetime.date(2025, 7, 15)
        
        file_path = self.manager._get_daily_file_path(test_date, "microphone", "raw")
        
        expected_path = self.manager.base_dir / "raw" / "microphone" / "2025" / "07" / "2025-07-15.csv"
        assert file_path == expected_path
        
        # Check that parent directories were created
        assert file_path.parent.exists()
    
    def test_write_transcription(self):
        """Test writing transcription segment."""
        segment = self.create_test_segment()
        
        self.manager.write_transcription(
            segment=segment,
            block_id="test123",
            chunk_count=25,
            model_name="large-v3",
            processing_stage="raw"
        )
        
        # Check that file was created
        today = datetime.date.today()
        expected_file = self.manager._get_daily_file_path(today, "microphone", "raw")
        assert expected_file.exists()
        
        # Check file contents
        with open(expected_file, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            lines = list(reader)
            
            # Should have header + 1 data row
            assert len(lines) == 2
            
            # Check header
            header = lines[0]
            assert "block_id" in header
            assert "text_raw" in header
            assert "confidence" in header
            
            # Check data
            data = lines[1]
            assert "test123" in data
            assert "Hello, this is a test transcription." in data
            assert "0.95" in data
            assert "microphone" in data
            assert "large-v3" in data
            assert "25" in data
    
    def test_write_transcription_different_sources(self):
        """Test writing transcriptions from different sources."""
        mic_segment = self.create_test_segment("microphone")
        system_segment = self.create_test_segment("system")
        
        self.manager.write_transcription(mic_segment, block_id="mic123")
        self.manager.write_transcription(system_segment, block_id="sys123")
        
        today = datetime.date.today()
        
        # Check microphone file
        mic_file = self.manager._get_daily_file_path(today, "microphone", "raw")
        assert mic_file.exists()
        
        # Check system file
        sys_file = self.manager._get_daily_file_path(today, "system", "raw")
        assert sys_file.exists()
        
        # Files should be different
        assert mic_file != sys_file
    
    def test_write_transcription_different_processing_stages(self):
        """Test writing transcriptions at different processing stages."""
        segment = self.create_test_segment()
        
        self.manager.write_transcription(segment, processing_stage="raw")
        self.manager.write_transcription(segment, processing_stage="refined")
        self.manager.write_transcription(segment, processing_stage="harmonized")
        
        today = datetime.date.today()
        
        # Check that files were created in different stage directories
        raw_file = self.manager._get_daily_file_path(today, "microphone", "raw")
        refined_file = self.manager._get_daily_file_path(today, "microphone", "refined")
        harmonized_file = self.manager._get_daily_file_path(today, "microphone", "harmonized")
        
        assert raw_file.exists()
        assert refined_file.exists()
        assert harmonized_file.exists()
        
        # Files should be in different directories
        assert raw_file.parent != refined_file.parent
        assert refined_file.parent != harmonized_file.parent
    
    def test_write_transcription_multiple_same_day(self):
        """Test writing multiple transcriptions to same day file."""
        segment1 = self.create_test_segment()
        segment1.text = "First transcription"
        
        segment2 = self.create_test_segment()
        segment2.text = "Second transcription"
        
        self.manager.write_transcription(segment1, block_id="block1")
        self.manager.write_transcription(segment2, block_id="block2")
        
        # Check that both records are in the same file
        today = datetime.date.today()
        daily_file = self.manager._get_daily_file_path(today, "microphone", "raw")
        
        with open(daily_file, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            lines = list(reader)
            
            # Should have header + 2 data rows
            assert len(lines) == 3
            
            # Check that both transcriptions are present
            all_data = []
            for line in lines[1:]:  # Skip header
                all_data.extend(line)
            content = ' '.join(all_data)
            assert "First transcription" in content
            assert "Second transcription" in content
            assert "block1" in content
            assert "block2" in content
    
    def test_get_current_file_path(self):
        """Test getting current file path."""
        mic_path = self.manager.get_current_file_path("microphone", "raw")
        sys_path = self.manager.get_current_file_path("system", "refined")
        
        today = datetime.date.today()
        today_str = today.strftime("%Y-%m-%d")
        
        assert today_str in str(mic_path)
        assert "microphone" in str(mic_path)
        assert "raw" in str(mic_path)
        
        assert today_str in str(sys_path)
        assert "system" in str(sys_path)
        assert "refined" in str(sys_path)
    
    def test_list_files_for_date_range(self):
        """Test listing files for date range."""
        # Create transcriptions for different dates
        base_date = datetime.date(2025, 7, 15)
        
        for i in range(5):  # 5 days
            test_date = base_date + datetime.timedelta(days=i)
            timestamp = datetime.datetime.combine(test_date, datetime.time()).timestamp()
            segment = self.create_test_segment(timestamp=timestamp)
            
            self.manager.write_transcription(segment)
        
        # List files for date range
        start_date = base_date + datetime.timedelta(days=1)  # Skip first day
        end_date = base_date + datetime.timedelta(days=3)    # Skip last day
        
        files = self.manager.list_files_for_date_range(
            "microphone", "raw", start_date, end_date
        )
        
        # Should get 3 files (days 1, 2, 3)
        assert len(files) == 3
        
        # Check file names contain correct dates
        file_names = [f.name for f in files]
        assert "2025-07-16.csv" in file_names
        assert "2025-07-17.csv" in file_names  
        assert "2025-07-18.csv" in file_names
    
    def test_get_folder_structure_info(self):
        """Test getting folder structure information."""
        # Write some test data
        segment = self.create_test_segment()
        self.manager.write_transcription(segment)
        
        info = self.manager.get_folder_structure_info()
        
        assert "base_directory" in info
        assert "processing_stages" in info
        assert "total_files" in info
        assert "total_size_bytes" in info
        
        assert info["total_files"] > 0
        assert info["total_size_bytes"] > 0
        
        # Check processing stages structure
        stages = info["processing_stages"]
        assert len(stages) == 3  # raw, refined, harmonized
        
        stage_names = [stage["name"] for stage in stages]
        assert "raw" in stage_names
        assert "refined" in stage_names
        assert "harmonized" in stage_names
    
    def test_cleanup_old_files(self):
        """Test cleanup of old files."""
        # Create files with different dates
        old_date = datetime.date.today() - datetime.timedelta(days=35)  # 35 days ago
        recent_date = datetime.date.today() - datetime.timedelta(days=5)  # 5 days ago
        
        # Create old file
        old_timestamp = datetime.datetime.combine(old_date, datetime.time()).timestamp()
        old_segment = self.create_test_segment(timestamp=old_timestamp)
        self.manager.write_transcription(old_segment, block_id="old_block")
        
        # Create recent file
        recent_timestamp = datetime.datetime.combine(recent_date, datetime.time()).timestamp()
        recent_segment = self.create_test_segment(timestamp=recent_timestamp)
        self.manager.write_transcription(recent_segment, block_id="recent_block")
        
        # Verify both files exist
        old_file = self.manager._get_daily_file_path(old_date, "microphone", "raw")
        recent_file = self.manager._get_daily_file_path(recent_date, "microphone", "raw")
        assert old_file.exists()
        assert recent_file.exists()
        
        # Cleanup files older than 30 days
        deleted_count = self.manager.cleanup_old_files(days_to_keep=30)
        
        # Old file should be deleted, recent file should remain
        assert deleted_count == 1
        assert not old_file.exists()
        assert recent_file.exists()
    
    def test_context_manager(self):
        """Test using manager as context manager."""
        with TranscriptionOutputManager(self.temp_dir) as manager:
            segment = self.create_test_segment()
            manager.write_transcription(segment)
            
            # Should work normally within context
            today = datetime.date.today()
            file_path = manager._get_daily_file_path(today, "microphone", "raw")
            assert file_path.exists()
        
        # Context should exit cleanly
        assert True  # If we get here, context manager worked
    
    def test_file_permissions_error(self):
        """Test handling of file permission errors."""
        segment = self.create_test_segment()
        
        # Mock open to raise PermissionError
        with patch('builtins.open', side_effect=PermissionError("Permission denied")):
            with pytest.raises(PermissionError):
                self.manager.write_transcription(segment)
    
    def test_invalid_transcription_data(self):
        """Test handling of invalid transcription data."""
        # Create segment with invalid data
        segment = self.create_test_segment()
        
        # Test with invalid confidence (should be caught by CSV record validation)
        segment.confidence = 2.0  # Invalid: > 1.0
        
        with pytest.raises(ValueError):
            self.manager.write_transcription(segment)