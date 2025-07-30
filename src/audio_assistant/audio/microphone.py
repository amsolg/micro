"""Microphone audio capture implementation using PyAudio."""

import logging
import queue
import threading
import time
from typing import Optional

import pyaudio

from .config import AudioConfig
from .level_analyzer import AudioLevelAnalyzer
from .block_manager import BlockManager
from .audio_block import AudioBlock
from .audio_chunk import AudioChunk, AudioChunkMetadata, create_audio_chunk


logger = logging.getLogger(__name__)


class MicrophoneCapture:
    """Continuous microphone audio capture using PyAudio.

    This class provides thread-safe microphone audio capture with automatic
    error recovery and proper resource management. Audio data is captured
    in configurable chunks and placed in a thread-safe queue for processing.
    """

    def __init__(self, config: AudioConfig) -> None:
        """Initialize the microphone capture system.

        Args:
            config: Audio configuration settings.

        Raises:
            ValueError: If the configuration is invalid.
        """
        config.validate()
        self._config = config

        # PyAudio instance and stream
        self._pyaudio: Optional[pyaudio.PyAudio] = None
        self._stream: Optional[pyaudio.Stream] = None

        # Threading components
        self._capture_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._audio_queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        self._ui_queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        
        # Block manager for organizing chunks into blocks
        self.block_manager = BlockManager(
            source="microphone",
            sample_rate=config.sample_rate,
            channels=config.channels,
            format_bits=config.format_bits,
            max_block_queue_size=config.max_block_queue_size
        )

        # Chunk tracking with metadata
        self._sequence_number = 0  # Sequential chunk counter
        self._capture_start_time = 0.0  # Timestamp when capture started
        
        # New block creation logic state
        self._consecutive_silent_chunks = 0  # Track consecutive silent chunks
        self._silent_threshold = 0.01  # 1% level threshold for silence
        
        # State tracking
        self._is_capturing = False
        self._capture_lock = threading.Lock()

        logger.info(f"Initialized MicrophoneCapture with config: {config}")

    def _calculate_required_silent_chunks(self, queue_size: int) -> int:
        """Calculate required consecutive silent chunks based on queue size.
        
        Logic:
        - x = 5 when queue count < 500
        - x = 4 when queue count >= 500 and < 700  
        - x = 3 when queue count >= 700
        
        Args:
            queue_size: Current number of chunks in the audio queue.
            
        Returns:
            Required number of consecutive silent chunks for block creation.
        """
        if queue_size < 500:
            return 5
        elif queue_size < 700:
            return 4
        else:
            return 3

    def _create_block_from_all_chunks(self) -> None:
        """Create an AudioBlock from ALL chunks in the queue when conditions are met.
        
        This method empties the entire chunk queue and creates a single block.
        The block's timestamp will be from the first chunk.
        """
        try:
            queue_size = self._audio_queue.qsize()
            if queue_size == 0:
                return
                
            collected_chunks = []
            first_chunk_timestamp = None
            
            # Collect ALL chunks from the queue
            while not self._audio_queue.empty():
                try:
                    audio_chunk = self._audio_queue.get_nowait()
                    collected_chunks.append(audio_chunk.data)  # Extract raw bytes for block
                    
                    # Store timestamp from first chunk
                    if first_chunk_timestamp is None:
                        first_chunk_timestamp = audio_chunk.metadata.timestamp
                        
                except queue.Empty:
                    break
            
            if collected_chunks:
                # Create block from collected raw bytes
                completed_block = self.block_manager.create_block_from_chunks(collected_chunks)
                
                # Set the block timestamp to the first chunk's timestamp
                if first_chunk_timestamp is not None:
                    completed_block.timestamp = first_chunk_timestamp
                
                logger.info(f"Created microphone block from {len(collected_chunks)} chunks (first chunk timestamp: {first_chunk_timestamp:.3f}): {completed_block}")
                
                # Reset consecutive silent chunk counter after creating block
                self._consecutive_silent_chunks = 0
                
        except Exception as e:
            logger.warning(f"Error creating block from queue: {e}")

    def _create_final_block(self) -> None:
        """Create a final AudioBlock from any remaining chunks when stopping capture."""
        try:
            # Use the same logic as regular block creation
            if self._audio_queue.qsize() > 0:
                logger.info(f"Creating final block from {self._audio_queue.qsize()} remaining chunks")
                self._create_block_from_all_chunks()
                    
        except Exception as e:
            logger.warning(f"Error creating final block: {e}")

    def start_capture(self) -> None:
        """Start continuous microphone audio capture.

        This method starts a dedicated thread for audio capture. If capture
        is already running, this method does nothing.

        Raises:
            RuntimeError: If PyAudio initialization fails.
        """
        with self._capture_lock:
            if self._is_capturing:
                logger.warning("Microphone capture is already running")
                return

            try:
                self._initialize_pyaudio()
                self._initialize_stream()

                # Reset stop event and initialize tracking
                self._stop_event.clear()
                self._sequence_number = 0
                self._capture_start_time = time.time()
                
                self._capture_thread = threading.Thread(
                    target=self._capture_loop, name="MicrophoneCapture", daemon=True
                )
                self._capture_thread.start()

                self._is_capturing = True
                logger.info("Microphone capture started successfully")

            except Exception as e:
                self._cleanup_resources()
                raise RuntimeError(f"Failed to start microphone capture: {e}") from e

    def stop_capture(self) -> None:
        """Stop microphone audio capture and cleanup resources.

        This method gracefully stops the capture thread and cleans up
        all PyAudio resources. It's safe to call multiple times.
        """
        with self._capture_lock:
            if not self._is_capturing:
                logger.debug("Microphone capture is not running")
                return

            logger.info("Stopping microphone capture...")

            # Signal the capture thread to stop
            self._stop_event.set()

            # Wait for capture thread to finish
            if self._capture_thread and self._capture_thread.is_alive():
                self._capture_thread.join(timeout=5.0)
                if self._capture_thread.is_alive():
                    logger.warning("Capture thread did not stop within timeout")

            # Create final block from any remaining chunks
            self._create_final_block()

            self._cleanup_resources()
            self._is_capturing = False

            logger.info("Microphone capture stopped successfully")

    def get_audio_queue(self) -> queue.Queue:
        """Get the queue containing captured audio data for transcription.

        Returns:
            Queue containing audio data chunks as bytes objects.
        """
        return self._audio_queue
    
    def get_ui_queue(self) -> queue.Queue:
        """Get the queue containing captured audio data for UI visualization.

        Returns:
            Queue containing audio data chunks as bytes objects.
        """
        return self._ui_queue

    def is_capturing(self) -> bool:
        """Check if microphone capture is currently active.

        Returns:
            True if capture is running, False otherwise.
        """
        return self._is_capturing

    def clear_queue(self) -> int:
        """Clear all pending audio data from the queue.

        Returns:
            Number of items that were removed from the queue.
        """
        count = 0
        try:
            while True:
                self._audio_queue.get_nowait()
                count += 1
        except queue.Empty:
            pass

        if count > 0:
            logger.debug(f"Cleared {count} audio chunks from queue")

        return count

    def _initialize_pyaudio(self) -> None:
        """Initialize PyAudio instance.

        Raises:
            RuntimeError: If PyAudio initialization fails.
        """
        try:
            self._pyaudio = pyaudio.PyAudio()
            logger.debug("PyAudio initialized successfully")

            # Log available input devices for debugging
            device_count = self._pyaudio.get_device_count()
            for i in range(device_count):
                device_info = self._pyaudio.get_device_info_by_index(i)
                if device_info["maxInputChannels"] > 0:
                    logger.debug(f"Input device {i}: {device_info['name']}")

        except Exception as e:
            raise RuntimeError(f"Failed to initialize PyAudio: {e}") from e

    def _initialize_stream(self) -> None:
        """Initialize PyAudio input stream.

        Raises:
            RuntimeError: If stream initialization fails.
        """
        if not self._pyaudio:
            raise RuntimeError("PyAudio not initialized")

        try:
            # Get PyAudio format constant
            if self._config.format_bits == 8:
                pyaudio_format = pyaudio.paInt8
            elif self._config.format_bits == 16:
                pyaudio_format = pyaudio.paInt16
            elif self._config.format_bits == 24:
                pyaudio_format = pyaudio.paInt24
            elif self._config.format_bits == 32:
                pyaudio_format = pyaudio.paInt32
            else:
                raise ValueError(f"Unsupported format bits: {self._config.format_bits}")

            self._stream = self._pyaudio.open(
                format=pyaudio_format,
                channels=self._config.channels,
                rate=self._config.sample_rate,
                input=True,
                input_device_index=self._config.input_device_index,
                frames_per_buffer=self._config.chunk_size,
                stream_callback=None,  # We'll use blocking read
            )

            logger.debug("Audio stream initialized successfully")

        except Exception as e:
            raise RuntimeError(f"Failed to initialize audio stream: {e}") from e

    def _capture_loop(self) -> None:
        """Main capture loop running in dedicated thread.

        This method continuously reads audio data from the microphone
        and places it in the queue. It handles errors and attempts
        automatic recovery.
        """
        logger.info("Starting audio capture loop")
        retry_count = 0

        while not self._stop_event.is_set():
            try:
                if not self._stream:
                    logger.error("Audio stream is None in capture loop")
                    break

                # Read audio data from stream
                audio_data = self._stream.read(
                    self._config.chunk_size, exception_on_overflow=False
                )

                # Always put in UI visualization queue (for real-time display)
                try:
                    self._ui_queue.put_nowait(audio_data)
                except queue.Full:
                    # Queue is full, drop oldest data and add new
                    try:
                        self._ui_queue.get_nowait()  # Remove oldest
                        self._ui_queue.put_nowait(audio_data)
                        logger.warning("UI audio queue full, dropped oldest chunk")
                    except queue.Empty:
                        pass  # Race condition, queue was cleared

                # Create AudioChunk with metadata for all captured audio
                try:
                    # Calculate audio levels for metadata
                    raw_rms = AudioLevelAnalyzer.calculate_rms_level(
                        audio_data, 
                        self._config.format_bits, 
                        self._config.channels
                    )
                    normalized_level = AudioLevelAnalyzer.normalize_level(
                        raw_rms, 
                        self._config.format_bits
                    )
                    
                    # Calculate peak level
                    peak_level = AudioLevelAnalyzer.calculate_peak_level(
                        audio_data, 
                        self._config.format_bits, 
                        self._config.channels
                    )
                    
                    # Create AudioChunk with metadata (no level threshold)
                    audio_chunk = create_audio_chunk(
                        audio_data=audio_data,
                        rms_level=raw_rms,
                        normalized_level=normalized_level,
                        peak_level=peak_level,
                        sequence_number=self._sequence_number,
                        capture_start_time=self._capture_start_time,
                        source="microphone",
                        sample_rate=self._config.sample_rate,
                        channels=self._config.channels,
                        format_bits=self._config.format_bits
                    )
                    
                    # Increment sequence number
                    self._sequence_number += 1
                    
                    # Step 1: Every chunk gets into its chunk queue
                    try:
                        self._audio_queue.put_nowait(audio_chunk)
                    except queue.Full:
                        # Queue is full, drop oldest data and add new
                        try:
                            self._audio_queue.get_nowait()  # Remove oldest
                            self._audio_queue.put_nowait(audio_chunk)
                            logger.warning("Audio queue full, dropped oldest chunk")
                        except queue.Empty:
                            pass  # Race condition, queue was cleared
                    
                    # Step 2: Check if chunk is silent (level below 1%)
                    is_silent = normalized_level < self._silent_threshold
                    
                    if is_silent:
                        self._consecutive_silent_chunks += 1
                    else:
                        self._consecutive_silent_chunks = 0  # Reset counter on non-silent chunk
                    
                    # Step 3: Check block creation conditions
                    current_queue_size = self._audio_queue.qsize()
                    required_silent_chunks = self._calculate_required_silent_chunks(current_queue_size)
                    
                    # Step 4: Create block if all conditions are met
                    if (current_queue_size >= 50 and  # Condition 2.1: At least 50 chunks 
                        self._consecutive_silent_chunks >= required_silent_chunks):  # Condition 2.2: x consecutive silent chunks
                        
                        logger.info(f"Block creation triggered: queue_size={current_queue_size}, consecutive_silent={self._consecutive_silent_chunks}, required_silent={required_silent_chunks}")
                        self._create_block_from_all_chunks()  # Step 4: Dump entire queue into block
                    
                    logger.debug(f"Captured chunk {self._sequence_number}: level={normalized_level:.3f}, silent={is_silent}, consecutive_silent={self._consecutive_silent_chunks}/{required_silent_chunks}")
                        
                except Exception as level_error:
                    # If level calculation fails, create chunk with default values
                    logger.warning(f"Audio level calculation failed: {level_error}, using default values")
                    try:
                        audio_chunk = create_audio_chunk(
                            audio_data=audio_data,
                            rms_level=0.0,
                            normalized_level=0.0,
                            peak_level=0.0,
                            sequence_number=self._sequence_number,
                            capture_start_time=self._capture_start_time,
                            source="microphone",
                            sample_rate=self._config.sample_rate,
                            channels=self._config.channels,
                            format_bits=self._config.format_bits
                        )
                        
                        self._sequence_number += 1
                        
                        # Add to queue (every chunk gets into queue)
                        try:
                            self._audio_queue.put_nowait(audio_chunk)
                        except queue.Full:
                            try:
                                self._audio_queue.get_nowait()  # Remove oldest
                                self._audio_queue.put_nowait(audio_chunk)
                                logger.warning("Audio queue full, dropped oldest chunk")
                            except queue.Empty:
                                pass
                        
                        # Use default level (assume not silent) for consecutive chunk tracking
                        self._consecutive_silent_chunks = 0
                        
                    except Exception as chunk_error:
                        logger.warning(f"Error creating default audio chunk: {chunk_error}")
                
                retry_count = 0  # Reset retry count on success

            except Exception as e:
                logger.error(f"Error in capture loop: {e}")
                retry_count += 1

                if retry_count >= self._config.max_retry_attempts:
                    logger.error(
                        f"Max retry attempts ({self._config.max_retry_attempts}) reached, stopping capture"
                    )
                    break

                # Wait before retrying
                logger.info(
                    f"Retrying capture in {self._config.retry_delay} seconds (attempt {retry_count})"
                )
                time.sleep(self._config.retry_delay)

                # Attempt to reinitialize stream
                try:
                    self._cleanup_stream()
                    self._initialize_stream()
                    logger.info("Stream reinitialized successfully")
                except Exception as reinit_error:
                    logger.error(f"Failed to reinitialize stream: {reinit_error}")

        logger.info("Audio capture loop ended")

    def _cleanup_resources(self) -> None:
        """Clean up all PyAudio resources."""
        self._cleanup_stream()

        if self._pyaudio:
            try:
                self._pyaudio.terminate()
                logger.debug("PyAudio terminated successfully")
            except Exception as e:
                logger.error(f"Error terminating PyAudio: {e}")
            finally:
                self._pyaudio = None

    def _cleanup_stream(self) -> None:
        """Clean up PyAudio stream."""
        if self._stream:
            try:
                if self._stream.is_active():
                    self._stream.stop_stream()
                self._stream.close()
                logger.debug("Audio stream closed successfully")
            except Exception as e:
                logger.error(f"Error closing audio stream: {e}")
            finally:
                self._stream = None
    
    def get_audio_queue(self) -> queue.Queue:
        """Get the audio queue for transcription processing.

        Returns:
            Thread-safe queue containing audio chunks.
        """
        return self._audio_queue
    
    def get_ui_queue(self) -> queue.Queue:
        """Get the audio queue for UI visualization.

        Returns:
            Thread-safe queue containing audio chunks.
        """
        return self._ui_queue
    
    def get_block_queue(self) -> queue.Queue:
        """Get the block queue for transcription processing.

        Returns:
            Thread-safe queue containing AudioBlock objects.
        """
        return self.block_manager.get_block_queue()

    def __enter__(self) -> "MicrophoneCapture":
        """Context manager entry."""
        self.start_capture()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.stop_capture()
