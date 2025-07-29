#!/usr/bin/env python3
"""Play a test tone to verify audio capture and transcription."""

import numpy as np
import pyaudio
import time
import threading

def play_test_tone(duration=5, frequency=440):
    """Play a test tone for the specified duration."""
    p = pyaudio.PyAudio()
    
    # Audio parameters
    sample_rate = 44100
    channels = 2
    
    # Generate sine wave
    t = np.linspace(0, duration, int(sample_rate * duration), False)
    tone = np.sin(frequency * 2 * np.pi * t) * 0.5
    
    # Stereo
    stereo_tone = np.column_stack((tone, tone))
    audio_data = (stereo_tone * 32767).astype(np.int16).tobytes()
    
    # Open stream
    stream = p.open(format=pyaudio.paInt16,
                    channels=channels,
                    rate=sample_rate,
                    output=True)
    
    print(f"Playing {frequency}Hz tone for {duration} seconds...")
    stream.write(audio_data)
    
    stream.stop_stream()
    stream.close()
    p.terminate()
    print("Tone playback complete.")

if __name__ == "__main__":
    print("This will play a test tone through your speakers.")
    print("Make sure your volume is at a reasonable level.")
    input("Press Enter to start...")
    
    # Play tone in background
    tone_thread = threading.Thread(target=play_test_tone, args=(5, 440))
    tone_thread.start()
    
    # Also run debug_transcription
    from debug_transcription import debug_transcription
    debug_transcription()
    
    tone_thread.join()