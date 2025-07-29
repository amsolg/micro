#!/usr/bin/env python3
"""Test the improved transcription with advanced VAD but existing UI."""

import logging
import time
from src.audio_assistant.audio.config import AudioConfig
from src.audio_assistant.audio.system import SystemAudioCapture
from src.audio_assistant.transcription.config import TranscriptionConfig
from src.audio_assistant.transcription.engine import TranscriptionEngine

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

def test_improved_transcription():
    """Test the improved transcription implementation."""
    print("=" * 60)
    print("MICRO AUDIO ASSISTANT - IMPROVED TRANSCRIPTION TEST")
    print("=" * 60)
    print()
    print("This test uses the improved transcription with:")
    print("• Advanced Silero VAD for better speech detection")
    print("• Dynamic VAD thresholds based on audio characteristics")
    print("• Proper 16kHz audio preprocessing")
    print("• 2-second processing chunks for better accuracy")
    print("• Existing UI compatibility")
    print()
    
    # Create configs  
    audio_config = AudioConfig()
    trans_config = TranscriptionConfig()
    
    # Create components
    print("Creating system capture...")
    system_capture = SystemAudioCapture(audio_config)
    
    print("Creating transcription engine...")
    engine = TranscriptionEngine(trans_config)
    
    # Setup callback to see transcriptions
    transcription_count = 0
    def on_transcription(segment):
        nonlocal transcription_count
        transcription_count += 1
        print(f"\n>>> TRANSCRIPTION {transcription_count}: '{segment.text.strip()}'")
        print(f"    Confidence: {segment.confidence:.2f}, Duration: {segment.duration_ms}ms")
    
    try:
        print("Initializing model and advanced VAD...")
        engine.initialize_model()
        
        print("Starting capture...")
        system_capture.start_capture()
        
        print("Setting up transcription...")
        engine.set_audio_sources(system_capture=system_capture)
        engine.set_callbacks(system_callback=on_transcription)
        
        print("Starting transcription processing...")
        engine.start_processing()
        
        print("\nListening for 20 seconds... Play some audio or speak near your speakers!")
        print("(The system captures audio playing through your speakers)")
        print("Note: Processing now uses 2-second chunks with advanced VAD")
        
        for i in range(20):
            time.sleep(1)
            if i % 5 == 4:  # Every 5 seconds
                stats = engine.get_statistics()
                vad_status = "enabled" if stats.get("vad_enabled") else "fallback"
                print(f"Still listening... {20-i-1}s remaining (VAD: {vad_status})")
        
        print(f"\nTest complete! Received {transcription_count} transcriptions.")
        
        if transcription_count == 0:
            print("No transcriptions received. Possible reasons:")
            print("1. No audio is playing through your speakers")
            print("2. Audio volume is too low")
            print("3. Audio doesn't contain clear speech")
            print("4. Advanced VAD is being too strict (check logs)")
        
    finally:
        print("\nStopping...")
        engine.stop_processing()
        system_capture.stop_capture()
        
        # Get final stats
        stats = engine.get_statistics()
        print(f"Final stats: {stats}")

if __name__ == "__main__":
    test_improved_transcription()