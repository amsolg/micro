"""Test script for system audio capture functionality."""

import queue
import sys
import time
import threading
from datetime import datetime

from src.audio_assistant.audio import AudioConfig, SystemAudioCapture


def format_bytes(bytes_val):
    """Format bytes in human-readable form."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.2f} TB"


def audio_monitor(capture, duration=10):
    """Monitor audio capture for a specified duration."""
    print(f"\n=== System Audio Monitor ===")
    print(f"Monitoring for {duration} seconds...")
    print("Play some audio (music, video, etc.) to test capture")
    print("-" * 50)
    
    audio_queue = capture.get_audio_queue()
    chunks_received = 0
    total_bytes = 0
    start_time = time.time()
    last_update = start_time
    
    # Monitor thread
    monitoring = True
    
    def monitor_loop():
        nonlocal chunks_received, total_bytes, last_update
        
        while monitoring:
            try:
                # Get audio chunk (non-blocking)
                chunk = audio_queue.get(timeout=0.1)
                chunks_received += 1
                total_bytes += len(chunk)
                
                # Update display every second
                current_time = time.time()
                if current_time - last_update >= 1.0:
                    elapsed = current_time - start_time
                    rate = total_bytes / elapsed if elapsed > 0 else 0
                    
                    print(f"\r[{elapsed:5.1f}s] Chunks: {chunks_received:4d} | "
                          f"Data: {format_bytes(total_bytes)} | "
                          f"Rate: {format_bytes(rate)}/s | "
                          f"Queue: {audio_queue.qsize():3d}/{capture.config.max_queue_size}",
                          end='', flush=True)
                    
                    last_update = current_time
                    
            except queue.Empty:
                continue
            except Exception as e:
                print(f"\nError in monitor: {e}")
                break
                
    # Start monitoring
    monitor_thread = threading.Thread(target=monitor_loop)
    monitor_thread.start()
    
    # Wait for duration
    time.sleep(duration)
    monitoring = False
    monitor_thread.join()
    
    # Final stats
    elapsed = time.time() - start_time
    avg_rate = total_bytes / elapsed if elapsed > 0 else 0
    
    print(f"\n\n=== Capture Statistics ===")
    print(f"Duration: {elapsed:.1f} seconds")
    print(f"Total chunks: {chunks_received}")
    print(f"Total data: {format_bytes(total_bytes)}")
    print(f"Average rate: {format_bytes(avg_rate)}/s")
    
    if chunks_received == 0:
        print("\n[WARNING]  No audio was captured!")
        print("Possible issues:")
        print("  - No audio is playing through the system")
        print("  - Wrong audio device selected")
        print("  - WASAPI loopback not working properly")
    else:
        print(f"\n[OK] Successfully captured system audio!")


def main():
    """Test system audio capture."""
    print("=== System Audio Capture Test ===")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Create configuration
    config = AudioConfig(
        sample_rate=48000,
        channels=2,
        format_bits=16,
        chunk_size=2048,
        max_queue_size=100
    )
    
    print("\nAudio Configuration:")
    print(f"  Sample Rate: {config.sample_rate} Hz")
    print(f"  Channels: {config.channels}")
    print(f"  Format: {config.format_bits}-bit")
    print(f"  Chunk Size: {config.chunk_size} frames")
    print(f"  Queue Size: {config.max_queue_size} chunks")
    
    try:
        # Create capture instance
        print("\nInitializing system audio capture...")
        capture = SystemAudioCapture(config)
        
        # Start capture
        print("Starting capture...")
        capture.start_capture()
        
        if capture.is_capturing():
            print("[OK] Capture started successfully!")
            
            # Monitor audio
            audio_monitor(capture, duration=10)
            
        else:
            print("[ERROR] Failed to start capture")
            
    except Exception as e:
        print(f"\n[ERROR] Error: {e}")
        import traceback
        traceback.print_exc()
        
    finally:
        # Clean up
        if 'capture' in locals():
            print("\nStopping capture...")
            capture.stop_capture()
            print("[OK] Capture stopped")
            
    print("\n=== Test Complete ===")


if __name__ == "__main__":
    main()