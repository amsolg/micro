"""Output management for transcription results.

This module provides functionality for organizing and storing transcription results
in a structured folder hierarchy with CSV format for easy analysis and filtering.
"""

from .manager import TranscriptionOutputManager
from .csv_format import TranscriptionCSVRecord, CSVColumnSchema, CSVWriter
from .config import OutputConfig
from .integration import TranscriptionOutputIntegration

__all__ = [
    "TranscriptionOutputManager",
    "TranscriptionCSVRecord", 
    "CSVColumnSchema",
    "CSVWriter",
    "OutputConfig",
    "TranscriptionOutputIntegration"
]