"""Audio Assistant - A Python-based audio capture and transcription tool."""

from .audio import AudioConfig, MicrophoneCapture, SystemAudioCapture
from .transcription import TranscriptionEngine, TranscriptionSegment, TranscriptionConfig

__version__ = "0.1.0"
__author__ = "Maxime"

__all__ = [
    "AudioConfig",
    "MicrophoneCapture", 
    "SystemAudioCapture",
    "TranscriptionEngine",
    "TranscriptionSegment",
    "TranscriptionConfig",
]
