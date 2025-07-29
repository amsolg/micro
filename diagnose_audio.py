#!/usr/bin/env python3
"""
Diagnostic script to test microphone availability and PyAudio functionality.
"""

import sys
import traceback

def test_pyaudio_installation():
    """Test if PyAudio is properly installed."""
    print("=== Testing PyAudio Installation ===")
    try:
        import pyaudio
        print("✓ PyAudio imported successfully")
        print(f"  PyAudio version: {pyaudio.__version__ if hasattr(pyaudio, '__version__') else 'Unknown'}")
        return True
    except ImportError as e:
        print(f"✗ PyAudio import failed: {e}")
        return False
    except Exception as e:
        print(f"✗ PyAudio error: {e}")
        return False


def test_pyaudio_initialization():
    """Test PyAudio initialization."""
    print("\n=== Testing PyAudio Initialization ===")
    try:
        import pyaudio
        pa = pyaudio.PyAudio()
        print("✓ PyAudio initialized successfully")
        
        # Get device count
        device_count = pa.get_device_count()
        print(f"  Found {device_count} audio devices")
        
        # List input devices
        input_devices = []
        for i in range(device_count):
            try:
                device_info = pa.get_device_info_by_index(i)
                if device_info['maxInputChannels'] > 0:
                    input_devices.append((i, device_info))
                    print(f"  Input device {i}: {device_info['name']} "
                          f"(channels: {device_info['maxInputChannels']}, "
                          f"rate: {device_info['defaultSampleRate']})")
            except Exception as e:
                print(f"  Error getting device {i} info: {e}")
        
        # Test default input device
        try:
            default_input = pa.get_default_input_device_info()
            print(f"  Default input device: {default_input['name']}")
        except Exception as e:
            print(f"  No default input device: {e}")
        
        pa.terminate()
        return len(input_devices) > 0, input_devices
        
    except Exception as e:
        print(f"✗ PyAudio initialization failed: {e}")
        traceback.print_exc()
        return False, []


def test_microphone_stream():
    """Test opening a microphone stream."""
    print("\n=== Testing Microphone Stream ===")
    try:
        import pyaudio
        
        pa = pyaudio.PyAudio()
        
        # Try to open a stream
        stream = pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=44100,
            input=True,
            frames_per_buffer=1024
        )
        
        print("✓ Microphone stream opened successfully")
        
        # Try to read some data
        try:
            data = stream.read(1024, exception_on_overflow=False)
            print(f"✓ Successfully read {len(data)} bytes of audio data")
            
            # Check if data contains actual audio (not just zeros)
            non_zero_bytes = sum(1 for b in data if b != 0)
            print(f"  Non-zero bytes: {non_zero_bytes}/{len(data)} ({non_zero_bytes/len(data)*100:.1f}%)")
            
        except Exception as e:
            print(f"✗ Failed to read audio data: {e}")
        
        stream.stop_stream()
        stream.close()
        pa.terminate()
        
        print("✓ Stream closed successfully")
        return True
        
    except Exception as e:
        print(f"✗ Stream test failed: {e}")
        traceback.print_exc()
        return False


def test_audio_assistant_import():
    """Test importing our audio assistant modules."""
    print("\n=== Testing Audio Assistant Import ===")
    try:
        from src.audio_assistant.audio import AudioConfig, MicrophoneCapture
        print("✓ AudioConfig and MicrophoneCapture imported successfully")
        
        # Test config creation
        config = AudioConfig()
        print(f"✓ Default config created: {config.sample_rate}Hz, {config.channels}ch, {config.format_bits}bit")
        
        return True
        
    except Exception as e:
        print(f"✗ Import failed: {e}")
        traceback.print_exc()
        return False


def test_microphone_capture_basic():
    """Test basic MicrophoneCapture functionality."""
    print("\n=== Testing MicrophoneCapture Basic ===")
    try:
        from src.audio_assistant.audio import AudioConfig, MicrophoneCapture
        
        config = AudioConfig(
            sample_rate=44100,
            channels=1,
            format_bits=16,
            chunk_size=1024,
            max_queue_size=10
        )
        
        capture = MicrophoneCapture(config)
        print("✓ MicrophoneCapture created successfully")
        
        # Test start/stop without actual capture
        try:
            capture.start_capture()
            print("✓ Capture started successfully")
            
            import time
            time.sleep(0.5)  # Brief pause
            
            if capture.is_capturing():
                print("✓ Capture is running")
                
                # Try to get one chunk
                try:
                    queue = capture.get_audio_queue()
                    chunk = queue.get(timeout=2.0)
                    print(f"✓ Got audio chunk: {len(chunk)} bytes")
                    
                    # Check for actual audio data
                    non_zero_bytes = sum(1 for b in chunk if b != 0)
                    print(f"  Non-zero bytes: {non_zero_bytes}/{len(chunk)} ({non_zero_bytes/len(chunk)*100:.1f}%)")
                    
                except Exception as e:
                    print(f"✗ Failed to get audio chunk: {e}")
            else:
                print("✗ Capture not running")
            
            capture.stop_capture()
            print("✓ Capture stopped successfully")
            
        except Exception as e:
            print(f"✗ Capture start/stop failed: {e}")
            traceback.print_exc()
            try:
                capture.stop_capture()
            except:
                pass
        
        return True
        
    except Exception as e:
        print(f"✗ MicrophoneCapture test failed: {e}")
        traceback.print_exc()
        return False


def main():
    """Run all diagnostic tests."""
    print("Microphone Audio Capture Diagnostics")
    print("=" * 50)
    
    all_passed = True
    
    # Test 1: PyAudio installation
    if not test_pyaudio_installation():
        all_passed = False
        print("\n! PyAudio is not properly installed. Try: pip install pyaudio")
        return
    
    # Test 2: PyAudio initialization
    has_devices, devices = test_pyaudio_initialization()
    if not has_devices:
        all_passed = False
        print("\n! No input devices found. Check your microphone connection.")
        return
    
    # Test 3: Basic microphone stream
    if not test_microphone_stream():
        all_passed = False
        print("\n! Basic microphone stream failed.")
    
    # Test 4: Audio assistant import
    if not test_audio_assistant_import():
        all_passed = False
        print("\n! Audio assistant module import failed.")
        return
    
    # Test 5: MicrophoneCapture functionality
    if not test_microphone_capture_basic():
        all_passed = False
        print("\n! MicrophoneCapture functionality failed.")
    
    print("\n" + "=" * 50)
    if all_passed:
        print("✓ All diagnostic tests passed! Your microphone capture should work.")
    else:
        print("✗ Some tests failed. Check the errors above.")
    
    print("\nNext steps:")
    print("1. Make sure your microphone is connected and working")
    print("2. Check Windows privacy settings for microphone access")
    print("3. Try running: python test_microphone_simple.py")


if __name__ == "__main__":
    main()