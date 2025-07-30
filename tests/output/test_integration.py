"""Tests for TranscriptionOutputIntegration."""

import tempfile
import shutil
from unittest.mock import Mock, patch, MagicMock
from pathlib import Path

import pytest

from src.audio_assistant.output.integration import TranscriptionOutputIntegration
from src.audio_assistant.output.config import OutputConfig
from src.audio_assistant.transcription.config import DualTranscriptionConfig
from src.audio_assistant.transcription.engine import TranscriptionSegment


class TestTranscriptionOutputIntegration:
    """Test TranscriptionOutputIntegration functionality."""
    
    def setup_method(self):
        """Set up test environment."""
        # Create temporary directory for testing
        self.temp_dir = tempfile.mkdtemp()
        
        # Create test configuration
        self.output_config = OutputConfig(
            base_transcriptions_dir=self.temp_dir,
            enable_csv_output=True,
            include_chunk_count=True,
            include_model_info=True
        )
        
        self.transcription_config = DualTranscriptionConfig(
            mic_model_size="large-v3",
            system_model_size="base"
        )
        
        # Create integration instance
        self.integration = TranscriptionOutputIntegration(
            output_config=self.output_config,
            transcription_config=self.transcription_config
        )
    
    def teardown_method(self):
        """Clean up test environment."""
        # Remove temporary directory
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def create_test_segment(self, source: str = "microphone") -> TranscriptionSegment:
        """Create a test transcription segment."""
        return TranscriptionSegment(
            text="Hello, this is a test transcription.",
            confidence=0.95,
            source=source,
            timestamp=1640995200.123,
            start_time=0.0,
            end_time=2.5,
            duration_ms=2500,
            language="en"
        )
    
    def test_initialization(self):
        """Test integration initialization."""
        assert self.integration.output_config == self.output_config
        assert self.integration.transcription_config == self.transcription_config
        assert self.integration.output_manager is not None
        
        # Check model info extraction
        expected_model_info = {
            "microphone": "large-v3",
            "system": "base"
        }
        assert self.integration._model_info == expected_model_info
    
    def test_initialization_without_transcription_config(self):
        """Test initialization without transcription config."""
        integration = TranscriptionOutputIntegration(output_config=self.output_config)
        
        # Should use default model info
        expected_model_info = {
            "microphone": "unknown",
            "system": "unknown"
        }
        assert integration._model_info == expected_model_info
    
    def test_connect_transcription_engine(self):
        """Test connecting transcription engine."""
        # Create mock transcription engine
        mock_engine = Mock()
        
        self.integration.connect_transcription_engine(mock_engine)
        
        # Check that engine was stored and callbacks were set
        assert self.integration._transcription_engine == mock_engine
        mock_engine.set_callbacks.assert_called_once()
        
        # Check callback arguments
        call_args = mock_engine.set_callbacks.call_args
        assert call_args[1]['mic_callback'] is not None
        assert call_args[1]['system_callback'] is not None
    
    def test_on_microphone_transcription(self):
        """Test microphone transcription callback."""
        segment = self.create_test_segment("microphone")
        
        # Mock the output manager to verify it was called
        with patch.object(self.integration.output_manager, 'write_transcription') as mock_write:
            self.integration._on_microphone_transcription(segment)
            
            # Verify write_transcription was called with correct arguments
            mock_write.assert_called_once()
            call_args = mock_write.call_args
            
            assert call_args[1]['segment'] == segment
            assert call_args[1]['model_name'] == "large-v3"
            assert call_args[1]['processing_stage'] == "raw"
            assert 'block_id' in call_args[1]
            assert 'chunk_count' in call_args[1]
    
    def test_on_system_transcription(self):
        """Test system audio transcription callback."""
        segment = self.create_test_segment("system")
        
        # Mock the output manager to verify it was called
        with patch.object(self.integration.output_manager, 'write_transcription') as mock_write:
            self.integration._on_system_transcription(segment)
            
            # Verify write_transcription was called with correct arguments
            mock_write.assert_called_once()
            call_args = mock_write.call_args
            
            assert call_args[1]['segment'] == segment
            assert call_args[1]['model_name'] == "base"
            assert call_args[1]['processing_stage'] == "raw"
            assert 'block_id' in call_args[1]
            assert 'chunk_count' in call_args[1]
    
    def test_callback_with_csv_output_disabled(self):
        """Test callback behavior when CSV output is disabled."""
        # Disable CSV output
        self.integration.output_config.enable_csv_output = False
        
        segment = self.create_test_segment("microphone")
        
        # Mock the output manager to verify it was NOT called
        with patch.object(self.integration.output_manager, 'write_transcription') as mock_write:
            self.integration._on_microphone_transcription(segment)
            
            # Should not call write_transcription when CSV output is disabled
            mock_write.assert_not_called()
    
    def test_callback_error_handling(self):
        """Test error handling in callbacks."""
        segment = self.create_test_segment("microphone")
        
        # Mock the output manager to raise an exception
        with patch.object(self.integration.output_manager, 'write_transcription', 
                         side_effect=Exception("Test error")):
            # Should not raise exception - should be caught and logged
            self.integration._on_microphone_transcription(segment)
            # If we get here, exception was handled properly
            assert True
    
    def test_get_chunk_count_from_segment(self):
        """Test chunk count estimation from segment."""
        segment = self.create_test_segment()
        segment.duration_ms = 2300  # 2.3 seconds
        
        chunk_count = self.integration._get_chunk_count_from_segment(segment)
        
        # Should estimate based on duration (2300ms / 23ms ≈ 100 chunks)
        assert chunk_count == 100
        
        # Test with zero duration
        segment.duration_ms = 0
        chunk_count = self.integration._get_chunk_count_from_segment(segment)
        assert chunk_count == 1  # Minimum 1 chunk
    
    def test_get_block_id_from_segment(self):
        """Test block ID generation from segment."""
        segment = self.create_test_segment()
        
        block_id = self.integration._get_block_id_from_segment(segment)
        
        assert isinstance(block_id, str)
        assert len(block_id) == 8  # Should be 8 characters
        assert segment.source in block_id or str(int(segment.timestamp * 1000))[-8:] == block_id
    
    def test_write_refined_transcription(self):
        """Test writing refined transcription."""
        segment = self.create_test_segment("microphone")
        
        with patch.object(self.integration.output_manager, 'write_transcription') as mock_write:
            self.integration.write_refined_transcription(
                segment=segment,
                block_id="test123",
                chunk_count=50
            )
            
            mock_write.assert_called_once()
            call_args = mock_write.call_args
            
            assert call_args[1]['segment'] == segment
            assert call_args[1]['block_id'] == "test123"
            assert call_args[1]['chunk_count'] == 50
            assert call_args[1]['model_name'] == "large-v3"
            assert call_args[1]['processing_stage'] == "refined"
    
    def test_write_harmonized_transcription(self):
        """Test writing harmonized transcription."""
        segment = self.create_test_segment("system")
        
        with patch.object(self.integration.output_manager, 'write_transcription') as mock_write:
            self.integration.write_harmonized_transcription(
                segment=segment,
                block_id="test456",
                chunk_count=75
            )
            
            mock_write.assert_called_once()
            call_args = mock_write.call_args
            
            assert call_args[1]['segment'] == segment
            assert call_args[1]['block_id'] == "test456"
            assert call_args[1]['chunk_count'] == 75
            assert call_args[1]['model_name'] == "harmonized"
            assert call_args[1]['processing_stage'] == "harmonized"
    
    def test_get_output_statistics(self):
        """Test getting output statistics."""
        # Mock the output manager's get_folder_structure_info
        mock_folder_info = {
            "base_directory": self.temp_dir,
            "total_files": 5,
            "total_size_bytes": 12345
        }
        
        with patch.object(self.integration.output_manager, 'get_folder_structure_info',
                         return_value=mock_folder_info):
            stats = self.integration.get_output_statistics()
            
            assert "output_config" in stats
            assert "folder_structure" in stats
            assert "model_info" in stats
            assert "connected_engine" in stats
            
            assert stats["folder_structure"] == mock_folder_info
            assert stats["model_info"]["microphone"] == "large-v3"
            assert stats["model_info"]["system"] == "base"
            assert stats["connected_engine"] is False  # No engine connected yet
    
    def test_get_output_statistics_with_connected_engine(self):
        """Test statistics with connected engine."""
        mock_engine = Mock()
        self.integration.connect_transcription_engine(mock_engine)
        
        with patch.object(self.integration.output_manager, 'get_folder_structure_info',
                         return_value={}):
            stats = self.integration.get_output_statistics()
            assert stats["connected_engine"] is True
    
    def test_cleanup_old_files_enabled(self):
        """Test cleanup when enabled."""
        self.integration.output_config.enable_cleanup = True
        self.integration.output_config.cleanup_days = 15
        
        with patch.object(self.integration.output_manager, 'cleanup_old_files',
                         return_value=3) as mock_cleanup:
            deleted_count = self.integration.cleanup_old_files()
            
            assert deleted_count == 3
            mock_cleanup.assert_called_once_with(15)
    
    def test_cleanup_old_files_disabled(self):
        """Test cleanup when disabled."""
        self.integration.output_config.enable_cleanup = False
        
        with patch.object(self.integration.output_manager, 'cleanup_old_files') as mock_cleanup:
            deleted_count = self.integration.cleanup_old_files()
            
            assert deleted_count == 0
            mock_cleanup.assert_not_called()
    
    def test_context_manager(self):
        """Test using integration as context manager."""
        with TranscriptionOutputIntegration(self.output_config, self.transcription_config) as integration:
            assert integration is not None
            
            # Should work normally within context
            segment = self.create_test_segment()
            integration._on_microphone_transcription(segment)
        
        # Context should exit cleanly
        assert True  # If we get here, context manager worked
    
    def test_real_integration_flow(self):
        """Test real integration flow with actual file writing."""
        # Create a real transcription segment
        segment = self.create_test_segment("microphone")
        
        # Process through integration
        self.integration._on_microphone_transcription(segment)
        
        # Verify file was created
        import datetime
        today = datetime.date.today()
        expected_file = Path(self.temp_dir) / "raw" / "microphone" / str(today.year) / f"{today.month:02d}" / f"{today.strftime('%Y-%m-%d')}.csv"
        
        assert expected_file.exists()
        
        # Verify content
        with open(expected_file, 'r', encoding='utf-8') as f:
            content = f.read()
            assert "Hello, this is a test transcription." in content
            assert "large-v3" in content
            assert "microphone" in content
            assert "raw" in content