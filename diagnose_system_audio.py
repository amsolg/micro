"""Diagnostic tool for system audio capture capabilities."""

import sys
import time
from datetime import datetime

try:
    import pyaudiowpatch as pyaudio
    print("[OK] PyAudioWPatch is installed")
except ImportError:
    print("[ERROR] PyAudioWPatch is NOT installed")
    print("  Please install with: pip install PyAudioWPatch")
    sys.exit(1)


def list_all_devices():
    """List all audio devices including loopback devices."""
    print("\n=== All Audio Devices ===")
    
    p = pyaudio.PyAudio()
    
    # Get default devices
    try:
        default_input = p.get_default_input_device_info()
        print(f"\nDefault Input Device: {default_input['name']} (index {default_input['index']})")
    except Exception as e:
        print(f"\nDefault Input Device: Not found ({e})")
        
    try:
        default_output = p.get_default_output_device_info()
        print(f"Default Output Device: {default_output['name']} (index {default_output['index']})")
    except Exception as e:
        print(f"Default Output Device: Not found ({e})")
    
    # List all devices
    print(f"\nTotal devices found: {p.get_device_count()}")
    print("-" * 80)
    
    loopback_devices = []
    
    for i in range(p.get_device_count()):
        try:
            info = p.get_device_info_by_index(i)
            device_type = []
            
            if info['maxInputChannels'] > 0:
                device_type.append("INPUT")
            if info['maxOutputChannels'] > 0:
                device_type.append("OUTPUT")
            if info.get('isLoopbackDevice', False):
                device_type.append("LOOPBACK")
                loopback_devices.append(info)
                
            print(f"\nDevice {i}: {info['name']}")
            print(f"  Type: {', '.join(device_type)}")
            print(f"  Host API: {p.get_host_api_info_by_index(info['hostApi'])['name']}")
            print(f"  Channels: {info['maxInputChannels']} in, {info['maxOutputChannels']} out")
            print(f"  Sample Rate: {info['defaultSampleRate']:.0f} Hz")
            
            if info.get('isLoopbackDevice', False):
                print("  *** This is a WASAPI loopback device ***")
                
        except Exception as e:
            print(f"\nDevice {i}: Error reading device info - {e}")
    
    p.terminate()
    
    return loopback_devices


def test_loopback_capture(device_info, duration=3):
    """Test capturing from a loopback device."""
    print(f"\n=== Testing Loopback Capture ===")
    print(f"Device: {device_info['name']}")
    print(f"Duration: {duration} seconds")
    print("\nMake sure some audio is playing (music, video, etc.)")
    print("Starting capture in 3 seconds...")
    
    for i in range(3, 0, -1):
        print(f"  {i}...")
        time.sleep(1)
    
    p = pyaudio.PyAudio()
    
    # Use device's native settings
    channels = device_info['maxInputChannels']
    rate = int(device_info['defaultSampleRate'])
    chunk_size = 1024
    format = pyaudio.paInt16
    
    print(f"\nCapture settings: {channels} channels, {rate} Hz, {chunk_size} frames/chunk")
    
    try:
        stream = p.open(
            format=format,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=device_info['index'],
            frames_per_buffer=chunk_size
        )
        
        print("Capturing...")
        frames = []
        chunks_captured = 0
        start_time = time.time()
        
        while time.time() - start_time < duration:
            try:
                data = stream.read(chunk_size, exception_on_overflow=False)
                frames.append(data)
                chunks_captured += 1
                
                # Show progress
                if chunks_captured % 10 == 0:
                    elapsed = time.time() - start_time
                    print(f"  Captured {chunks_captured} chunks ({elapsed:.1f}s)")
                    
            except Exception as e:
                print(f"  Error reading chunk: {e}")
                
        stream.stop_stream()
        stream.close()
        
        total_frames = len(frames)
        total_bytes = sum(len(f) for f in frames)
        
        print(f"\nCapture complete!")
        print(f"  Total chunks: {total_frames}")
        print(f"  Total data: {total_bytes:,} bytes")
        print(f"  Average chunk size: {total_bytes / total_frames:.0f} bytes")
        print(f"  Data rate: {total_bytes / duration / 1024:.1f} KB/s")
        
        # Check if we got silence
        all_silence = all(
            all(b == 0 for b in frame)
            for frame in frames[:10]  # Check first 10 frames
        )
        
        if all_silence:
            print("\n[WARNING] Captured audio appears to be silence!")
            print("  Make sure audio is playing through your speakers/headphones")
        else:
            print("\n[OK] Successfully captured non-silent audio!")
            
    except Exception as e:
        print(f"\n[ERROR] Failed to capture: {e}")
        
    finally:
        p.terminate()


def main():
    """Run system audio diagnostics."""
    print("=== System Audio Capture Diagnostics ===")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Platform: {sys.platform}")
    
    # List devices
    loopback_devices = list_all_devices()
    
    if not loopback_devices:
        print("\n[ERROR] No WASAPI loopback devices found!")
        print("\nPossible issues:")
        print("  1. PyAudioWPatch not properly installed")
        print("  2. Running on non-Windows platform")
        print("  3. Windows audio drivers issue")
        print("\nTry reinstalling PyAudioWPatch:")
        print("  pip uninstall pyaudiowpatch pyaudio")
        print("  pip install pyaudiowpatch")
        return
        
    print(f"\n[OK] Found {len(loopback_devices)} loopback device(s)")
    
    # Test capture from first loopback device
    if loopback_devices:
        device = loopback_devices[0]
        
        print(f"\nWill test with: {device['name']}")
        input("\nPress Enter to start capture test...")
        
        test_loopback_capture(device)
        
    print("\n=== Diagnostics Complete ===")


if __name__ == "__main__":
    main()