"""Advanced Voice Activity Detection using silero-vad with dynamic thresholds."""

import logging
import time
from collections import deque
from typing import Optional, Dict, Any, Tuple, List
import numpy as np
import torch
import librosa

logger = logging.getLogger(__name__)


class SileroVAD:
    """Advanced Voice Activity Detection using Silero VAD with dynamic thresholds.
    
    This class provides superior speech detection compared to simple VAD methods,
    using a neural network trained specifically for voice activity detection.
    It includes dynamic threshold adjustment based on ambient noise levels.
    """
    
    def __init__(
        self,
        threshold: float = 0.5,
        min_speech_duration_ms: int = 250,
        min_silence_duration_ms: int = 500,
        window_size_samples: int = 512,
        sample_rate: int = 16000
    ):
        """Initialize Silero VAD.
        
        Args:
            threshold: Base VAD confidence threshold (0.0-1.0).
            min_speech_duration_ms: Minimum speech duration to trigger.
            min_silence_duration_ms: Minimum silence to end speech.
            window_size_samples: VAD analysis window size in samples.
            sample_rate: Expected audio sample rate (VAD works best at 16kHz).
        """
        self.base_threshold = threshold
        self.min_speech_duration_ms = min_speech_duration_ms
        self.min_silence_duration_ms = min_silence_duration_ms
        self.window_size_samples = window_size_samples
        self.sample_rate = sample_rate
        
        # Dynamic threshold adjustment
        self.dynamic_threshold = threshold
        self.noise_floor_history = deque(maxlen=100)  # Track noise floor
        self.speech_history = deque(maxlen=50)  # Track recent speech confidence
        
        # State tracking
        self.is_speech = False
        self.speech_start_time = None
        self.silence_start_time = None
        self.last_speech_end = 0
        
        # Load Silero VAD model
        self.model = None
        self.get_speech_timestamps = None
        self._load_model()
        
        logger.info(f"SileroVAD initialized: threshold={threshold}, "
                   f"min_speech={min_speech_duration_ms}ms, "
                   f"min_silence={min_silence_duration_ms}ms")
    
    def _load_model(self) -> None:
        """Load the Silero VAD model."""
        try:
            # Load model using official Silero VAD API
            import torch
            model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                force_reload=False,
                onnx=False
            )
            
            self.model = model
            self.get_speech_timestamps = utils[0]  # get_speech_timestamps function
            
            # Set model to evaluation mode
            self.model.eval()
            
            logger.info("Silero VAD model loaded successfully")
            
        except Exception as e:
            logger.error(f"Failed to load Silero VAD model: {e}")
            logger.error("Falling back to simple energy-based VAD")
            self.model = None
    
    def process_audio(self, audio_data: np.ndarray) -> Tuple[bool, float, float]:
        """Process audio chunk for voice activity detection.
        
        Args:
            audio_data: Audio samples as numpy array (float32, [-1,1]).
            
        Returns:
            Tuple of (is_speech, confidence, dynamic_threshold).
        """
        if self.model is None:
            return self._fallback_energy_vad(audio_data)
        
        # Ensure audio is at 16kHz for Silero VAD
        if len(audio_data) == 0:
            return False, 0.0, self.dynamic_threshold
        
        # Resample to 16kHz if needed
        if self.sample_rate != 16000:
            audio_16k = librosa.resample(
                audio_data, 
                orig_sr=self.sample_rate, 
                target_sr=16000
            )
        else:
            audio_16k = audio_data
        
        # Convert to torch tensor
        audio_tensor = torch.from_numpy(audio_16k)
        
        try:
            # Get VAD confidence from model
            confidence = self.model(audio_tensor, 16000).item()
            
            # Update dynamic threshold
            self._update_dynamic_threshold(audio_16k, confidence)
            
            # Determine if this is speech
            is_speech = confidence > self.dynamic_threshold
            
            # Apply temporal filtering (minimum durations)
            is_speech = self._apply_temporal_filtering(is_speech, confidence)
            
            return is_speech, confidence, self.dynamic_threshold
            
        except Exception as e:
            logger.warning(f"Silero VAD processing error: {e}")
            return self._fallback_energy_vad(audio_data)
    
    def _update_dynamic_threshold(self, audio_data: np.ndarray, confidence: float) -> None:
        """Update dynamic threshold based on ambient noise and speech patterns.
        
        Args:
            audio_data: Audio samples for noise analysis.
            confidence: Current VAD confidence score.
        """
        # Calculate noise floor (RMS of quieter portions)
        rms = np.sqrt(np.mean(audio_data ** 2))
        
        # Update noise floor history
        self.noise_floor_history.append(rms)
        self.speech_history.append(confidence)
        
        if len(self.noise_floor_history) < 10:
            return  # Need more data
        
        # Calculate dynamic noise floor (20th percentile like Gemini suggested)
        noise_floor = np.percentile(list(self.noise_floor_history), 20)
        
        # Calculate average recent confidence
        avg_confidence = np.mean(list(self.speech_history))
        
        # Adjust threshold based on noise environment
        if noise_floor > 0.1:  # Noisy environment
            # Lower threshold to catch speech over noise
            threshold_adjustment = -0.1
        elif noise_floor < 0.02:  # Quiet environment  
            # Raise threshold to avoid false positives
            threshold_adjustment = 0.1
        else:  # Moderate environment
            threshold_adjustment = 0.0
        
        # Smooth threshold changes
        target_threshold = self.base_threshold + threshold_adjustment
        self.dynamic_threshold = (
            0.9 * self.dynamic_threshold + 0.1 * target_threshold
        )
        
        # Clamp to reasonable range
        self.dynamic_threshold = max(0.2, min(0.8, self.dynamic_threshold))
    
    def _apply_temporal_filtering(self, is_speech: bool, confidence: float) -> bool:
        """Apply minimum duration filtering to reduce false positives/negatives.
        
        Args:
            is_speech: Raw speech detection result.
            confidence: VAD confidence score.
            
        Returns:
            Filtered speech detection result.
        """
        current_time = time.time()
        
        if is_speech:
            if not self.is_speech:
                # Potential speech start
                if self.speech_start_time is None:
                    self.speech_start_time = current_time
                else:
                    # Check if we've had speech long enough
                    speech_duration = (current_time - self.speech_start_time) * 1000
                    if speech_duration >= self.min_speech_duration_ms:
                        self.is_speech = True
                        self.silence_start_time = None
                        logger.debug(f"Speech started (duration: {speech_duration:.0f}ms)")
            else:
                # Continue speech
                self.silence_start_time = None
        else:
            if self.is_speech:
                # Potential speech end
                if self.silence_start_time is None:
                    self.silence_start_time = current_time
                else:
                    # Check if we've had silence long enough
                    silence_duration = (current_time - self.silence_start_time) * 1000
                    if silence_duration >= self.min_silence_duration_ms:
                        self.is_speech = False
                        self.speech_start_time = None
                        self.last_speech_end = current_time
                        logger.debug(f"Speech ended (silence: {silence_duration:.0f}ms)")
            else:
                # Continue silence
                self.speech_start_time = None
        
        return self.is_speech
    
    def _fallback_energy_vad(self, audio_data: np.ndarray) -> Tuple[bool, float, float]:
        """Fallback energy-based VAD when Silero model is unavailable.
        
        Args:
            audio_data: Audio samples as numpy array.
            
        Returns:
            Tuple of (is_speech, energy_confidence, threshold).
        """
        if len(audio_data) == 0:
            return False, 0.0, self.dynamic_threshold
        
        # Calculate RMS energy
        rms = np.sqrt(np.mean(audio_data ** 2))
        
        # Simple energy-based threshold
        energy_threshold = 0.02  # Adjust based on testing
        is_speech = rms > energy_threshold
        
        # Convert energy to confidence-like score
        confidence = min(1.0, rms / 0.1)
        
        return is_speech, confidence, energy_threshold


class RingBufferVAD:
    """Ring buffer for capturing speech onset with pre-roll context.
    
    This class implements the ring buffer strategy recommended by Gemini
    to capture the beginning of speech that occurs before VAD triggers.
    """
    
    def __init__(
        self,
        buffer_duration_ms: int = 300,
        chunk_duration_ms: int = 30,
        sample_rate: int = 16000
    ):
        """Initialize ring buffer VAD.
        
        Args:
            buffer_duration_ms: How much pre-roll audio to keep.
            chunk_duration_ms: Size of each audio chunk.
            sample_rate: Audio sample rate.
        """
        self.buffer_duration_ms = buffer_duration_ms
        self.chunk_duration_ms = chunk_duration_ms
        self.sample_rate = sample_rate
        
        # Calculate buffer size
        chunks_needed = buffer_duration_ms // chunk_duration_ms
        self.ring_buffer = deque(maxlen=chunks_needed)
        
        # Initialize VAD
        self.vad = SileroVAD(sample_rate=sample_rate)
        
        # State tracking
        self.recording_state = "listening"  # "listening", "recording", "processing"
        self.speech_buffer = []
        self.last_speech_time = 0
        
        logger.info(f"RingBufferVAD initialized: {buffer_duration_ms}ms pre-roll, "
                   f"{chunks_needed} chunks, {chunk_duration_ms}ms per chunk")
    
    def process_chunk(self, audio_chunk: np.ndarray) -> Optional[np.ndarray]:
        """Process an audio chunk and return complete utterance when ready.
        
        Args:
            audio_chunk: Audio samples for one chunk.
            
        Returns:
            Complete audio utterance (with pre-roll) or None if not ready.
        """
        # Always add to ring buffer
        self.ring_buffer.append(audio_chunk.copy())
        
        # Run VAD on current chunk
        is_speech, confidence, threshold = self.vad.process_audio(audio_chunk)
        
        if self.recording_state == "listening":
            if is_speech:
                # Speech detected - start recording
                logger.debug(f"Speech detected (conf={confidence:.3f}), starting recording")
                
                # Begin with pre-roll from ring buffer
                self.speech_buffer = list(self.ring_buffer)
                self.recording_state = "recording"
                self.last_speech_time = time.time()
                
        elif self.recording_state == "recording":
            # Continue recording
            self.speech_buffer.append(audio_chunk.copy())
            
            if is_speech:
                self.last_speech_time = time.time()
            else:
                # Check if speech has ended
                silence_duration = time.time() - self.last_speech_time
                if silence_duration * 1000 >= self.vad.min_silence_duration_ms:
                    # Speech ended - return complete utterance
                    logger.debug(f"Speech ended, returning {len(self.speech_buffer)} chunks")
                    
                    complete_audio = np.concatenate(self.speech_buffer)
                    self.speech_buffer = []
                    self.recording_state = "listening"
                    
                    return complete_audio
        
        return None
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get VAD statistics.
        
        Returns:
            Dictionary containing VAD statistics.
        """
        return {
            "state": self.recording_state,
            "buffer_size": len(self.ring_buffer),
            "speech_buffer_size": len(self.speech_buffer),
            "dynamic_threshold": self.vad.dynamic_threshold,
            "base_threshold": self.vad.base_threshold,
        }