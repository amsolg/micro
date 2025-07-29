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
            max_chunks_per_block=config.max_chunks_per_block,
            max_block_queue_size=config.max_block_queue_size
        )

        # State tracking
        self._is_capturing = False
        self._capture_lock = threading.Lock()

        logger.info(f"Initialized MicrophoneCapture with config: {config}")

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

                # Reset stop event and start capture thread
                self._stop_event.clear()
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

                # Process chunk through BlockManager for block-based transcription
                try:
                    # Calculate normalized RMS level (0.0 to 1.0)
                    raw_rms = AudioLevelAnalyzer.calculate_rms_level(
                        audio_data, 
                        self._config.format_bits, 
                        self._config.channels
                    )
                    normalized_level = AudioLevelAnalyzer.normalize_level(
                        raw_rms, 
                        self._config.format_bits
                    )
                    
                    # Process chunks based on audio level threshold
                    if normalized_level >= self._config.audio_level_threshold:
                        # Add chunk to transcription queue (accumulate chunks)
                        try:
                            self._audio_queue.put_nowait(audio_data)
                        except queue.Full:
                            # Queue is full, drop oldest data and add new
                            try:
                                self._audio_queue.get_nowait()  # Remove oldest
                                self._audio_queue.put_nowait(audio_data)
                                logger.warning("Transcription audio queue full, dropped oldest chunk")
                            except queue.Empty:
                                pass  # Race condition, queue was cleared
                    else:
                        # Low-level chunk - create block from accumulated chunks and empty queue
                        if not self._audio_queue.empty():
                            # Collect all chunks from the queue
                            accumulated_chunks = []
                            try:
                                while True:
                                    chunk = self._audio_queue.get_nowait()
                                    accumulated_chunks.append(chunk)
                            except queue.Empty:
                                pass
                            
                            # Create block from accumulated chunks
                            if accumulated_chunks:
                                completed_block = self.block_manager.create_block_from_chunks(accumulated_chunks)
                                logger.info(f"Microphone block created from {len(accumulated_chunks)} chunks: {completed_block}")
                            
                            logger.debug(f"Chunk queue emptied: {len(accumulated_chunks)} chunks consumed")
                        
                except Exception as level_error:
                    # If level calculation fails, add chunk anyway (assume high level)
                    logger.warning(f"Audio level calculation failed: {level_error}, adding chunk anyway")
                    try:
                        self._audio_queue.put_nowait(audio_data)
                    except queue.Full:
                        try:
                            self._audio_queue.get_nowait()  # Remove oldest
                            self._audio_queue.put_nowait(audio_data)
                            logger.warning("Transcription audio queue full, dropped oldest chunk")
                        except queue.Empty:
                            pass
                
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
