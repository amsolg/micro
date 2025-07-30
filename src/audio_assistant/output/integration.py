"""Integration module for connecting output manager with transcription engines."""

import logging
from typing import Optional, Dict, Any

from .manager import TranscriptionOutputManager
from .config import OutputConfig
from ..transcription.engine import TranscriptionSegment, DualTranscriptionEngine
from ..transcription.config import DualTranscriptionConfig

logger = logging.getLogger(__name__)


class TranscriptionOutputIntegration:
    """Integrates transcription output management with transcription engines.
    
    This class acts as a bridge between the DualTranscriptionEngine and the
    TranscriptionOutputManager, automatically capturing transcription results
    and storing them in the structured CSV format.
    """
    
    def __init__(self, 
                 output_config: OutputConfig = None,
                 transcription_config: DualTranscriptionConfig = None):
        """Initialize the integration.
        
        Args:
            output_config: Configuration for output management.
            transcription_config: Configuration for transcription (used for model info).
        """
        self.output_config = output_config or OutputConfig()
        self.transcription_config = transcription_config
        
        # Initialize output manager
        self.output_manager = TranscriptionOutputManager(
            base_transcriptions_dir=str(self.output_config.transcriptions_dir)
        )
        
        # Track model information for metadata
        self._model_info: Dict[str, str] = {}
        self._setup_model_info()
        
        # Connected transcription engine
        self._transcription_engine: Optional[DualTranscriptionEngine] = None
        
        logger.info("TranscriptionOutputIntegration initialized")
    
    def _setup_model_info(self) -> None:
        """Set up model information from transcription config."""
        if self.transcription_config:
            self._model_info = {
                "microphone": self.transcription_config.mic_model_size,
                "system": self.transcription_config.system_model_size
            }
        else:
            # Default fallback
            self._model_info = {
                "microphone": "unknown",
                "system": "unknown"
            }
    
    def connect_transcription_engine(self, engine: DualTranscriptionEngine) -> None:
        """Connect a dual transcription engine and set up callbacks.
        
        Args:
            engine: The dual transcription engine to connect.
        """
        self._transcription_engine = engine
        
        # Ensure model information is set up (in case transcription config changed)
        self._setup_model_info()
        
        # Set up callbacks for automatic CSV writing
        engine.set_callbacks(
            mic_callback=self._on_microphone_transcription,
            system_callback=self._on_system_transcription
        )
        
        logger.info("Connected transcription engine with callbacks configured")
    
    def _on_microphone_transcription(self, segment: TranscriptionSegment) -> None:
        """Handle microphone transcription results.
        
        Args:
            segment: The transcription segment to process.
        """
        try:
            if self.output_config.enable_csv_output:
                # Get additional metadata
                model_name = self._model_info.get("microphone", "unknown")
                chunk_count = self._get_chunk_count_from_segment(segment)
                
                # Write to CSV
                self.output_manager.write_transcription(
                    segment=segment,
                    block_id=self._get_block_id_from_segment(segment),
                    chunk_count=chunk_count if self.output_config.include_chunk_count else 0,
                    model_name=model_name if self.output_config.include_model_info else "unknown",
                    processing_stage="raw"
                )
                
                logger.debug(f"Saved microphone transcription: {segment.text[:50]}...")
                
        except Exception as e:
            logger.error(f"Error processing microphone transcription: {e}")
    
    def _on_system_transcription(self, segment: TranscriptionSegment) -> None:
        """Handle system audio transcription results.
        
        Args:
            segment: The transcription segment to process.
        """
        try:
            if self.output_config.enable_csv_output:
                # Get additional metadata
                model_name = self._model_info.get("system", "unknown")
                chunk_count = self._get_chunk_count_from_segment(segment)
                
                # Write to CSV
                self.output_manager.write_transcription(
                    segment=segment,
                    block_id=self._get_block_id_from_segment(segment),
                    chunk_count=chunk_count if self.output_config.include_chunk_count else 0,
                    model_name=model_name if self.output_config.include_model_info else "unknown",
                    processing_stage="raw"
                )
                
                logger.debug(f"Saved system transcription: {segment.text[:50]}...")
                
        except Exception as e:
            logger.error(f"Error processing system transcription: {e}")
    
    def _get_chunk_count_from_segment(self, segment: TranscriptionSegment) -> int:
        """Extract chunk count from transcription segment.
        
        This is a placeholder - in reality, chunk count would need to be
        passed through the transcription process or estimated from duration.
        
        Args:
            segment: The transcription segment.
            
        Returns:
            Estimated chunk count based on duration.
        """
        # Estimate chunk count based on duration
        # Assuming ~23ms per chunk on average (typical for 1024 samples at 44.1kHz)
        if segment.duration_ms > 0:
            estimated_chunks = max(1, segment.duration_ms // 23)
            return estimated_chunks
        return 1
    
    def _get_block_id_from_segment(self, segment: TranscriptionSegment) -> str:
        """Generate or extract block ID from transcription segment.
        
        Args:
            segment: The transcription segment.
            
        Returns:
            Block ID for the segment.
        """
        # For now, generate a simple block ID based on timestamp
        # In a more sophisticated implementation, this would come from the AudioBlock
        timestamp_str = str(int(segment.timestamp * 1000))  # milliseconds
        return f"{segment.source}_{timestamp_str}"[-8:]  # Last 8 chars
    
    def write_refined_transcription(self,
                                  segment: TranscriptionSegment,
                                  block_id: str = None,
                                  chunk_count: int = 0) -> None:
        """Write a refined transcription segment.
        
        Args:
            segment: The refined transcription segment.
            block_id: Unique identifier for the audio block.
            chunk_count: Number of audio chunks in the block.
        """
        model_name = self._model_info.get(segment.source, "unknown")
        
        self.output_manager.write_transcription(
            segment=segment,
            block_id=block_id or self._get_block_id_from_segment(segment),
            chunk_count=chunk_count,
            model_name=model_name,
            processing_stage="refined"
        )
        
        logger.debug(f"Saved refined transcription: {segment.text[:50]}...")
    
    def write_harmonized_transcription(self,
                                     segment: TranscriptionSegment,
                                     block_id: str = None,
                                     chunk_count: int = 0) -> None:
        """Write a harmonized transcription segment.
        
        Args:
            segment: The harmonized transcription segment.
            block_id: Unique identifier for the audio block.
            chunk_count: Number of audio chunks in the block.
        """
        model_name = "harmonized"  # Special model name for harmonized results
        
        self.output_manager.write_transcription(
            segment=segment,
            block_id=block_id or self._get_block_id_from_segment(segment),
            chunk_count=chunk_count,
            model_name=model_name,
            processing_stage="harmonized"
        )
        
        logger.debug(f"Saved harmonized transcription: {segment.text[:50]}...")
    
    def get_output_statistics(self) -> Dict[str, Any]:
        """Get statistics about the output system.
        
        Returns:
            Dictionary with output system statistics.
        """
        folder_info = self.output_manager.get_folder_structure_info()
        
        return {
            "output_config": self.output_config.to_dict(),
            "folder_structure": folder_info,
            "model_info": self._model_info,
            "connected_engine": self._transcription_engine is not None
        }
    
    def cleanup_old_files(self) -> int:
        """Clean up old transcription files.
        
        Returns:
            Number of files deleted.
        """
        if self.output_config.enable_cleanup:
            return self.output_manager.cleanup_old_files(self.output_config.cleanup_days)
        return 0
    
    def __enter__(self):
        """Context manager entry."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        # Clean up output manager
        if hasattr(self.output_manager, '__exit__'):
            self.output_manager.__exit__(exc_type, exc_val, exc_tb)