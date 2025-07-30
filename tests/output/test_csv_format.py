"""Tests for CSV format handling."""

import datetime
import io
import pytest
from unittest.mock import Mock

from src.audio_assistant.output.csv_format import (
    TranscriptionCSVRecord,
    CSVColumnSchema,
    CSVWriter
)
from src.audio_assistant.transcription.engine import TranscriptionSegment


class TestCSVColumnSchema:
    """Test CSV column schema definition."""
    
    def test_column_definitions(self):
        """Test that all required columns are defined."""
        expected_columns = [
            "block_id", "timestamp_utc", "timestamp_local", "text_raw",
            "confidence", "duration_ms", "source_device", "model_name",
            "language", "chunk_count", "processing_stage"
        ]
        
        assert CSVColumnSchema.COLUMNS == expected_columns
    
    def test_get_header_row(self):
        """Test getting CSV header row."""
        header = CSVColumnSchema.get_header_row()
        assert isinstance(header, list)
        assert len(header) == 11
        assert header[0] == "block_id"
        assert header[-1] == "processing_stage"
    
    def test_validate_record_dict_valid(self):
        """Test validation of valid record dictionary."""
        record = {col: "test_value" for col in CSVColumnSchema.COLUMNS}
        assert CSVColumnSchema.validate_record_dict(record) is True
    
    def test_validate_record_dict_missing_column(self):
        """Test validation fails for missing column."""
        record = {col: "test_value" for col in CSVColumnSchema.COLUMNS[:-1]}
        assert CSVColumnSchema.validate_record_dict(record) is False


class TestTranscriptionCSVRecord:
    """Test TranscriptionCSVRecord creation and validation."""
    
    def create_test_segment(self) -> TranscriptionSegment:
        """Create a test transcription segment."""
        return TranscriptionSegment(
            text="Hello, this is a test transcription.",
            confidence=0.95,
            source="microphone",
            timestamp=1640995200.123,  # 2022-01-01 00:00:00.123 UTC
            start_time=0.0,
            end_time=2.5,
            duration_ms=2500,
            language="en"
        )
    
    def test_from_transcription_segment(self):
        """Test creating CSV record from transcription segment."""
        segment = self.create_test_segment()
        
        record = TranscriptionCSVRecord.from_transcription_segment(
            segment=segment,
            block_id="test123",
            chunk_count=25,
            model_name="large-v3",
            processing_stage="raw"
        )
        
        assert record.block_id == "test123"
        assert record.text_raw == "Hello, this is a test transcription."
        assert record.confidence == 0.95
        assert record.duration_ms == 2500
        assert record.source_device == "microphone"
        assert record.model_name == "large-v3"
        assert record.language == "en"
        assert record.chunk_count == 25
        assert record.processing_stage == "raw"
        
        # Check timestamp formatting
        assert "2022-01-01" in record.timestamp_utc
        assert "T" in record.timestamp_utc  # ISO format
        assert len(record.timestamp_local) > 10  # Has date and time
    
    def test_from_transcription_segment_auto_block_id(self):
        """Test auto-generation of block ID."""
        segment = self.create_test_segment()
        
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        
        assert record.block_id is not None
        assert len(record.block_id) == 8  # Short UUID
        assert record.processing_stage == "raw"  # Default
    
    def test_to_dict(self):
        """Test converting record to dictionary."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment, block_id="test123")
        
        record_dict = record.to_dict()
        
        assert isinstance(record_dict, dict)
        assert record_dict["block_id"] == "test123"
        assert record_dict["text_raw"] == segment.text
        assert record_dict["confidence"] == segment.confidence
        assert all(col in record_dict for col in CSVColumnSchema.COLUMNS)
    
    def test_to_csv_row(self):
        """Test converting record to CSV row."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment, block_id="test123")
        
        csv_row = record.to_csv_row()
        
        assert isinstance(csv_row, list)
        assert len(csv_row) == len(CSVColumnSchema.COLUMNS)
        assert csv_row[0] == "test123"  # block_id is first column
        assert all(isinstance(item, str) for item in csv_row)
    
    def test_validate_valid_record(self):
        """Test validation of valid record."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        
        assert record.validate() is True
    
    def test_validate_invalid_confidence(self):
        """Test validation fails for invalid confidence."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        record.confidence = 1.5  # Invalid: > 1.0
        
        assert record.validate() is False
    
    def test_validate_invalid_duration(self):
        """Test validation fails for invalid duration."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        record.duration_ms = -100  # Invalid: negative
        
        assert record.validate() is False
    
    def test_validate_invalid_source(self):
        """Test validation fails for invalid source."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        record.source_device = "invalid_source"
        
        assert record.validate() is False
    
    def test_validate_invalid_processing_stage(self):
        """Test validation fails for invalid processing stage."""
        segment = self.create_test_segment()
        record = TranscriptionCSVRecord.from_transcription_segment(segment)
        record.processing_stage = "invalid_stage"
        
        assert record.validate() is False


class TestCSVWriter:
    """Test CSV writing functionality."""
    
    def create_test_record(self) -> TranscriptionCSVRecord:
        """Create a test CSV record."""
        segment = TranscriptionSegment(
            text="Test transcription",
            confidence=0.9,
            source="microphone",
            timestamp=1640995200.0,
            start_time=0.0,
            end_time=1.0,
            duration_ms=1000,
            language="en"
        )
        
        return TranscriptionCSVRecord.from_transcription_segment(
            segment, block_id="test123", model_name="base"
        )
    
    def test_write_header(self):
        """Test writing CSV header."""
        output = io.StringIO()
        CSVWriter.write_header(output)
        
        content = output.getvalue()
        header_line = content.strip()
        
        # Check that header contains all columns
        for column in CSVColumnSchema.COLUMNS:
            assert column in header_line
        
        # Check CSV format
        assert "," in header_line
        assert header_line.startswith("block_id")
        assert header_line.endswith("processing_stage")
    
    def test_write_record(self):
        """Test writing single CSV record."""
        output = io.StringIO()
        record = self.create_test_record()
        
        CSVWriter.write_record(output, record)
        
        content = output.getvalue()
        data_line = content.strip()
        
        # Check that record data is present
        assert "test123" in data_line  # block_id
        assert "Test transcription" in data_line  # text
        assert "0.9" in data_line  # confidence
        assert "microphone" in data_line  # source
        
        # Check CSV format
        assert "," in data_line
        assert data_line.count(",") == len(CSVColumnSchema.COLUMNS) - 1
    
    def test_write_record_invalid(self):
        """Test writing invalid record raises error."""
        output = io.StringIO()
        record = self.create_test_record()
        record.confidence = 2.0  # Invalid
        
        with pytest.raises(ValueError, match="Invalid CSV record"):
            CSVWriter.write_record(output, record)
    
    def test_write_records_multiple(self):
        """Test writing multiple CSV records."""
        output = io.StringIO()
        records = [self.create_test_record() for _ in range(3)]
        
        # Make records unique
        for i, record in enumerate(records):
            record.block_id = f"test{i}"
            record.text_raw = f"Test transcription {i}"
        
        CSVWriter.write_records(output, records)
        
        content = output.getvalue()
        lines = content.strip().split('\n')
        
        assert len(lines) == 3  # 3 records
        assert "test0" in lines[0]
        assert "test1" in lines[1]
        assert "test2" in lines[2]
    
    def test_write_records_with_invalid_record(self):
        """Test writing multiple records fails if any is invalid."""
        output = io.StringIO()
        records = [self.create_test_record() for _ in range(3)]
        records[1].confidence = 2.0  # Make second record invalid
        
        with pytest.raises(ValueError, match="Invalid CSV record"):
            CSVWriter.write_records(output, records)