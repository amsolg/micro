#!/usr/bin/env python3
"""Simple test to check if transcription engine works at all."""

import numpy as np
from faster_whisper import WhisperModel

print("Testing faster-whisper directly...")

# Create a simple test audio signal
sample_rate = 16000
duration = 2  # seconds

# Generate a simple sine wave (not speech, but should produce some output)
t = np.linspace(0, duration, sample_rate * duration)
frequency = 440  # A4 note
audio = np.sin(2 * np.pi * frequency * t) * 0.5

print(f"Audio shape: {audio.shape}")
print(f"Audio range: [{audio.min():.3f}, {audio.max():.3f}]")

# Load model
print("\nLoading model...")
model = WhisperModel("base.en", device="cpu", compute_type="int8")

# Transcribe
print("Transcribing...")
segments, info = model.transcribe(audio, language="en")

# Show results
print(f"\nDetected language: {info.language} (probability: {info.language_probability:.2f})")
print(f"Duration: {info.duration:.1f}s")

segments_list = list(segments)
print(f"\nGot {len(segments_list)} segments:")
for i, segment in enumerate(segments_list):
    print(f"  [{segment.start:.2f}s -> {segment.end:.2f}s] {segment.text}")

if len(segments_list) == 0:
    print("\nNo segments detected. This might mean:")
    print("1. The audio is too quiet")
    print("2. The audio doesn't contain speech") 
    print("3. VAD is filtering everything out")
    
    # Try again without VAD
    print("\nTrying without VAD filter...")
    segments, info = model.transcribe(audio, language="en", vad_filter=False)
    segments_list = list(segments)
    print(f"Got {len(segments_list)} segments without VAD")
    for segment in segments_list[:5]:  # Show first 5
        print(f"  [{segment.start:.2f}s -> {segment.end:.2f}s] {segment.text}")