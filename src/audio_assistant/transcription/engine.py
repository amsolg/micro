"""Real-time audio transcription engine using faster-whisper."""

import logging
import queue
import threading
import time
import numpy as np
from dataclasses import dataclass
from typing import Optional, Generator, Union, List, Callable
import struct
import librosa

from faster_whisper import WhisperModel
from faster_whisper.transcribe import Segment

from .config import TranscriptionConfig, DualTranscriptionConfig
from ..audio.config import AudioConfig
from ..audio.microphone import MicrophoneCapture
from ..audio.system import SystemAudioCapture
from ..audio.audio_block import AudioBlock

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionSegment:
    """A segment of transcribed audio with metadata.
    
    This class represents a single transcription result from the speech-to-text
    engine, including the text, confidence scores, timing information, and
    source audio information.
    """
    
    text: str  # Transcribed text content
    confidence: float  # Average confidence score (0.0-1.0)
    source: str  # Audio source: "microphone" or "system" 
    timestamp: float  # Unix timestamp when transcription was created
    start_time: float  # Start time within audio chunk (seconds)
    end_time: float  # End time within audio chunk (seconds)
    duration_ms: int  # Duration of audio segment in milliseconds
    language: Optional[str] = None  # Detected language (if available)
    
    def __post_init__(self) -> None:
        """Validate segment data after initialization."""
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence must be 0.0-1.0, got {self.confidence}")
        if self.duration_ms < 0:
            raise ValueError(f"Duration must be >= 0, got {self.duration_ms}")
        if self.end_time < self.start_time:
            raise ValueError(f"End time ({self.end_time}) must be >= start time ({self.start_time})")
        if self.source not in ("microphone", "system"):
            raise ValueError(f"Source must be 'microphone' or 'system', got '{self.source}'")
    
    @property
    def words_per_second(self) -> float:
        """Calculate words per second for this segment.
        
        Returns:
            Words per second, or 0.0 if duration is too short.
        """
        if self.duration_ms < 100:  # Less than 100ms
            return 0.0
        
        word_count = len(self.text.split())
        duration_seconds = self.duration_ms / 1000.0
        return word_count / duration_seconds
    
    def to_dict(self) -> dict:
        """Convert segment to dictionary for JSON serialization.
        
        Returns:
            Dictionary representation of the segment.
        """
        return {
            "text": self.text,
            "confidence": self.confidence,
            "source": self.source,
            "timestamp": self.timestamp,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "language": self.language,
            "words_per_second": self.words_per_second,
        }


class TranscriptionEngine:
    """Real-time audio transcription using faster-whisper.
    
    This engine processes audio data from microphone and system audio sources
    in real-time, providing low-latency speech-to-text transcription with
    confidence scoring and error handling.
    """
    
    def __init__(self, config: TranscriptionConfig) -> None:
        """Initialize the transcription engine.
        
        Args:
            config: Transcription configuration settings.
            
        Raises:
            RuntimeError: If model initialization fails.
        """
        self.config = config
        self.config.validate()
        
        # Model and processing state
        self._model: Optional[WhisperModel] = None
        self._is_processing = False
        self._stop_event = threading.Event()
        
        # Audio sources
        self._mic_capture: Optional[MicrophoneCapture] = None
        self._system_capture: Optional[SystemAudioCapture] = None
        
        # Processing threads
        self._mic_thread: Optional[threading.Thread] = None
        self._system_thread: Optional[threading.Thread] = None
        
        # Advanced VAD for better speech detection
        self._vad_model = None
        
        # Result queues
        self._result_queue: queue.Queue = queue.Queue()
        self._mic_callback: Optional[Callable[[TranscriptionSegment], None]] = None
        self._system_callback: Optional[Callable[[TranscriptionSegment], None]] = None
        
        # Statistics
        self._stats = {
            "mic_chunks_processed": 0,
            "system_chunks_processed": 0,
            "total_transcription_time": 0.0,
            "model_load_time": 0.0,
            "start_time": None,
        }
        
        logger.info(f"TranscriptionEngine initialized with config: {config.to_dict()}")
    
    def initialize_model(self) -> None:
        """Initialize the faster-whisper model.
        
        This method loads the model and should be called before starting
        transcription processing. Model loading can take several seconds
        on first run.
        
        Raises:
            RuntimeError: If model loading fails.
        """
        if self._model is not None:
            logger.debug("Model already initialized")
            return
        
        logger.info(f"Loading faster-whisper model: {self.config.model_size}")
        start_time = time.time()
        
        try:
            # Auto-detect device and compute type like internet examples
            import torch
            
            if self.config.device == "auto":
                device = "cuda" if torch.cuda.is_available() else "cpu"
            else:
                device = self.config.device
                
            if self.config.compute_type == "auto":
                compute_type = "float16" if device == "cuda" else "int8"
            else:
                compute_type = self.config.compute_type
                
            logger.info(f"Using device: {device}, compute_type: {compute_type}")
            
            # Initialize model with fallback compute types
            compute_types_to_try = [compute_type]
            
            # Add fallback compute types if the primary one fails
            if compute_type == "float16":
                compute_types_to_try.extend(["int8", "float32"])
            elif compute_type == "int8":
                compute_types_to_try.append("float32")
            
            model_error = None
            for compute_type in compute_types_to_try:
                try:
                    logger.info(f"Attempting to load model with compute_type: {compute_type}")
                    self._model = WhisperModel(
                        self.config.model_size,
                        device=device,
                        compute_type=compute_type,
                        download_root=self.config.download_root,
                        local_files_only=self.config.local_files_only,
                    )
                    logger.info(f"Model loaded successfully with compute_type: {compute_type}")
                    break
                except Exception as e:
                    model_error = e
                    logger.warning(f"Failed to load model with compute_type {compute_type}: {e}")
                    continue
            
            if self._model is None:
                raise RuntimeError(f"Failed to load model with any compute type. Last error: {model_error}")
            
            load_time = time.time() - start_time
            self._stats["model_load_time"] = load_time
            
            logger.info(f"Model loaded successfully in {load_time:.2f}s")
            logger.info(f"Estimated memory usage: {self.config.estimated_memory_mb}MB")
            
        except Exception as e:
            raise RuntimeError(f"Failed to load transcription model: {e}") from e
    
    def _initialize_vad(self) -> None:
        """Initialize advanced VAD system."""
        try:
            # Try to load Silero VAD
            import torch
            model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                force_reload=False,
                onnx=False
            )
            self._vad_model = model
            self._vad_model.eval()
            logger.info("Advanced Silero VAD loaded successfully")
        except Exception as e:
            logger.warning(f"Failed to load Silero VAD: {e}. Using basic energy VAD.")
            self._vad_model = None
    
    def set_audio_sources(
        self, 
        mic_capture: Optional[MicrophoneCapture] = None,
        system_capture: Optional[SystemAudioCapture] = None
    ) -> None:
        """Set audio sources for transcription.
        
        Args:
            mic_capture: Microphone capture instance (optional).
            system_capture: System audio capture instance (optional).
        """
        self._mic_capture = mic_capture
        self._system_capture = system_capture
        
        sources = []
        if mic_capture:
            sources.append("microphone")
        if system_capture:
            sources.append("system")
        
        logger.info(f"Audio sources configured: {', '.join(sources) if sources else 'none'}")
    
    def set_callbacks(
        self,
        mic_callback: Optional[Callable[[TranscriptionSegment], None]] = None,
        system_callback: Optional[Callable[[TranscriptionSegment], None]] = None
    ) -> None:
        """Set callbacks for real-time transcription results.
        
        Args:
            mic_callback: Callback for microphone transcription results.
            system_callback: Callback for system audio transcription results.
        """
        self._mic_callback = mic_callback
        self._system_callback = system_callback
        logger.debug(f"Callbacks configured: mic={mic_callback is not None}, system={system_callback is not None}")
    
    def start_processing(self) -> None:
        """Start real-time transcription processing.
        
        This method starts background threads to process audio from the
        configured sources. The initialize_model() method must be called
        first.
        
        Raises:
            RuntimeError: If model is not initialized or processing is already active.
        """
        if self._model is None:
            raise RuntimeError("Model not initialized. Call initialize_model() first.")
        
        if self._is_processing:
            logger.warning("Transcription processing is already active")
            return
        
        logger.info("Starting transcription processing...")
        
        # Reset stop event and statistics
        self._stop_event.clear()
        self._stats["start_time"] = time.time()
        self._stats["mic_chunks_processed"] = 0
        self._stats["system_chunks_processed"] = 0
        self._stats["total_transcription_time"] = 0.0
        
        # Initialize advanced VAD
        self._initialize_vad()
        
        # Start processing threads
        if self._mic_capture:
            self._mic_thread = threading.Thread(
                target=self._process_microphone_audio,
                name="MicrophoneTranscription",
                daemon=True
            )
            self._mic_thread.start()
            logger.debug("Microphone transcription thread started")
        
        if self._system_capture:
            self._system_thread = threading.Thread(
                target=self._process_system_audio,
                name="SystemAudioTranscription", 
                daemon=True
            )
            self._system_thread.start()
            logger.debug("System audio transcription thread started")
        
        self._is_processing = True
        logger.info("Transcription processing started successfully")
    
    def stop_processing(self) -> None:
        """Stop transcription processing and cleanup threads."""
        if not self._is_processing:
            logger.debug("Transcription processing is not active")
            return
        
        logger.info("Stopping transcription processing...")
        
        # Signal threads to stop
        self._stop_event.set()
        
        # Wait for threads to finish
        if self._mic_thread and self._mic_thread.is_alive():
            self._mic_thread.join(timeout=5.0)
            if self._mic_thread.is_alive():
                logger.warning("Microphone transcription thread did not stop within timeout")
        
        if self._system_thread and self._system_thread.is_alive():
            self._system_thread.join(timeout=5.0)
            if self._system_thread.is_alive():
                logger.warning("System audio transcription thread did not stop within timeout")
        
        self._is_processing = False
        
        # Log final statistics
        if self._stats["start_time"]:
            total_time = time.time() - self._stats["start_time"]
            logger.info(
                f"Transcription stopped. Processed {self._stats['mic_chunks_processed']} mic chunks "
                f"and {self._stats['system_chunks_processed']} system chunks in {total_time:.2f}s"
            )
    
    def get_transcription_results(self) -> queue.Queue:
        """Get the queue containing transcription results.
        
        Returns:
            Queue containing TranscriptionSegment objects.
        """
        return self._result_queue
    
    def is_processing(self) -> bool:
        """Check if transcription processing is active.
        
        Returns:
            True if processing is active, False otherwise.
        """
        return self._is_processing
    
    def get_statistics(self) -> dict:
        """Get transcription processing statistics.
        
        Returns:
            Dictionary containing processing statistics.
        """
        stats = self._stats.copy()
        if stats["start_time"]:
            stats["uptime_seconds"] = time.time() - stats["start_time"]
        
        # Add VAD information
        stats["vad_enabled"] = self._vad_model is not None
        
        return stats
    
    def _process_microphone_audio(self) -> None:
        """Process audio blocks from microphone."""
        logger.info("Starting microphone audio block processing")
        
        if not self._mic_capture:
            logger.error("No microphone capture configured")
            return
        
        block_queue = self._mic_capture.get_block_queue()
        
        while not self._stop_event.is_set():
            try:
                # Get audio block with timeout
                try:
                    audio_block = block_queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                
                logger.info(f"Processing microphone block: {audio_block}")
                
                # Process the complete block
                self._transcribe_audio_block(audio_block, "microphone")
                self._stats["mic_chunks_processed"] += 1
                
            except Exception as e:
                logger.error(f"Error processing microphone block: {e}")
                # Continue processing other blocks
        
        logger.info("Microphone audio block processing ended")
    
    def _process_system_audio(self) -> None:
        """Process audio blocks from system capture."""
        logger.info("Starting system audio block processing")
        
        if not self._system_capture:
            logger.error("No system capture configured")
            return
        
        block_queue = self._system_capture.get_block_queue()
        
        while not self._stop_event.is_set():
            try:
                # Get audio block with timeout
                try:
                    audio_block = block_queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                
                logger.info(f"Processing system audio block: {audio_block}")
                
                # Process the complete block
                self._transcribe_audio_block(audio_block, "system")
                self._stats["system_chunks_processed"] += 1
                
            except Exception as e:
                logger.error(f"Error processing system audio block: {e}")
                # Continue processing other blocks
        
        logger.info("System audio block processing ended")
    
    def _transcribe_audio_block(self, audio_block: AudioBlock, source: str) -> None:
        """Transcribe a complete AudioBlock.
        
        Args:
            audio_block: AudioBlock containing continuous audio chunks.
            source: Audio source ("microphone" or "system").
        """
        logger.info(f"Transcribing {source} block: {audio_block}")
        
        try:
            # Convert block to single audio buffer
            audio_bytes = audio_block.to_audio_bytes()
            
            if len(audio_bytes) == 0:
                logger.warning(f"Empty audio block from {source}, skipping")
                return
            
            # Preprocess the complete block
            audio_array = self._preprocess_audio_chunk(
                audio_bytes,
                channels=audio_block.channels,
                bit_depth=audio_block.format_bits,
                source_sample_rate=audio_block.sample_rate
            )
            
            # Use advanced VAD to check if block contains speech
            if self._contains_speech(audio_array):
                logger.info(f"Speech detected in {source} block: {len(audio_array)} samples")
                
                # Transcribe the preprocessed audio with block timestamp
                self._transcribe_preprocessed_audio_with_timestamp(
                    audio_array, 
                    source, 
                    audio_block.timestamp  # Use block creation timestamp
                )
            else:
                logger.debug(f"No speech detected in {source} block, skipping transcription")
                
        except Exception as e:
            logger.error(f"Error transcribing {source} block {audio_block.block_id}: {e}")
    
    def _transcribe_preprocessed_audio_with_timestamp(
        self,
        audio_array: np.ndarray,
        source: str,
        block_timestamp: float
    ) -> None:
        """Transcribe preprocessed audio array with custom timestamp.
        
        Args:
            audio_array: Preprocessed audio (16kHz, mono, float32, [-1,1]).
            source: Audio source ("microphone" or "system").
            block_timestamp: Custom timestamp from block creation.
        """
        min_length_samples = int(16000 * self.config.min_audio_length_ms / 1000)
        
        if len(audio_array) < min_length_samples:
            logger.debug(f"Skipping short audio from {source}: {len(audio_array)} samples")
            return
        
        start_time = time.time()
        
        try:
            # Check for silence (but let Whisper/VAD make the final decision)
            max_amplitude = np.max(np.abs(audio_array))
            if max_amplitude == 0.0:
                logger.debug(f"Skipping silent audio from {source}")
                return
            
            logger.info(f"Transcribing {source}: {len(audio_array)} samples, max_amp={max_amplitude:.3f}")
            
            # Use faster-whisper with built-in VAD disabled (we did our own advanced VAD)
            segments, info = self._model.transcribe(
                audio_array,
                beam_size=self.config.beam_size,
                language=None,  # Auto-detect
                condition_on_previous_text=True,  # Enable context for better accuracy
                vad_filter=False,  # Disable built-in VAD - we already filtered with advanced VAD
                word_timestamps=False,  # Disable for speed
                initial_prompt=None
            )
            
            # Process results
            segments_list = list(segments)
            logger.info(f"Whisper returned {len(segments_list)} segments from {source}")
            
            for i, segment in enumerate(segments_list):
                if segment.text.strip():  # Only process non-empty segments
                    # Convert log probability to confidence
                    avg_logprob = getattr(segment, 'avg_logprob', -1.0)
                    confidence = max(0.0, min(1.0, (avg_logprob + 3.0) / 3.0))
                    
                    # Calculate the actual timestamp for this segment
                    # segment.start is the offset in seconds from the beginning of the audio block
                    segment_timestamp = block_timestamp + segment.start
                    
                    transcription_segment = TranscriptionSegment(
                        text=segment.text.strip(),
                        confidence=confidence,
                        source=source,
                        timestamp=segment_timestamp,  # Use calculated segment timestamp
                        start_time=segment.start,
                        end_time=segment.end,
                        duration_ms=int((segment.end - segment.start) * 1000),
                        language=info.language if hasattr(info, 'language') else None,
                    )
                    
                    # Add to result queue
                    try:
                        self._result_queue.put_nowait(transcription_segment)
                    except queue.Full:
                        logger.warning(f"Result queue full, dropping {source} segment")
                    
                    # Call callback
                    callback = self._system_callback if source == "system" else self._mic_callback
                    if callback:
                        try:
                            callback(transcription_segment)
                        except Exception as e:
                            logger.error(f"Error in {source} callback: {e}")
                    
                    transcription_time = time.time() - start_time
                    self._stats["total_transcription_time"] += transcription_time
                    
                    logger.info(
                        f"✓ {source}: '{transcription_segment.text}' "
                        f"(conf={confidence:.2f}, {transcription_time:.2f}s, seg_ts={segment_timestamp:.3f})"
                    )
        
        except Exception as e:
            logger.error(f"Error transcribing {source} audio: {e}")
    
    def _transcribe_audio_chunk(
        self, 
        audio_data: bytes, 
        source: str,
        sample_rate: int,
        channels: int,
        bit_depth: int
    ) -> None:
        """Transcribe a chunk of audio data.
        
        Args:
            audio_data: Raw audio data as bytes.
            source: Audio source ("microphone" or "system").
            sample_rate: Audio sample rate in Hz.
            channels: Number of audio channels.
            bit_depth: Bit depth (8, 16, 24, or 32).
        """
        min_length = self.config.min_audio_length_ms * sample_rate * channels * (bit_depth // 8) // 1000
        logger.info(f"Transcribing {source} audio: {len(audio_data)} bytes (min: {min_length} bytes)")
        
        if len(audio_data) < min_length:
            logger.info(f"Skipping short audio chunk from {source}: {len(audio_data)} bytes < {min_length}")
            return
        
        start_time = time.time()
        
        try:
            # Convert audio data to numpy array
            audio_array = self._convert_audio_to_array(audio_data, channels, bit_depth)
            
            # Simple silence check - let Whisper's VAD handle the rest
            max_amplitude = np.max(np.abs(audio_array))
            
            # Only skip truly silent audio (all zeros)
            if max_amplitude == 0.0:
                return
            
            logger.info(f"Transcribing {source} audio: {max_amplitude:.3f} amplitude")
            
            # Transcribe like internet examples - simpler parameters
            segments, info = self._model.transcribe(
                audio_array,
                beam_size=self.config.beam_size,
                language=None,  # Auto-detect language like examples
                condition_on_previous_text=False,  # Like examples
                vad_filter=self.config.vad_filter,
                vad_parameters=dict(
                    threshold=self.config.vad_threshold,
                    min_silence_duration_ms=self.config.min_silence_duration_ms,
                    speech_pad_ms=400  # Like examples
                )
            )
            
            # Process transcription segments
            segments_list = list(segments)
            logger.info(f"Got {len(segments_list)} transcription segments from {source}")
            
            for i, segment in enumerate(segments_list):
                logger.info(f"Processing segment {i+1}/{len(segments_list)}: '{segment.text.strip()}'")
                if segment.text.strip():  # Only process non-empty segments
                    # Convert log probability to confidence (0.0-1.0)
                    avg_logprob = getattr(segment, 'avg_logprob', -1.0)
                    # Clamp log prob to reasonable range and convert to confidence
                    # Log probs are typically negative, more negative = lower confidence
                    confidence = max(0.0, min(1.0, (avg_logprob + 3.0) / 3.0))  # Map [-3,0] to [0,1]
                    
                    transcription_segment = TranscriptionSegment(
                        text=segment.text.strip(),
                        confidence=confidence,
                        source=source,
                        timestamp=time.time(),
                        start_time=segment.start,
                        end_time=segment.end,
                        duration_ms=int((segment.end - segment.start) * 1000),
                        language=info.language if hasattr(info, 'language') else None,
                    )
                    
                    logger.info(f"Created transcription segment: '{transcription_segment.text}' from {source}")
                    
                    # Add to result queue
                    try:
                        self._result_queue.put_nowait(transcription_segment)
                        logger.debug(f"Added segment to result queue")
                    except queue.Full:
                        logger.warning(f"Transcription result queue full, dropping {source} segment")
                    
                    # Call appropriate callback
                    if source == "microphone" and self._mic_callback:
                        try:
                            logger.info(f"Calling microphone callback with: '{transcription_segment.text}'")
                            self._mic_callback(transcription_segment)
                        except Exception as e:
                            logger.error(f"Error in microphone callback: {e}")
                    elif source == "system" and self._system_callback:
                        try:
                            logger.info(f"Calling system callback with: '{transcription_segment.text}'")
                            self._system_callback(transcription_segment)
                        except Exception as e:
                            logger.error(f"Error in system callback: {e}")
                    
                    transcription_time = time.time() - start_time
                    self._stats["total_transcription_time"] += transcription_time
                    
                    logger.info(
                        f"Transcribed {source} audio: '{transcription_segment.text}' "
                        f"(conf={transcription_segment.confidence:.2f}, {transcription_time:.2f}s)"
                    )
                else:
                    logger.info(f"Skipping empty segment {i+1}: '{segment.text}'")
        
        except Exception as e:
            logger.error(f"Error transcribing {source} audio: {e}")
    
    def _preprocess_audio_chunk(
        self, 
        audio_data: bytes, 
        channels: int, 
        bit_depth: int,
        source_sample_rate: int
    ) -> np.ndarray:
        """Preprocess raw audio bytes to 16kHz mono float32 format.
        
        This method implements the critical preprocessing steps recommended by Gemini:
        1. Convert bytes to numpy array
        2. Normalize to [-1, 1] range  
        3. Convert stereo to mono if needed
        4. Resample to 16kHz (required by Whisper and optimal for VAD)
        
        Args:
            audio_data: Raw audio data as bytes.
            channels: Number of audio channels.
            bit_depth: Bit depth (8, 16, 24, or 32).
            source_sample_rate: Original sample rate.
            
        Returns:
            Preprocessed audio as numpy array (16kHz, mono, float32, [-1,1]).
        """
        # Convert bytes to numpy array
        audio_array = self._convert_audio_to_array(audio_data, channels, bit_depth)
        
        # Resample to 16kHz if needed (critical for Whisper and VAD)
        if source_sample_rate != 16000:
            audio_array = librosa.resample(
                audio_array,
                orig_sr=source_sample_rate,
                target_sr=16000
            )
        
        return audio_array
    
    def _transcribe_preprocessed_audio(
        self,
        audio_array: np.ndarray,
        source: str
    ) -> None:
        """Transcribe preprocessed audio array.
        
        Args:
            audio_array: Preprocessed audio (16kHz, mono, float32, [-1,1]).
            source: Audio source ("microphone" or "system").
        """
        min_length_samples = int(16000 * self.config.min_audio_length_ms / 1000)
        
        if len(audio_array) < min_length_samples:
            logger.debug(f"Skipping short audio from {source}: {len(audio_array)} samples")
            return
        
        start_time = time.time()
        
        try:
            # Check for silence (but let Whisper/VAD make the final decision)
            max_amplitude = np.max(np.abs(audio_array))
            if max_amplitude == 0.0:
                logger.debug(f"Skipping silent audio from {source}")
                return
            
            logger.info(f"Transcribing {source}: {len(audio_array)} samples, max_amp={max_amplitude:.3f}")
            
            # Use faster-whisper with built-in VAD disabled (we did our own advanced VAD)
            segments, info = self._model.transcribe(
                audio_array,
                beam_size=self.config.beam_size,
                language=None,  # Auto-detect
                condition_on_previous_text=True,  # Enable context for better accuracy
                vad_filter=False,  # Disable built-in VAD - we already filtered with advanced VAD
                word_timestamps=False,  # Disable for speed
                initial_prompt=None
            )
            
            # Process results
            segments_list = list(segments)
            logger.info(f"Whisper returned {len(segments_list)} segments from {source}")
            
            for i, segment in enumerate(segments_list):
                if segment.text.strip():  # Only process non-empty segments
                    # Convert log probability to confidence
                    avg_logprob = getattr(segment, 'avg_logprob', -1.0)
                    confidence = max(0.0, min(1.0, (avg_logprob + 3.0) / 3.0))
                    
                    transcription_segment = TranscriptionSegment(
                        text=segment.text.strip(),
                        confidence=confidence,
                        source=source,
                        timestamp=time.time(),
                        start_time=segment.start,
                        end_time=segment.end,
                        duration_ms=int((segment.end - segment.start) * 1000),
                        language=info.language if hasattr(info, 'language') else None,
                    )
                    
                    # Add to result queue
                    try:
                        self._result_queue.put_nowait(transcription_segment)
                    except queue.Full:
                        logger.warning(f"Result queue full, dropping {source} segment")
                    
                    # Call callback
                    callback = self._system_callback if source == "system" else self._mic_callback
                    if callback:
                        try:
                            callback(transcription_segment)
                        except Exception as e:
                            logger.error(f"Error in {source} callback: {e}")
                    
                    transcription_time = time.time() - start_time
                    self._stats["total_transcription_time"] += transcription_time
                    
                    logger.info(
                        f"✓ {source}: '{transcription_segment.text}' "
                        f"(conf={confidence:.2f}, {transcription_time:.2f}s)"
                    )
        
        except Exception as e:
            logger.error(f"Error transcribing {source} audio: {e}")
    
    def _convert_audio_to_array(self, audio_data: bytes, channels: int, bit_depth: int) -> np.ndarray:
        """Convert raw audio bytes to numpy array.
        
        Args:
            audio_data: Raw audio data as bytes.
            channels: Number of audio channels.
            bit_depth: Bit depth (8, 16, 24, or 32).
            
        Returns:
            Numpy array containing audio samples.
            
        Raises:
            ValueError: If bit_depth is not supported.
        """
        # Determine numpy dtype based on bit depth
        if bit_depth == 8:
            dtype = np.uint8
            offset = 128  # Convert unsigned to signed
        elif bit_depth == 16:
            dtype = np.int16
            offset = 0
        elif bit_depth == 24:
            # 24-bit audio needs special handling
            # Convert to 32-bit and then normalize
            dtype = np.int32
            offset = 0
        elif bit_depth == 32:
            dtype = np.int32
            offset = 0
        else:
            raise ValueError(f"Unsupported bit depth: {bit_depth}")
        
        # Convert bytes to numpy array
        if bit_depth == 24:
            # Special handling for 24-bit audio
            # Each sample is 3 bytes, need to pad to 4 bytes
            sample_count = len(audio_data) // 3
            padded_data = bytearray()
            for i in range(sample_count):
                # Get 3 bytes and pad with 0 to make 4 bytes (little-endian)
                sample_bytes = audio_data[i*3:(i+1)*3]
                padded_data.extend(sample_bytes + b'\x00')
            audio_array = np.frombuffer(padded_data, dtype=np.int32)
        else:
            audio_array = np.frombuffer(audio_data, dtype=dtype)
        
        # Convert to signed if needed
        if bit_depth == 8:
            audio_array = audio_array.astype(np.int16) - offset
        
        # Convert to float32 and normalize to [-1, 1]
        if bit_depth == 8:
            audio_array = audio_array.astype(np.float32) / 128.0
        elif bit_depth == 16:
            audio_array = audio_array.astype(np.float32) / 32768.0
        elif bit_depth == 24:
            audio_array = audio_array.astype(np.float32) / 8388608.0  # 2^23
        elif bit_depth == 32:
            audio_array = audio_array.astype(np.float32) / 2147483648.0  # 2^31
        
        # Handle multi-channel audio by taking the mean
        if channels > 1:
            audio_array = audio_array.reshape(-1, channels)
            audio_array = np.mean(audio_array, axis=1)
        
        return audio_array
    
    def _contains_speech(self, audio_array: np.ndarray) -> bool:
        """Check if audio contains speech using advanced VAD.
        
        Args:
            audio_array: Preprocessed audio (16kHz, mono, float32, [-1,1]).
            
        Returns:
            True if speech is detected, False otherwise.
        """
        try:
            # Basic silence check first
            max_amplitude = np.max(np.abs(audio_array))
            if max_amplitude < 0.01:  # Very quiet audio
                return False
            
            # Use advanced Silero VAD if available
            if self._vad_model is not None:
                import torch
                
                # Silero VAD expects 512 samples (32ms) at 16kHz
                # Process audio in 512-sample windows and check for speech in any window
                window_size = 512
                step_size = 256  # 50% overlap
                speech_count = 0
                total_windows = 0
                
                for i in range(0, len(audio_array) - window_size + 1, step_size):
                    window = audio_array[i:i + window_size]
                    
                    # Convert to torch tensor
                    audio_tensor = torch.from_numpy(window)
                    
                    try:
                        # Get VAD confidence for this window
                        confidence = self._vad_model(audio_tensor, 16000).item()
                        
                        # Dynamic threshold based on audio characteristics
                        window_amplitude = np.max(np.abs(window))
                        if window_amplitude < 0.05:
                            threshold = 0.3  # Lower threshold for quiet audio
                        elif window_amplitude > 0.3:
                            threshold = 0.6  # Higher threshold for loud audio
                        else:
                            threshold = 0.5  # Standard threshold
                        
                        if confidence > threshold:
                            speech_count += 1
                        
                        total_windows += 1
                        
                    except Exception as window_error:
                        # Skip this window if there's an error
                        continue
                
                # Consider speech detected if at least 20% of windows contain speech
                if total_windows > 0:
                    speech_ratio = speech_count / total_windows
                    logger.debug(f"VAD analysis: {speech_count}/{total_windows} windows contain speech ({speech_ratio:.2f})")
                    return speech_ratio > 0.2
                else:
                    # Fall back to energy detection if no windows processed
                    rms = np.sqrt(np.mean(audio_array ** 2))
                    return rms > 0.02
            
            else:
                # Fallback to energy-based detection
                rms = np.sqrt(np.mean(audio_array ** 2))
                return rms > 0.02  # Basic energy threshold
                
        except Exception as e:
            logger.warning(f"Error in VAD processing: {e}")
            # Fallback to basic energy detection
            rms = np.sqrt(np.mean(audio_array ** 2))
            return rms > 0.02


class DualTranscriptionEngine:
    """Dual-model transcription engine for microphone and system audio.
    
    This engine manages two separate Whisper models with independent
    configuration for microphone and system audio transcription,
    allowing optimized settings for each audio source.
    """
    
    def __init__(self, config: DualTranscriptionConfig) -> None:
        """Initialize the dual transcription engine.
        
        Args:
            config: Dual transcription configuration settings.
            
        Raises:
            RuntimeError: If model initialization fails.
        """
        self.config = config
        self.config.validate()
        
        # Separate models for each source
        self._mic_model: Optional[WhisperModel] = None
        self._system_model: Optional[WhisperModel] = None
        self._is_processing = False
        self._stop_event = threading.Event()
        
        # Individual processing state
        self._mic_processing = False
        self._system_processing = False
        
        # Audio sources
        self._mic_capture: Optional[MicrophoneCapture] = None
        self._system_capture: Optional[SystemAudioCapture] = None
        
        # Processing threads
        self._mic_thread: Optional[threading.Thread] = None
        self._system_thread: Optional[threading.Thread] = None
        
        # Advanced VAD for better speech detection
        self._vad_model = None
        
        # Result queues
        self._result_queue: queue.Queue = queue.Queue()
        self._mic_callback: Optional[Callable[[TranscriptionSegment], None]] = None
        self._system_callback: Optional[Callable[[TranscriptionSegment], None]] = None
        
        # Statistics
        self._stats = {
            "mic_chunks_processed": 0,
            "system_chunks_processed": 0,
            "total_transcription_time": 0.0,
            "mic_model_load_time": 0.0,
            "system_model_load_time": 0.0,
            "start_time": None,
        }
        
        logger.info(f"DualTranscriptionEngine initialized with mic={config.mic_model_size}({config.mic_language}), "
                   f"system={config.system_model_size}({config.system_language})")
    
    def initialize_models(self) -> None:
        """Initialize both Whisper models.
        
        This method loads both microphone and system audio models
        and should be called before starting transcription processing.
        
        Raises:
            RuntimeError: If model loading fails.
        """
        logger.info("Loading dual transcription models...")
        
        # Initialize microphone model
        self._initialize_model("microphone")
        
        # Initialize system audio model  
        self._initialize_model("system")
        
        logger.info("Both transcription models loaded successfully")
    
    def _initialize_model(self, source: str) -> None:
        """Initialize a specific model for the given source.
        
        Args:
            source: Audio source ("microphone" or "system").
            
        Raises:
            RuntimeError: If model loading fails.
        """
        if source == "microphone":
            model_size = self.config.mic_model_size
            device = self.config.mic_device
            compute_type = self.config.mic_compute_type
            model_attr = "_mic_model"
            stat_key = "mic_model_load_time"
        elif source == "system":
            model_size = self.config.system_model_size
            device = self.config.system_device
            compute_type = self.config.system_compute_type
            model_attr = "_system_model"
            stat_key = "system_model_load_time"
        else:
            raise ValueError(f"Invalid source: {source}")
        
        if getattr(self, model_attr) is not None:
            logger.debug(f"{source} model already initialized")
            return
        
        logger.info(f"Loading {source} model: {model_size}")
        start_time = time.time()
        
        try:
            import torch
            
            if device == "auto":
                device = "cuda" if torch.cuda.is_available() else "cpu"
                
            if compute_type == "auto":
                compute_type = "float16" if device == "cuda" else "int8"
                
            logger.info(f"Using device: {device}, compute_type: {compute_type} for {source}")
            
            # Initialize model with fallback compute types
            compute_types_to_try = [compute_type]
            
            if compute_type == "float16":
                compute_types_to_try.extend(["int8", "float32"])
            elif compute_type == "int8":
                compute_types_to_try.append("float32")
            
            model_error = None
            for ct in compute_types_to_try:
                try:
                    logger.info(f"Attempting to load {source} model with compute_type: {ct}")
                    model = WhisperModel(
                        model_size,
                        device=device,
                        compute_type=ct,
                        download_root=self.config.download_root,
                        local_files_only=self.config.local_files_only,
                    )
                    setattr(self, model_attr, model)
                    logger.info(f"{source} model loaded successfully with compute_type: {ct}")
                    break
                except Exception as e:
                    model_error = e
                    logger.warning(f"Failed to load {source} model with compute_type {ct}: {e}")
                    continue
            
            if getattr(self, model_attr) is None:
                raise RuntimeError(f"Failed to load {source} model with any compute type. Last error: {model_error}")
            
            load_time = time.time() - start_time
            self._stats[stat_key] = load_time
            
            logger.info(f"{source} model loaded successfully in {load_time:.2f}s")
            
        except Exception as e:
            raise RuntimeError(f"Failed to load {source} transcription model: {e}") from e
    
    def set_audio_sources(
        self, 
        mic_capture: Optional[MicrophoneCapture] = None,
        system_capture: Optional[SystemAudioCapture] = None
    ) -> None:
        """Set audio sources for transcription.
        
        Args:
            mic_capture: Microphone capture instance (optional).
            system_capture: System audio capture instance (optional).
        """
        self._mic_capture = mic_capture
        self._system_capture = system_capture
        
        sources = []
        if mic_capture:
            sources.append("microphone")
        if system_capture:
            sources.append("system")
        
        logger.info(f"Audio sources configured: {', '.join(sources) if sources else 'none'}")
    
    def set_callbacks(
        self,
        mic_callback: Optional[Callable[[TranscriptionSegment], None]] = None,
        system_callback: Optional[Callable[[TranscriptionSegment], None]] = None
    ) -> None:
        """Set callbacks for real-time transcription results.
        
        Args:
            mic_callback: Callback for microphone transcription results.
            system_callback: Callback for system audio transcription results.
        """
        self._mic_callback = mic_callback
        self._system_callback = system_callback
        logger.debug(f"Callbacks configured: mic={mic_callback is not None}, system={system_callback is not None}")
    
    def start_processing(self) -> None:
        """Start real-time transcription processing.
        
        This method starts background threads to process audio from the
        configured sources. The initialize_models() method must be called first.
        
        Raises:
            RuntimeError: If models are not initialized or processing is already active.
        """
        if self._mic_model is None and self._system_model is None:
            raise RuntimeError("No models initialized. Call initialize_models() first.")
        
        if self._is_processing:
            logger.warning("Transcription processing is already active")
            return
        
        logger.info("Starting dual transcription processing...")
        
        # Reset stop event and statistics
        self._stop_event.clear()
        self._stats["start_time"] = time.time()
        self._stats["mic_chunks_processed"] = 0
        self._stats["system_chunks_processed"] = 0
        self._stats["total_transcription_time"] = 0.0
        
        # Initialize advanced VAD
        self._initialize_vad()
        
        # Start processing threads
        if self._mic_capture and self._mic_model:
            self._mic_thread = threading.Thread(
                target=self._process_microphone_audio,
                name="MicrophoneTranscription",
                daemon=True
            )
            self._mic_thread.start()
            logger.debug("Microphone transcription thread started")
        
        if self._system_capture and self._system_model:
            self._system_thread = threading.Thread(
                target=self._process_system_audio,
                name="SystemAudioTranscription", 
                daemon=True
            )
            self._system_thread.start()
            logger.debug("System audio transcription thread started")
        
        self._is_processing = True
        logger.info("Dual transcription processing started successfully")
    
    def start_mic_processing(self) -> None:
        """Start only microphone transcription processing.
        
        Raises:
            RuntimeError: If microphone model is not initialized.
        """
        if self._mic_model is None:
            raise RuntimeError("Microphone model not initialized. Call initialize_models() first.")
        
        if self._mic_processing:
            logger.warning("Microphone transcription processing is already active")
            return
        
        if not self._mic_capture:
            logger.warning("No microphone capture configured")
            return
        
        logger.info("Starting microphone transcription processing...")
        
        # Initialize VAD if not already done
        if self._vad_model is None:
            self._initialize_vad()
        
        # Start microphone processing thread
        self._mic_thread = threading.Thread(
            target=self._process_microphone_audio,
            name="MicrophoneTranscription",
            daemon=True
        )
        self._mic_thread.start()
        self._mic_processing = True
        
        # Update overall processing state
        self._is_processing = self._mic_processing or self._system_processing
        
        logger.info("Microphone transcription processing started")
    
    def start_system_processing(self) -> None:
        """Start only system audio transcription processing.
        
        Raises:
            RuntimeError: If system model is not initialized.
        """
        if self._system_model is None:
            raise RuntimeError("System model not initialized. Call initialize_models() first.")
        
        if self._system_processing:
            logger.warning("System transcription processing is already active")
            return
        
        if not self._system_capture:
            logger.warning("No system audio capture configured")
            return
        
        logger.info("Starting system audio transcription processing...")
        
        # Initialize VAD if not already done
        if self._vad_model is None:
            self._initialize_vad()
        
        # Start system processing thread
        self._system_thread = threading.Thread(
            target=self._process_system_audio,
            name="SystemAudioTranscription", 
            daemon=True
        )
        self._system_thread.start()
        self._system_processing = True
        
        # Update overall processing state
        self._is_processing = self._mic_processing or self._system_processing
        
        logger.info("System audio transcription processing started")
    
    def stop_mic_processing(self) -> None:
        """Stop only microphone transcription processing."""
        if not self._mic_processing:
            logger.debug("Microphone transcription processing is not active")
            return
        
        logger.info("Stopping microphone transcription processing...")
        
        # Signal thread to stop and wait
        if self._mic_thread and self._mic_thread.is_alive():
            # We can't stop individual threads cleanly without a separate stop event
            # For now, we'll set the main stop event if no other processing is active
            if not self._system_processing:
                self._stop_event.set()
            
            self._mic_thread.join(timeout=5.0)
            if self._mic_thread.is_alive():
                logger.warning("Microphone transcription thread did not stop within timeout")
        
        self._mic_processing = False
        
        # Update overall processing state
        self._is_processing = self._mic_processing or self._system_processing
        
        logger.info("Microphone transcription processing stopped")
    
    def stop_system_processing(self) -> None:
        """Stop only system audio transcription processing."""
        if not self._system_processing:
            logger.debug("System transcription processing is not active")
            return
        
        logger.info("Stopping system audio transcription processing...")
        
        # Signal thread to stop and wait
        if self._system_thread and self._system_thread.is_alive():
            # We can't stop individual threads cleanly without a separate stop event
            # For now, we'll set the main stop event if no other processing is active
            if not self._mic_processing:
                self._stop_event.set()
            
            self._system_thread.join(timeout=5.0)
            if self._system_thread.is_alive():
                logger.warning("System transcription thread did not stop within timeout")
        
        self._system_processing = False
        
        # Update overall processing state
        self._is_processing = self._mic_processing or self._system_processing
        
        logger.info("System audio transcription processing stopped")
    
    def stop_processing(self) -> None:
        """Stop transcription processing and cleanup threads."""
        if not self._is_processing:
            logger.debug("Transcription processing is not active")
            return
        
        logger.info("Stopping dual transcription processing...")
        
        # Signal threads to stop
        self._stop_event.set()
        
        # Wait for threads to finish
        if self._mic_thread and self._mic_thread.is_alive():
            self._mic_thread.join(timeout=5.0)
            if self._mic_thread.is_alive():
                logger.warning("Microphone transcription thread did not stop within timeout")
        
        if self._system_thread and self._system_thread.is_alive():
            self._system_thread.join(timeout=5.0)
            if self._system_thread.is_alive():
                logger.warning("System audio transcription thread did not stop within timeout")
        
        self._is_processing = False
        
        # Log final statistics
        if self._stats["start_time"]:
            total_time = time.time() - self._stats["start_time"]
            logger.info(
                f"Dual transcription stopped. Processed {self._stats['mic_chunks_processed']} mic chunks "
                f"and {self._stats['system_chunks_processed']} system chunks in {total_time:.2f}s"
            )
    
    def _initialize_vad(self) -> None:
        """Initialize advanced VAD system."""
        try:
            # Try to load Silero VAD
            import torch
            model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                force_reload=False,
                onnx=False
            )
            self._vad_model = model
            self._vad_model.eval()
            logger.info("Advanced Silero VAD loaded successfully")
        except Exception as e:
            logger.warning(f"Failed to load Silero VAD: {e}. Using basic energy VAD.")
            self._vad_model = None
    
    def _process_microphone_audio(self) -> None:
        """Process audio blocks from microphone using dedicated model."""
        logger.info("Starting microphone audio block processing")
        
        if not self._mic_capture or not self._mic_model:
            logger.error("No microphone capture or model configured")
            return
        
        block_queue = self._mic_capture.get_block_queue()
        
        while not self._stop_event.is_set():
            try:
                try:
                    audio_block = block_queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                
                logger.info(f"Processing microphone block: {audio_block}")
                
                # Process with microphone-specific model and language
                self._transcribe_audio_block(
                    audio_block, 
                    "microphone", 
                    self._mic_model,
                    self.config.get_language_code("microphone")
                )
                self._stats["mic_chunks_processed"] += 1
                
            except Exception as e:
                logger.error(f"Error processing microphone block: {e}")
        
        logger.info("Microphone audio block processing ended")
    
    def _process_system_audio(self) -> None:
        """Process audio blocks from system capture using dedicated model."""
        logger.info("Starting system audio block processing")
        
        if not self._system_capture or not self._system_model:
            logger.error("No system capture or model configured")
            return
        
        block_queue = self._system_capture.get_block_queue()
        
        while not self._stop_event.is_set():
            try:
                try:
                    audio_block = block_queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                
                logger.info(f"Processing system audio block: {audio_block}")
                
                # Process with system-specific model and language
                self._transcribe_audio_block(
                    audio_block, 
                    "system", 
                    self._system_model,
                    self.config.get_language_code("system")
                )
                self._stats["system_chunks_processed"] += 1
                
            except Exception as e:
                logger.error(f"Error processing system audio block: {e}")
        
        logger.info("System audio block processing ended")
    
    def _transcribe_audio_block(
        self, 
        audio_block: AudioBlock, 
        source: str, 
        model: WhisperModel,
        language: Optional[str]
    ) -> None:
        """Transcribe a complete AudioBlock using the specified model.
        
        Args:
            audio_block: AudioBlock containing continuous audio chunks.
            source: Audio source ("microphone" or "system").
            model: WhisperModel to use for transcription.
            language: Language code ("fr", "en") or None for auto-detect.
        """
        logger.info(f"Transcribing {source} block: {audio_block} with language={language}")
        
        try:
            audio_bytes = audio_block.to_audio_bytes()
            
            if len(audio_bytes) == 0:
                logger.warning(f"Empty audio block from {source}, skipping")
                return
            
            # Preprocess the complete block
            audio_array = self._preprocess_audio_chunk(
                audio_bytes,
                channels=audio_block.channels,
                bit_depth=audio_block.format_bits,
                source_sample_rate=audio_block.sample_rate
            )
            
            # Use advanced VAD to check if block contains speech
            if self._contains_speech(audio_array):
                logger.info(f"Speech detected in {source} block: {len(audio_array)} samples")
                
                # Transcribe with specified language
                self._transcribe_preprocessed_audio_with_timestamp(
                    audio_array, 
                    source, 
                    audio_block.timestamp,
                    model,
                    language
                )
            else:
                logger.debug(f"No speech detected in {source} block, skipping transcription")
                
        except Exception as e:
            logger.error(f"Error transcribing {source} block {audio_block.block_id}: {e}")
    
    def _transcribe_preprocessed_audio_with_timestamp(
        self,
        audio_array: np.ndarray,
        source: str,
        block_timestamp: float,
        model: WhisperModel,
        language: Optional[str]
    ) -> None:
        """Transcribe preprocessed audio array with custom timestamp and language.
        
        Args:
            audio_array: Preprocessed audio (16kHz, mono, float32, [-1,1]).
            source: Audio source ("microphone" or "system").
            block_timestamp: Custom timestamp from block creation.
            model: WhisperModel to use for transcription.
            language: Language code ("fr", "en") or None for auto-detect.
        """
        min_length_samples = int(16000 * self.config.min_audio_length_ms / 1000)
        
        if len(audio_array) < min_length_samples:
            logger.debug(f"Skipping short audio from {source}: {len(audio_array)} samples")
            return
        
        start_time = time.time()
        
        try:
            max_amplitude = np.max(np.abs(audio_array))
            if max_amplitude == 0.0:
                logger.debug(f"Skipping silent audio from {source}")
                return
            
            logger.info(f"Transcribing {source}: {len(audio_array)} samples, max_amp={max_amplitude:.3f}, lang={language}")
            
            # Use model with specified language
            segments, info = model.transcribe(
                audio_array,
                beam_size=self.config.beam_size,
                language=language,  # Use specific language or None for auto-detect
                condition_on_previous_text=True,
                vad_filter=False,  # We already did VAD
                word_timestamps=False,
                initial_prompt=None
            )
            
            segments_list = list(segments)
            logger.info(f"Whisper returned {len(segments_list)} segments from {source}")
            
            for i, segment in enumerate(segments_list):
                if segment.text.strip():
                    avg_logprob = getattr(segment, 'avg_logprob', -1.0)
                    confidence = max(0.0, min(1.0, (avg_logprob + 3.0) / 3.0))
                    
                    # Calculate the actual timestamp for this segment
                    # segment.start is the offset in seconds from the beginning of the audio block
                    segment_timestamp = block_timestamp + segment.start
                    
                    transcription_segment = TranscriptionSegment(
                        text=segment.text.strip(),
                        confidence=confidence,
                        source=source,
                        timestamp=segment_timestamp,  # Use calculated segment timestamp
                        start_time=segment.start,
                        end_time=segment.end,
                        duration_ms=int((segment.end - segment.start) * 1000),
                        language=info.language if hasattr(info, 'language') else language,
                    )
                    
                    # Add to result queue
                    try:
                        self._result_queue.put_nowait(transcription_segment)
                    except queue.Full:
                        logger.warning(f"Result queue full, dropping {source} segment")
                    
                    # Call callback
                    callback = self._system_callback if source == "system" else self._mic_callback
                    if callback:
                        try:
                            callback(transcription_segment)
                        except Exception as e:
                            logger.error(f"Error in {source} callback: {e}")
                    
                    transcription_time = time.time() - start_time
                    self._stats["total_transcription_time"] += transcription_time
                    
                    logger.info(
                        f"✓ {source}: '{transcription_segment.text}' "
                        f"(conf={confidence:.2f}, {transcription_time:.2f}s, lang={transcription_segment.language}, seg_ts={segment_timestamp:.3f})"
                    )
        
        except Exception as e:
            logger.error(f"Error transcribing {source} audio: {e}")
    
    def _preprocess_audio_chunk(
        self, 
        audio_data: bytes, 
        channels: int, 
        bit_depth: int,
        source_sample_rate: int
    ) -> np.ndarray:
        """Preprocess raw audio bytes to 16kHz mono float32 format."""
        # Convert bytes to numpy array (reuse existing method from single engine)
        if bit_depth == 8:
            dtype = np.uint8
            offset = 128
        elif bit_depth == 16:
            dtype = np.int16
            offset = 0
        elif bit_depth == 24:
            dtype = np.int32
            offset = 0
        elif bit_depth == 32:
            dtype = np.int32
            offset = 0
        else:
            raise ValueError(f"Unsupported bit depth: {bit_depth}")
        
        if bit_depth == 24:
            sample_count = len(audio_data) // 3
            padded_data = bytearray()
            for i in range(sample_count):
                sample_bytes = audio_data[i*3:(i+1)*3]
                padded_data.extend(sample_bytes + b'\\x00')
            audio_array = np.frombuffer(padded_data, dtype=np.int32)
        else:
            audio_array = np.frombuffer(audio_data, dtype=dtype)
        
        if bit_depth == 8:
            audio_array = audio_array.astype(np.int16) - offset
        
        # Convert to float32 and normalize
        if bit_depth == 8:
            audio_array = audio_array.astype(np.float32) / 128.0
        elif bit_depth == 16:
            audio_array = audio_array.astype(np.float32) / 32768.0
        elif bit_depth == 24:
            audio_array = audio_array.astype(np.float32) / 8388608.0
        elif bit_depth == 32:
            audio_array = audio_array.astype(np.float32) / 2147483648.0
        
        # Handle multi-channel by taking the mean
        if channels > 1:
            audio_array = audio_array.reshape(-1, channels)
            audio_array = np.mean(audio_array, axis=1)
        
        # Resample to 16kHz if needed
        if source_sample_rate != 16000:
            audio_array = librosa.resample(
                audio_array,
                orig_sr=source_sample_rate,
                target_sr=16000
            )
        
        return audio_array
    
    def _contains_speech(self, audio_array: np.ndarray) -> bool:
        """Check if audio contains speech using advanced VAD."""
        try:
            max_amplitude = np.max(np.abs(audio_array))
            if max_amplitude < 0.01:
                return False
            
            if self._vad_model is not None:
                import torch
                
                window_size = 512
                step_size = 256
                speech_count = 0
                total_windows = 0
                
                for i in range(0, len(audio_array) - window_size + 1, step_size):
                    window = audio_array[i:i + window_size]
                    audio_tensor = torch.from_numpy(window)
                    
                    try:
                        confidence = self._vad_model(audio_tensor, 16000).item()
                        window_amplitude = np.max(np.abs(window))
                        
                        if window_amplitude < 0.05:
                            threshold = 0.3
                        elif window_amplitude > 0.3:
                            threshold = 0.6
                        else:
                            threshold = 0.5
                        
                        if confidence > threshold:
                            speech_count += 1
                        
                        total_windows += 1
                        
                    except Exception:
                        continue
                
                if total_windows > 0:
                    speech_ratio = speech_count / total_windows
                    return speech_ratio > 0.2
                else:
                    rms = np.sqrt(np.mean(audio_array ** 2))
                    return rms > 0.02
            else:
                rms = np.sqrt(np.mean(audio_array ** 2))
                return rms > 0.02
                
        except Exception as e:
            logger.warning(f"Error in VAD processing: {e}")
            rms = np.sqrt(np.mean(audio_array ** 2))
            return rms > 0.02
    
    def get_transcription_results(self) -> queue.Queue:
        """Get the queue containing transcription results."""
        return self._result_queue
    
    def is_processing(self) -> bool:
        """Check if transcription processing is active."""
        return self._is_processing
    
    def is_mic_processing(self) -> bool:
        """Check if microphone transcription processing is active."""
        return self._mic_processing
    
    def is_system_processing(self) -> bool:
        """Check if system audio transcription processing is active."""
        return self._system_processing
    
    def get_statistics(self) -> dict:
        """Get transcription processing statistics."""
        stats = self._stats.copy()
        if stats["start_time"]:
            stats["uptime_seconds"] = time.time() - stats["start_time"]
        
        stats["vad_enabled"] = self._vad_model is not None
        return stats