#!/usr/bin/env python3
"""Example of how to use the transcription output system."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from audio_assistant.output import (
    TranscriptionOutputManager,
    TranscriptionOutputIntegration,
    OutputConfig
)
from audio_assistant.transcription.engine import TranscriptionSegment
from audio_assistant.transcription.config import DualTranscriptionConfig


def main():
    """Demonstrate output system usage."""
    print("Transcription Output System Example")
    print("=" * 40)
    
    # 1. Basic usage with TranscriptionOutputManager
    print("\n1. Basic CSV Output Manager Usage:")
    
    # Initialize output manager (uses project_root/transcriptions by default)
    output_manager = TranscriptionOutputManager()
    
    # Create sample transcription segment
    segment = TranscriptionSegment(
        text="Hello world, this is a test transcription.",
        confidence=0.95,
        source="microphone",
        timestamp=1640995200.0,  # 2022-01-01 00:00:00 UTC
        start_time=0.0,
        end_time=3.0,
        duration_ms=3000,
        language="en"
    )
    
    # Write to CSV
    output_manager.write_transcription(
        segment=segment,
        block_id="example_001",
        chunk_count=30,
        model_name="large-v3",
        processing_stage="raw"
    )
    
    print("✓ Wrote transcription to CSV file")
    print(f"  Location: {output_manager.get_current_file_path('microphone', 'raw')}")
    
    # 2. Advanced usage with Integration
    print("\n2. Advanced Integration Usage:")
    
    # Configure output settings
    output_config = OutputConfig(
        enable_csv_output=True,
        enable_cleanup=True,
        cleanup_days=30,
        include_chunk_count=True,
        include_model_info=True
    )
    
    # Configure transcription models
    transcription_config = DualTranscriptionConfig(
        mic_model_size="large-v3",
        system_model_size="base",
        mic_device="cpu",
        system_device="cpu"
    )
    
    # Create integration
    integration = TranscriptionOutputIntegration(
        output_config=output_config,
        transcription_config=transcription_config
    )
    
    print("✓ Created output integration with custom configuration")
    
    # Simulate transcription callbacks
    mic_segment = TranscriptionSegment(
        text="This is microphone audio transcription.",
        confidence=0.92,
        source="microphone",
        timestamp=1640995260.0,
        start_time=0.0,
        end_time=2.8,
        duration_ms=2800,
        language="en"
    )
    
    system_segment = TranscriptionSegment(
        text="This is system audio transcription.",
        confidence=0.89,
        source="system",
        timestamp=1640995320.0,
        start_time=0.0,
        end_time=3.2,
        duration_ms=3200,
        language="en"
    )
    
    # Process through integration (simulates callback from transcription engine)
    integration._on_microphone_transcription(mic_segment)
    integration._on_system_transcription(system_segment)
    
    print("✓ Processed transcriptions through integration callbacks")
    
    # 3. Working with different processing stages
    print("\n3. Multi-stage Processing:")
    
    # Write refined transcription
    refined_segment = TranscriptionSegment(
        text="This is a refined and cleaned transcription.",
        confidence=0.97,
        source="microphone",
        timestamp=1640995380.0,
        start_time=0.0,
        end_time=3.5,
        duration_ms=3500,
        language="en"
    )
    
    integration.write_refined_transcription(
        segment=refined_segment,
        block_id="refined_001",
        chunk_count=35
    )
    
    # Write harmonized transcription
    harmonized_segment = TranscriptionSegment(
        text="This is a harmonized transcription combining multiple sources.",
        confidence=0.98,
        source="microphone",  # Primary source
        timestamp=1640995440.0,
        start_time=0.0,
        end_time=4.0,
        duration_ms=4000,
        language="en"
    )
    
    integration.write_harmonized_transcription(
        segment=harmonized_segment,
        block_id="harmonized_001",
        chunk_count=40
    )
    
    print("✓ Created refined and harmonized transcriptions")
    
    # 4. Get statistics and information
    print("\n4. System Statistics:")
    
    stats = integration.get_output_statistics()
    folder_info = stats["folder_structure"]
    
    print(f"  Base directory: {folder_info['base_directory']}")
    print(f"  Total files: {folder_info['total_files']}")
    print(f"  Total size: {folder_info['total_size_bytes']} bytes")
    print(f"  Model info: {stats['model_info']}")
    
    # Show processing stages
    for stage in folder_info["processing_stages"]:
        print(f"  {stage['name'].title()} stage:")
        for source in stage["sources"]:
            if source["file_count"] > 0:
                print(f"    {source['name']}: {source['file_count']} files, {source['size_bytes']} bytes")
                if source["date_range"]:
                    print(f"      Date range: {source['date_range']['start']} to {source['date_range']['end']}")
    
    # 5. File organization demonstration
    print("\n5. File Organization Structure:")
    print("The transcriptions are organized as follows:")
    print("""
    transcriptions/
    ├── raw/                    # Raw transcription results
    │   ├── microphone/        # Microphone transcriptions
    │   │   └── 2025/          # Year
    │   │       └── 01/        # Month
    │   │           ├── 2025-01-01.csv  # Daily files
    │   │           └── 2025-01-02.csv
    │   └── system/            # System audio transcriptions
    │       └── 2025/
    │           └── 01/
    │               └── 2025-01-01.csv
    ├── refined/               # Processed transcriptions
    │   ├── microphone/
    │   └── system/
    └── harmonized/            # Unified transcriptions
        ├── microphone/
        └── system/
    """)
    
    print("\n6. CSV Format:")
    print("Each CSV file contains the following columns:")
    print("- block_id: Unique identifier for the audio block")
    print("- timestamp_utc: UTC timestamp when audio was captured")
    print("- timestamp_local: Local timestamp for human reading")
    print("- text_raw: The transcribed text content")
    print("- confidence: Transcription confidence (0.0-1.0)")
    print("- duration_ms: Audio segment duration in milliseconds")
    print("- source_device: 'microphone' or 'system'")
    print("- model_name: Whisper model used (e.g., 'large-v3', 'base')")
    print("- language: Detected language code")
    print("- chunk_count: Number of audio chunks in the block")
    print("- processing_stage: 'raw', 'refined', or 'harmonized'")
    
    print("\n" + "=" * 40)
    print("Example completed successfully!")
    print(f"Check the transcriptions folder at: {output_manager.base_dir}")


if __name__ == "__main__":
    main()