#!/usr/bin/env python3
"""Debug script to understand why transcription is not working."""

import logging
import time
import numpy as np
from src.audio_assistant.audio.config import AudioConfig
from src.audio_assistant.audio.system import SystemAudioCapture
from src.audio_assistant.transcription.config import TranscriptionConfig
from src.audio_assistant.transcription.engine import TranscriptionEngine

# Setup detailed logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def debug_audio_data():
    """Debug audio data to see what's being captured."""
    print("=== Debugging Audio Capture ===")
    
    audio_config = AudioConfig()
    system_capture = SystemAudioCapture(audio_config)
    
    try:
        print("Starting system audio capture...")
        system_capture.start_capture()
        
        print("Collecting audio data for 5 seconds...")
        audio_queue = system_capture.get_audio_queue()
        
        for i in range(50):  # Collect 50 chunks
            try:
                audio_data = audio_queue.get(timeout=1.0)
                
                # Analyze the audio data
                audio_array = np.frombuffer(audio_data, dtype=np.int16)
                max_val = np.max(np.abs(audio_array))
                mean_val = np.mean(np.abs(audio_array))
                
                print(f"Chunk {i+1}: len={len(audio_data)} bytes, max={max_val}, mean={mean_val:.2f}")
                
                # Check if it's silence
                if max_val < 100:
                    print("  -> Looks like silence")
                elif max_val < 1000:
                    print("  -> Very quiet audio")
                else:
                    print("  -> Contains audio signal")
                    
            except Exception as e:
                print(f"Error getting audio: {e}")
                
            time.sleep(0.1)
            
    finally:
        print("Stopping capture...")
        system_capture.stop_capture()

def debug_transcription():
    """Debug the full transcription pipeline."""
    print("\n=== Debugging Transcription Pipeline ===")
    
    # Create configs
    audio_config = AudioConfig()
    trans_config = TranscriptionConfig()
    
    # Override some settings for debugging
    trans_config.vad_filter = False  # Disable VAD to see all audio
    trans_config.min_audio_length_ms = 100  # Lower threshold
    
    # Create components
    system_capture = SystemAudioCapture(audio_config)
    engine = TranscriptionEngine(trans_config)
    
    # Setup callback to see transcriptions
    def on_transcription(segment):
        print(f"\n>>> TRANSCRIPTION: '{segment.text}'")
        print(f"    Source: {segment.source}")
        print(f"    Confidence: {segment.confidence:.2f}")
        print(f"    Duration: {segment.duration_ms}ms")
    
    try:
        print("Initializing model (this may take a moment)...")
        engine.initialize_model()
        
        print("Starting capture...")
        system_capture.start_capture()
        
        print("Setting up transcription...")
        engine.set_audio_sources(system_capture=system_capture)
        engine.set_callbacks(system_callback=on_transcription)
        
        print("Starting transcription processing...")
        engine.start_processing()
        
        print("\nListening for 10 seconds... Play some audio!")
        time.sleep(10)
        
    finally:
        print("\nStopping...")
        engine.stop_processing()
        system_capture.stop_capture()
        
        # Get stats
        stats = engine.get_statistics()
        print(f"\nStats: {stats}")

if __name__ == "__main__":
    print("Audio Transcription Debugger")
    print("=" * 50)
    
    # First debug raw audio
    debug_audio_data()
    
    # Then debug transcription
    debug_transcription()