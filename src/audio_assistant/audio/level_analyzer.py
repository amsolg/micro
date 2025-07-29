"""Audio level analysis utilities for consistent audio processing."""

import struct
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


class AudioLevelAnalyzer:
    """Utility class for analyzing audio levels in raw audio data.
    
    This class provides consistent audio level calculation methods that can be
    used across different audio capture sources and UI components.
    """
    
    @staticmethod
    def calculate_rms_level(audio_bytes: bytes, format_bits: int, channels: int) -> float:
        """Calculate RMS (Root Mean Square) level of audio data.
        
        RMS provides a good measure of the perceived loudness of audio,
        as it considers both positive and negative samples.
        
        Args:
            audio_bytes: Raw audio data as bytes.
            format_bits: Bit depth (8, 16, 24, or 32).
            channels: Number of audio channels.
            
        Returns:
            Raw RMS level (not normalized).
            
        Raises:
            ValueError: If format_bits is not supported.
        """
        if len(audio_bytes) < 2:
            return 0.0
            
        try:
            # Determine sample format and unpack
            if format_bits == 8:
                # 8-bit is unsigned, convert to signed
                samples = struct.unpack(f'<{len(audio_bytes)}B', audio_bytes)
                samples = [s - 128 for s in samples]  # Convert to signed
            elif format_bits == 16:
                samples = struct.unpack(f'<{len(audio_bytes)//2}h', audio_bytes)
            elif format_bits == 24:
                # 24-bit requires special handling - convert to 32-bit
                sample_count = len(audio_bytes) // 3
                samples = []
                for i in range(sample_count):
                    # Get 3 bytes and convert to signed 32-bit
                    sample_bytes = audio_bytes[i*3:(i+1)*3]
                    if len(sample_bytes) == 3:
                        # Pad to 4 bytes (little-endian) and convert
                        padded = sample_bytes + b'\x00'
                        sample = struct.unpack('<i', padded)[0]
                        # Shift to get actual 24-bit value
                        samples.append(sample >> 8)
            elif format_bits == 32:
                samples = struct.unpack(f'<{len(audio_bytes)//4}i', audio_bytes)
            else:
                raise ValueError(f"Unsupported format_bits: {format_bits}")
            
            if not samples:
                return 0.0
            
            # Calculate RMS: sqrt(mean(samples^2))
            rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
            return float(rms)
            
        except (struct.error, ValueError) as e:
            logger.debug(f"Error calculating RMS level: {e}")
            return 0.0
    
    @staticmethod
    def calculate_peak_level(audio_bytes: bytes, format_bits: int, channels: int) -> float:
        """Calculate peak level (maximum absolute amplitude) of audio data.
        
        Peak level represents the loudest sample in the audio chunk.
        
        Args:
            audio_bytes: Raw audio data as bytes.
            format_bits: Bit depth (8, 16, 24, or 32).
            channels: Number of audio channels.
            
        Returns:
            Raw peak level (not normalized).
            
        Raises:
            ValueError: If format_bits is not supported.
        """
        if len(audio_bytes) < 2:
            return 0.0
            
        try:
            # Use same unpacking logic as RMS
            if format_bits == 8:
                samples = struct.unpack(f'<{len(audio_bytes)}B', audio_bytes)
                samples = [abs(s - 128) for s in samples]
            elif format_bits == 16:
                samples = struct.unpack(f'<{len(audio_bytes)//2}h', audio_bytes)
                samples = [abs(s) for s in samples]
            elif format_bits == 24:
                sample_count = len(audio_bytes) // 3
                samples = []
                for i in range(sample_count):
                    sample_bytes = audio_bytes[i*3:(i+1)*3]
                    if len(sample_bytes) == 3:
                        padded = sample_bytes + b'\x00'
                        sample = struct.unpack('<i', padded)[0]
                        samples.append(abs(sample >> 8))
            elif format_bits == 32:
                samples = struct.unpack(f'<{len(audio_bytes)//4}i', audio_bytes)
                samples = [abs(s) for s in samples]
            else:
                raise ValueError(f"Unsupported format_bits: {format_bits}")
            
            if not samples:
                return 0.0
            
            return float(max(samples))
            
        except (struct.error, ValueError) as e:
            logger.debug(f"Error calculating peak level: {e}")
            return 0.0
    
    @staticmethod
    def normalize_level(raw_level: float, format_bits: int) -> float:
        """Normalize raw audio level to 0.0-1.0 range.
        
        Converts raw amplitude values to percentages based on the maximum
        possible value for the given bit depth.
        
        Args:
            raw_level: Raw audio level value.
            format_bits: Bit depth (8, 16, 24, or 32).
            
        Returns:
            Normalized level between 0.0 (0%) and 1.0 (100%).
            
        Raises:
            ValueError: If format_bits is not supported.
        """
        # Maximum values for each bit depth
        max_values = {
            8: 127,        # 2^7 - 1 (signed)
            16: 32767,     # 2^15 - 1 (signed)
            24: 8388607,   # 2^23 - 1 (signed)
            32: 2147483647 # 2^31 - 1 (signed)
        }
        
        if format_bits not in max_values:
            raise ValueError(f"Unsupported format_bits: {format_bits}")
        
        max_value = max_values[format_bits]
        
        # Normalize to 0.0-1.0 range
        normalized = raw_level / max_value
        
        # Clamp to valid range
        return max(0.0, min(1.0, normalized))
    
    @staticmethod
    def analyze_chunk(audio_bytes: bytes, format_bits: int, channels: int) -> Tuple[float, float, float, float]:
        """Comprehensive audio chunk analysis.
        
        Provides both raw and normalized RMS and peak levels in one call.
        
        Args:
            audio_bytes: Raw audio data as bytes.
            format_bits: Bit depth (8, 16, 24, or 32).
            channels: Number of audio channels.
            
        Returns:
            Tuple of (raw_rms, normalized_rms, raw_peak, normalized_peak).
        """
        raw_rms = AudioLevelAnalyzer.calculate_rms_level(audio_bytes, format_bits, channels)
        raw_peak = AudioLevelAnalyzer.calculate_peak_level(audio_bytes, format_bits, channels)
        
        normalized_rms = AudioLevelAnalyzer.normalize_level(raw_rms, format_bits)
        normalized_peak = AudioLevelAnalyzer.normalize_level(raw_peak, format_bits)
        
        return raw_rms, normalized_rms, raw_peak, normalized_peak