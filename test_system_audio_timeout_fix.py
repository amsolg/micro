#!/usr/bin/env python3
"""Test script to verify WASAPI loopback timeout fix works correctly."""

import logging
import time
import threading
from src.audio_assistant.audio.config import AudioConfig
from src.audio_assistant.audio.system import SystemAudioCapture

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_timeout_fix():
    """Test that system audio capture handles timeouts correctly when no audio is playing."""
    print("Testing WASAPI loopback timeout fix...")
    
    # Create audio config
    config = AudioConfig()
    
    # Create system audio capture
    capture = SystemAudioCapture(config)
    
    try:
        print("Starting capture (this should no longer hang)...")
        capture.start_capture()
        
        print("Capture started! Collecting data for 5 seconds...")
        start_time = time.time()
        chunks_received = 0
        silence_chunks = 0
        
        # Collect data for 5 seconds
        while time.time() - start_time < 5.0:
            try:
                # Try to get audio data with a short timeout
                audio_data = capture.get_audio_queue().get(timeout=1.0)
                chunks_received += 1
                
                # Check if it's silence (all zeros)
                if all(byte == 0 for byte in audio_data):
                    silence_chunks += 1
                    
                if chunks_received % 10 == 0:
                    print(f"Received {chunks_received} chunks ({silence_chunks} silence)")
                    
            except Exception as e:
                print(f"Error getting audio data: {e}")
                break
        
        print(f"\nTest Results:")
        print(f"- Total chunks received: {chunks_received}")
        print(f"- Silence chunks: {silence_chunks}")
        print(f"- Data chunks: {chunks_received - silence_chunks}")
        
        if chunks_received > 0:
            print("✅ SUCCESS: System audio capture is working with timeout fix!")
            if silence_chunks > 0:
                print("✅ SUCCESS: Silence generation is working when no audio is playing!")
        else:
            print("❌ FAILED: No audio chunks received")
            
    except Exception as e:
        print(f"❌ FAILED: Error during test: {e}")
    finally:
        print("Stopping capture...")
        capture.stop_capture()
        print("Test completed.")

if __name__ == "__main__":
    test_timeout_fix()