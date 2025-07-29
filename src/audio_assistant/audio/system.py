"""System audio capture using WASAPI loopback via PyAudioWPatch."""

import logging
import queue
import threading
import time
from typing import Any, Dict, Optional

import pyaudiowpatch as pyaudio  # type: ignore

from .config import AudioConfig
from .level_analyzer import AudioLevelAnalyzer
from .block_manager import BlockManager
from .audio_block import AudioBlock

logger = logging.getLogger(__name__)


class SystemAudioCapture:
    """Capture system audio using WASAPI loopback.

    This class captures all audio playing through the system's default audio
    output device using Windows Audio Session API (WASAPI) loopback mode.

    Attributes:
        config: Audio configuration settings.
        audio: PyAudioWPatch instance for WASAPI access.
        stream: Active audio stream or None.
        capture_thread: Background thread for audio capture.
        audio_queue: Thread-safe queue for captured audio chunks.
        _is_capturing: Thread-safe flag for capture state.
        _stop_event: Thread event for graceful shutdown.
    """

    def __init__(self, config: AudioConfig) -> None:
        """Initialize system audio capture.

        Args:
            config: Audio configuration settings.

        Raises:
            ValueError: If configuration is invalid.
        """
        self.config = config
        self.config.validate()

        # Initialize PyAudioWPatch for WASAPI
        self.audio: Optional[pyaudio.PyAudio] = None
        self.stream: Optional[pyaudio.Stream] = None
        self.capture_thread: Optional[threading.Thread] = None

        # Thread-safe queues for audio data  
        self.audio_queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        self.ui_queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        
        # Block manager for organizing chunks into blocks
        self.block_manager = BlockManager(
            source="system",
            sample_rate=config.sample_rate,
            channels=config.channels,
            format_bits=config.format_bits,
            max_chunks_per_block=config.max_chunks_per_block,
            max_block_queue_size=config.max_block_queue_size
        )

        # Thread synchronization
        self._is_capturing = threading.Event()
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        # Device information
        self._loopback_device: Optional[Dict[str, Any]] = None

        logger.info("SystemAudioCapture initialized with config: %s", config)

    def _find_loopback_device(self) -> Optional[Dict[str, Any]]:
        """Find the default WASAPI loopback device using the proven approach.

        Returns:
            Device info dict or None if not found.
        """
        if not self.audio:
            self.audio = pyaudio.PyAudio()

        try:
            # Get WASAPI info (like in internet examples)
            try:
                wasapi_info = self.audio.get_host_api_info_by_type(pyaudio.paWASAPI)
            except OSError:
                logger.error("WASAPI is not available on the system")
                return None

            # Get default speakers (like transper.py)
            default_speakers = self.audio.get_device_info_by_index(
                wasapi_info["defaultOutputDevice"]
            )

            # Check if it's already a loopback device
            if not default_speakers.get("isLoopbackDevice", False):
                # Find the loopback device (exactly like transper.py)
                for loopback in self.audio.get_loopback_device_info_generator():
                    # Try to find loopback device with same name (and [Loopback suffix])
                    # This is the most adequate way at the moment
                    if default_speakers["name"] in loopback["name"]:
                        default_speakers = loopback
                        break
                else:
                    logger.error("Default loopback output device not found")
                    return None

            logger.info("Recording from: %s (%s)", 
                       default_speakers["name"], default_speakers["index"])
            return dict(default_speakers)

        except Exception as e:
            logger.error("Error finding loopback device: %s", e)

        return None

    def _get_pyaudio_format(self) -> int:
        """Get PyAudio format constant based on configured bit depth.

        Returns:
            PyAudio format constant.

        Raises:
            ValueError: If format_bits is not supported.
        """
        format_map = {
            8: pyaudio.paInt8,
            16: pyaudio.paInt16,
            24: pyaudio.paInt24,
            32: pyaudio.paInt32,
        }

        if self.config.format_bits not in format_map:
            raise ValueError(f"Unsupported format_bits: {self.config.format_bits}")

        return int(format_map[self.config.format_bits])

    def start_capture(self) -> None:
        """Start capturing system audio in background thread.

        Raises:
            RuntimeError: If already capturing or no loopback device found.
        """
        with self._lock:
            if self._is_capturing.is_set():
                raise RuntimeError("Already capturing audio")

            # Initialize PyAudio if needed
            if not self.audio:
                self.audio = pyaudio.PyAudio()

            # Find loopback device
            self._loopback_device = self._find_loopback_device()
            if not self._loopback_device:
                raise RuntimeError("No WASAPI loopback device found")

            # Clear any old data
            self._stop_event.clear()
            self.clear_queue()

            # Start capture thread
            self.capture_thread = threading.Thread(
                target=self._capture_loop, name="SystemAudioCapture", daemon=True
            )
            self.capture_thread.start()

            # Wait for capture to start
            if not self._is_capturing.wait(timeout=5.0):
                raise RuntimeError("Failed to start audio capture")

            logger.info("System audio capture started")

    def stop_capture(self) -> None:
        """Stop capturing system audio."""
        logger.info("Stop capture requested...")
        
        with self._lock:
            if not self._is_capturing.is_set():
                logger.warning("Not currently capturing")
                return

            logger.info("Signaling thread to stop...")
            # Signal thread to stop
            self._stop_event.set()

            logger.info("Waiting for thread to finish...")
            # Wait for thread to finish BEFORE closing stream
            if self.capture_thread and self.capture_thread.is_alive():
                self.capture_thread.join(timeout=2.0)
                if self.capture_thread.is_alive():
                    logger.warning("Capture thread still alive after 2s, continuing cleanup anyway")

            logger.info("Closing audio stream...")
            # Close stream after thread stops
            if self.stream:
                try:
                    self.stream.stop_stream()
                    self.stream.close()
                except Exception as e:
                    logger.error("Error closing stream: %s", e)
                finally:
                    self.stream = None

            self._is_capturing.clear()
            logger.info("System audio capture stopped")

    def _capture_loop(self) -> None:
        """Background thread loop for audio capture."""
        retry_count = 0

        while not self._stop_event.is_set():
            try:
                # Open audio stream
                self._open_stream()
                self._is_capturing.set()
                retry_count = 0

                # Capture audio chunks
                while not self._stop_event.is_set():
                    try:
                        # Read audio data with timeout handling for WASAPI loopback
                        if self.stream is None:
                            raise RuntimeError("Stream is not open")
                        
                        # WASAPI loopback blocks when no audio is playing
                        audio_data = self._read_with_timeout(
                            timeout_seconds=0.5  # 500ms timeout
                        )
                        
                        # Skip if no real audio is available
                        if audio_data is None:
                            time.sleep(0.01)  # Small delay to prevent busy waiting
                            continue

                        # Put real audio in UI visualization queue
                        try:
                            self.ui_queue.put_nowait(audio_data)
                        except queue.Full:
                            # Remove oldest item and add new one
                            try:
                                self.ui_queue.get_nowait()
                                self.ui_queue.put_nowait(audio_data)
                            except queue.Empty:
                                pass

                        # Process chunk through BlockManager for block-based transcription
                        try:
                            # Calculate normalized RMS level (0.0 to 1.0)
                            raw_rms = AudioLevelAnalyzer.calculate_rms_level(
                                audio_data, 
                                self.config.format_bits, 
                                self.config.channels
                            )
                            normalized_level = AudioLevelAnalyzer.normalize_level(
                                raw_rms, 
                                self.config.format_bits
                            )
                            
                            # Process chunks based on audio level threshold
                            if normalized_level >= self.config.audio_level_threshold:
                                # Add chunk to transcription queue (accumulate chunks)
                                try:
                                    self.audio_queue.put_nowait(audio_data)
                                except queue.Full:
                                    # Remove oldest item and add new one
                                    try:
                                        self.audio_queue.get_nowait()
                                        self.audio_queue.put_nowait(audio_data)
                                    except queue.Empty:
                                        pass
                            else:
                                # Low-level chunk - create block from accumulated chunks and empty queue
                                if not self.audio_queue.empty():
                                    # Collect all chunks from the queue
                                    accumulated_chunks = []
                                    try:
                                        while True:
                                            chunk = self.audio_queue.get_nowait()
                                            accumulated_chunks.append(chunk)
                                    except queue.Empty:
                                        pass
                                    
                                    # Create block from accumulated chunks
                                    if accumulated_chunks:
                                        completed_block = self.block_manager.create_block_from_chunks(accumulated_chunks)
                                        logger.info(f"System audio block created from {len(accumulated_chunks)} chunks: {completed_block}")
                                    
                                    logger.debug(f"Chunk queue emptied: {len(accumulated_chunks)} chunks consumed")
                                
                        except Exception as level_error:
                            # If level calculation fails, add chunk anyway (assume high level)
                            logger.warning(f"Audio level calculation failed: {level_error}, adding chunk anyway")
                            try:
                                self.audio_queue.put_nowait(audio_data)
                            except queue.Full:
                                try:
                                    self.audio_queue.get_nowait()
                                    self.audio_queue.put_nowait(audio_data)
                                except queue.Empty:
                                    pass

                    except Exception as e:
                        if self._stop_event.is_set():
                            break
                        logger.error("Error reading audio stream: %s", e)
                        raise

            except Exception as e:
                logger.error("Error in capture loop: %s", e)
                self._is_capturing.clear()

                # Close stream on error
                if self.stream:
                    try:
                        self.stream.close()
                    except Exception:
                        pass
                    self.stream = None

                # Retry logic
                if retry_count < self.config.max_retry_attempts:
                    retry_count += 1
                    logger.info(
                        "Retrying capture (attempt %d/%d)",
                        retry_count,
                        self.config.max_retry_attempts,
                    )
                    time.sleep(self.config.retry_delay)
                else:
                    logger.error("Max retry attempts reached - stopping capture")
                    break

        self._is_capturing.clear()
        logger.info("Capture loop ended")

    def _read_with_timeout(self, timeout_seconds: float = 0.5) -> Optional[bytes]:
        """Read audio data with timeout handling for WASAPI loopback.
        
        WASAPI loopback devices block when no audio is playing. This method
        tries multiple times to get data before returning None.
        
        Args:
            timeout_seconds: Maximum time to wait for audio data.
            
        Returns:
            Audio data bytes or None if no real audio is available.
        """
        if self.stream is None:
            raise RuntimeError("Stream is not open")
        
        try:
            # Try multiple times to get data (WASAPI can be inconsistent)
            for _ in range(3):  # Try 3 times
                available_frames = self.stream.get_read_available()
                
                if available_frames >= self.config.chunk_size:
                    # Data is available - read it
                    data = self.stream.read(
                        self.config.chunk_size, 
                        exception_on_overflow=False
                    )
                    # Check if it's actual audio data (not all zeros)
                    if not all(byte == 0 for byte in data[:100]):  # Check first 100 bytes
                        return data
                
                # Brief pause before retry
                time.sleep(0.01)  # 10ms
            
            # No real data found - return None
            return None
                
        except Exception as e:
            logger.warning(f"Error reading audio data: {e}")
            return None
    

    def _open_stream(self) -> None:
        """Open the audio stream with current device."""
        if not self._loopback_device:
            raise RuntimeError("No loopback device configured")

        # Use device's native settings for best compatibility
        channels = self._loopback_device["maxInputChannels"]
        sample_rate = int(self._loopback_device["defaultSampleRate"])

        logger.info(
            "Opening stream: %d channels, %dHz sample rate", channels, sample_rate
        )

        if self.audio is None:
            raise RuntimeError("PyAudio not initialized")
        self.stream = self.audio.open(
            format=self._get_pyaudio_format(),
            channels=channels,
            rate=sample_rate,
            input=True,
            input_device_index=self._loopback_device["index"],
            frames_per_buffer=self.config.chunk_size,
            stream_callback=None,  # Using blocking mode
        )

        logger.info("Audio stream opened successfully")

    def get_audio_queue(self) -> queue.Queue:
        """Get the audio queue for transcription processing.

        Returns:
            Thread-safe queue containing audio chunks.
        """
        return self.audio_queue
    
    def get_ui_queue(self) -> queue.Queue:
        """Get the audio queue for UI visualization.

        Returns:
            Thread-safe queue containing audio chunks.
        """
        return self.ui_queue
    
    def get_block_queue(self) -> queue.Queue:
        """Get the block queue for transcription processing.

        Returns:
            Thread-safe queue containing AudioBlock objects.
        """
        return self.block_manager.get_block_queue()

    def is_capturing(self) -> bool:
        """Check if currently capturing audio.

        Returns:
            True if actively capturing, False otherwise.
        """
        return self._is_capturing.is_set()

    def clear_queue(self) -> int:
        """Clear all pending audio chunks from both queues and block manager.

        Returns:
            Number of chunks cleared.
        """
        count = 0
        # Clear transcription queue
        try:
            while True:
                self.audio_queue.get_nowait()
                count += 1
        except queue.Empty:
            pass
        
        # Clear UI queue
        try:
            while True:
                self.ui_queue.get_nowait()
                count += 1
        except queue.Empty:
            pass
        
        # Clear block queue and force complete any current block
        block_count = self.block_manager.clear_queue()
        final_block = self.block_manager.force_complete_block("queue_clear")
        
        if count > 0 or block_count > 0:
            logger.debug("Cleared %d audio chunks and %d blocks from queues", count, block_count)

        return count

    def refresh_devices(self) -> None:
        """Refresh audio device list and update loopback device.

        This can be called when system audio devices change.
        """
        was_capturing = self.is_capturing()

        if was_capturing:
            self.stop_capture()

        # Find new loopback device
        self._loopback_device = self._find_loopback_device()

        if was_capturing and self._loopback_device:
            try:
                self.start_capture()
            except Exception as e:
                logger.error("Failed to restart capture after device refresh: %s", e)

    def __enter__(self) -> "SystemAudioCapture":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        """Context manager exit - ensure capture is stopped."""
        self.stop_capture()
        if self.audio:
            self.audio.terminate()
            self.audio = None
