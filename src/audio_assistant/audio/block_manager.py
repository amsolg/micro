"""BlockManager for organizing audio chunks into continuous blocks."""

import logging
import queue
import threading
from typing import Optional, List

from .audio_block import AudioBlock
from .level_analyzer import AudioLevelAnalyzer

logger = logging.getLogger(__name__)


class BlockManager:
    """Manages the creation and queuing of AudioBlocks from audio chunks.
    
    The BlockManager groups incoming audio chunks into blocks that represent
    complete utterances. A block ends when:
    1. Audio level drops below threshold (natural speech pause)
    2. Maximum chunks per block is reached (prevent excessive memory usage)
    3. Force completion is requested (shutdown/queue limits)
    """
    
    def __init__(self,
                 source: str,
                 sample_rate: int,
                 channels: int,
                 format_bits: int,
                 max_chunks_per_block: int = 300,
                 max_block_queue_size: int = 100):
        """Initialize the BlockManager.
        
        Args:
            source: Audio source ("microphone" or "system").
            sample_rate: Audio sample rate in Hz.
            channels: Number of audio channels.
            format_bits: Bit depth (8, 16, 24, or 32).
            max_chunks_per_block: Maximum chunks per block before forced completion.
            max_block_queue_size: Maximum number of blocks in queue.
        """
        self.source = source
        self.sample_rate = sample_rate
        self.channels = channels
        self.format_bits = format_bits
        self.max_chunks_per_block = max_chunks_per_block
        
        # Current block being built
        self.current_block: Optional[AudioBlock] = None
        self._lock = threading.Lock()
        
        # Block queue for completed blocks
        self.block_queue: queue.Queue[AudioBlock] = queue.Queue(maxsize=max_block_queue_size)
        
        # Statistics
        self.stats = {
            "blocks_created": 0,
            "chunks_processed": 0,
            "blocks_completed_by_threshold": 0,
            "blocks_completed_by_limit": 0,
            "blocks_force_completed": 0,
            "queue_overflows": 0
        }
        
        logger.info(f"BlockManager initialized for {source}: "
                   f"max_chunks={max_chunks_per_block}, max_blocks={max_block_queue_size}")
    
    def add_chunk(self, chunk: bytes) -> None:
        """Add an audio chunk to the current block.
        
        This method only adds chunks to the current block. Block completion
        is handled separately by check_completion_by_level().
        
        Args:
            chunk: Raw audio data as bytes.
        """
        if not chunk:
            return
        
        with self._lock:
            self.stats["chunks_processed"] += 1
            
            # Create new block if none exists
            if self.current_block is None:
                self.current_block = AudioBlock.create(
                    source=self.source,
                    sample_rate=self.sample_rate,
                    channels=self.channels,
                    format_bits=self.format_bits,
                    initial_chunk=chunk
                )
                logger.debug(f"Started new block {self.current_block.block_id} for {self.source}")
                return
            
            # Add chunk to current block
            self.current_block.add_chunk(chunk)
            
            # Check if block should be completed due to chunk limit
            if self.current_block.chunk_count >= self.max_chunks_per_block:
                chunk_count_before = self.current_block.chunk_count
                self._complete_current_block("limit")
                self.stats["blocks_completed_by_limit"] += 1
                logger.debug(f"Block completed by chunk limit: {chunk_count_before} chunks")
    
    def check_completion_by_level(self, audio_level: float, threshold: float) -> Optional[AudioBlock]:
        """Check if existing block should be completed based on audio level.
        
        This method is called when a chunk is below the threshold. If there's an existing
        block, it should be completed (representing the end of a sentence/utterance).
        
        Args:
            audio_level: Normalized audio level (0.0 to 1.0).
            threshold: Audio level threshold for block completion.
            
        Returns:
            Completed AudioBlock if block was finished, None otherwise.
        """
        with self._lock:
            if self.current_block is None:
                return None
            
            # Complete block when we encounter low-level audio (natural pause)
            if audio_level < threshold:
                completed_block = self._complete_current_block("threshold")
                self.stats["blocks_completed_by_threshold"] += 1
                logger.debug(f"Block completed by low-level chunk: level {audio_level:.3f} < {threshold:.3f}")
                return completed_block
            
            return None
    
    def create_block_from_chunks(self, chunks: List[bytes]) -> Optional[AudioBlock]:
        """Create a block from a list of accumulated chunks.
        
        This method creates a complete block from chunks that were accumulated
        in the transcription queue. This is the correct way to create blocks
        according to the intended logic.
        
        Args:
            chunks: List of audio chunks to include in the block.
            
        Returns:
            Created AudioBlock, or None if chunks list is empty.
        """
        if not chunks:
            return None
            
        with self._lock:
            # Create block with all chunks at once
            block = AudioBlock.create(
                source=self.source,
                sample_rate=self.sample_rate,
                channels=self.channels,
                format_bits=self.format_bits,
                initial_chunk=chunks[0]
            )
            
            # Add remaining chunks
            for chunk in chunks[1:]:
                block.add_chunk(chunk)
            
            # Update statistics
            self.stats["blocks_created"] += 1
            self.stats["chunks_processed"] += len(chunks)
            
            # Queue the completed block
            self._queue_completed_block(block)
            
            logger.info(f"Block {block.block_id} created from {len(chunks)} chunks: "
                       f"{block.duration_ms}ms, {block.total_bytes} bytes")
            
            return block
    
    def force_complete_block(self, reason: str = "forced") -> Optional[AudioBlock]:
        """Force completion of the current block.
        
        This is used when shutting down or when external conditions
        require the current block to be completed immediately.
        
        Args:
            reason: Reason for force completion (for logging).
            
        Returns:
            Completed AudioBlock if one existed, None otherwise.
        """
        with self._lock:
            if self.current_block is None:
                return None
            
            completed_block = self._complete_current_block(reason)
            self.stats["blocks_force_completed"] += 1
            logger.debug(f"Block force completed: {reason}")
            return completed_block
    
    def _complete_current_block(self, completion_reason: str) -> Optional[AudioBlock]:
        """Complete the current block and reset for next block.
        
        Args:
            completion_reason: Reason for completion (for logging).
            
        Returns:
            The completed AudioBlock if it has chunks, None otherwise.
        """
        if self.current_block is None:
            return None
        
        # Don't complete empty blocks
        if self.current_block.chunk_count == 0:
            logger.debug(f"Skipping completion of empty block for {self.source}")
            self.current_block = None
            return None
        
        completed_block = self.current_block
        self.current_block = None
        
        # Update statistics
        self.stats["blocks_created"] += 1
        
        # Queue the completed block
        self._queue_completed_block(completed_block)
        
        logger.info(f"Block {completed_block.block_id} completed ({completion_reason}): "
                   f"{completed_block.chunk_count} chunks, {completed_block.duration_ms}ms, "
                   f"{completed_block.total_bytes} bytes")
        
        return completed_block
    
    def _queue_completed_block(self, block: AudioBlock) -> None:
        """Add completed block to the queue with overflow handling.
        
        Args:
            block: Completed AudioBlock to queue.
        """
        try:
            self.block_queue.put_nowait(block)
            logger.debug(f"Block {block.block_id} queued for transcription")
        except queue.Full:
            # Queue is full, remove oldest block and add new one
            try:
                old_block = self.block_queue.get_nowait()
                self.block_queue.put_nowait(block)
                self.stats["queue_overflows"] += 1
                logger.warning(f"Block queue full, dropped block {old_block.block_id}, "
                             f"queued {block.block_id}")
            except queue.Empty:
                # Race condition, queue was emptied between full check and get
                try:
                    self.block_queue.put_nowait(block)
                except queue.Full:
                    logger.error(f"Failed to queue block {block.block_id} after overflow handling")
    
    def get_block_queue(self) -> queue.Queue[AudioBlock]:
        """Get the queue containing completed blocks.
        
        Returns:
            Queue of AudioBlock objects ready for transcription.
        """
        return self.block_queue
    
    def get_current_block_info(self) -> Optional[dict]:
        """Get information about the current block being built.
        
        Returns:
            Dictionary with current block info, or None if no current block.
        """
        with self._lock:
            if self.current_block is None:
                return None
            
            return {
                "block_id": self.current_block.block_id,
                "chunk_count": self.current_block.chunk_count,
                "duration_ms": self.current_block.duration_ms,
                "total_bytes": self.current_block.total_bytes,
                "timestamp": self.current_block.timestamp
            }
    
    def get_statistics(self) -> dict:
        """Get BlockManager statistics.
        
        Returns:
            Dictionary containing processing statistics.
        """
        with self._lock:
            stats = self.stats.copy()
            stats["current_block_chunks"] = (
                self.current_block.chunk_count if self.current_block else 0
            )
            stats["queued_blocks"] = self.block_queue.qsize()
            stats["max_blocks"] = self.block_queue.maxsize
            return stats
    
    def clear_queue(self) -> int:
        """Clear all blocks from the queue.
        
        Returns:
            Number of blocks that were removed.
        """
        count = 0
        try:
            while True:
                self.block_queue.get_nowait()
                count += 1
        except queue.Empty:
            pass
        
        if count > 0:
            logger.info(f"Cleared {count} blocks from {self.source} block queue")
        
        return count
    
    def shutdown(self) -> Optional[AudioBlock]:
        """Shutdown the BlockManager and complete any pending block.
        
        Returns:
            Final completed block if one existed, None otherwise.
        """
        logger.info(f"Shutting down BlockManager for {self.source}")
        
        # Complete any current block
        final_block = self.force_complete_block("shutdown")
        
        # Log final statistics
        stats = self.get_statistics()
        logger.info(f"BlockManager {self.source} final stats: {stats}")
        
        return final_block