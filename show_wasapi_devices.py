"""Display all WASAPI loopback devices available on the system."""

import sys

try:
    import pyaudiowpatch as pyaudio
except ImportError:
    print("PyAudioWPatch not installed. Please run:")
    print("  pip install PyAudioWPatch")
    sys.exit(1)


def main():
    """Show all WASAPI devices with detailed information."""
    print("=== WASAPI Device Information ===\n")
    
    p = pyaudio.PyAudio()
    
    # Count device types
    input_devices = 0
    output_devices = 0
    loopback_devices = 0
    
    print("Scanning audio devices...\n")
    
    for i in range(p.get_device_count()):
        try:
            info = p.get_device_info_by_index(i)
            
            # Count device types
            if info['maxInputChannels'] > 0:
                input_devices += 1
            if info['maxOutputChannels'] > 0:
                output_devices += 1
            if info.get('isLoopbackDevice', False):
                loopback_devices += 1
                
                # Show loopback devices in detail
                print(f"LOOPBACK DEVICE #{i}")
                print(f"  Name: {info['name']}")
                print(f"  Host API: {p.get_host_api_info_by_index(info['hostApi'])['name']}")
                print(f"  Channels: {info['maxInputChannels']}")
                print(f"  Sample Rate: {info['defaultSampleRate']:.0f} Hz")
                print(f"  Low Latency: {info['defaultLowInputLatency']*1000:.1f} ms")
                print(f"  High Latency: {info['defaultHighInputLatency']*1000:.1f} ms")
                print()
                
        except Exception as e:
            print(f"Error reading device {i}: {e}")
    
    p.terminate()
    
    # Summary
    print("\n=== Summary ===")
    print(f"Total devices: {p.get_device_count()}")
    print(f"Input devices: {input_devices}")
    print(f"Output devices: {output_devices}")
    print(f"Loopback devices: {loopback_devices}")
    
    if loopback_devices == 0:
        print("\n[WARNING]  No WASAPI loopback devices found!")
        print("\nTroubleshooting:")
        print("1. Make sure you're running on Windows")
        print("2. Try reinstalling PyAudioWPatch:")
        print("   pip uninstall pyaudiowpatch pyaudio")
        print("   pip install pyaudiowpatch")
        print("3. Check Windows audio service is running")
        print("4. Update audio drivers")
    else:
        print(f"\n[OK] Found {loopback_devices} WASAPI loopback device(s)")
        print("  These can capture system audio output")


if __name__ == "__main__":
    main()