"""Main window implementation for the Micro audio assistant UI."""

import logging
import queue
import threading
import time
import struct
from typing import Dict, List, Optional, Callable
from collections import deque

import dearpygui.dearpygui as dpg
import pyaudio

from ..audio import AudioConfig, MicrophoneCapture, SystemAudioCapture
from ..audio.level_analyzer import AudioLevelAnalyzer
from ..transcription import TranscriptionEngine, TranscriptionSegment, TranscriptionConfig


logger = logging.getLogger(__name__)


class MicroAudioUI:
    """Main UI application for real-time audio monitoring and control."""
    
    def __init__(self):
        """Initialize the UI application."""
        self.is_running = False
        self.update_thread: Optional[threading.Thread] = None
        
        # Audio capture instances
        self.mic_capture: Optional[MicrophoneCapture] = None
        self.system_capture: Optional[SystemAudioCapture] = None
        
        # Transcription engine
        self.transcription_engine: Optional[TranscriptionEngine] = None
        self.transcription_active = False
        
        # Queue for thread-safe UI updates from transcription callbacks
        self.ui_update_queue: queue.Queue = queue.Queue()
        
        # Audio data storage for visualization (5 seconds at 44.1kHz)
        self.mic_audio_data = deque(maxlen=22050)  # 5 seconds at 44.1kHz (~44KB)
        self.system_audio_data = deque(maxlen=22050)
        
        # UI state
        self.mic_active = False
        self.system_active = False
        self.available_devices = []
        self.selected_mic_device = None
        self.selected_system_device = None
        
        # Statistics
        self.mic_stats = {
            'chunks_processed': 0,
            'bytes_processed': 0,
            'max_amplitude': 0,
            'current_level': 0,
            'start_time': None
        }
        self.system_stats = self.mic_stats.copy()
        
        # UI creation state
        self.layout_created = False
        
        # Initialize Dear PyGui
        self._setup_dpg()
        
    def _setup_dpg(self):
        """Initialize Dear PyGui context and configuration."""
        dpg.create_context()
        
        # Configure viewport
        dpg.create_viewport(
            title="Micro Audio Assistant - Real-time Monitor",
            width=1400,
            height=1100,
            min_width=1200,
            min_height=1000
        )
        
        # Set theme
        self._setup_theme()
        
    def _setup_theme(self):
        """Configure the UI theme and styling."""
        with dpg.theme() as global_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (20, 20, 25, 255))
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (30, 30, 35, 255))
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, (40, 40, 45, 255))
                dpg.add_theme_color(dpg.mvThemeCol_Button, (60, 60, 70, 255))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (70, 70, 80, 255))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (80, 80, 90, 255))
                dpg.add_theme_color(dpg.mvThemeCol_Text, (255, 255, 255, 255))
                dpg.add_theme_color(dpg.mvThemeCol_CheckMark, (0, 255, 100, 255))
                
        dpg.bind_theme(global_theme)
        
    def create_layout(self):
        """Create the main 3x4 grid layout."""
        # Check if layout already exists
        if self.layout_created or dpg.does_item_exist("main_window"):
            return  # Layout already created
            
        with dpg.window(label="Micro Audio Monitor", tag="main_window", no_close=True):
            
            # Header with title and status
            with dpg.group(horizontal=True):
                dpg.add_text(">> Micro Audio Assistant", color=(100, 200, 255))
                dpg.add_spacer(width=50)
                dpg.add_text("Status:", color=(200, 200, 200))
                dpg.add_text("Ready", tag="status_text", color=(100, 255, 100))
            
            dpg.add_separator()
            dpg.add_spacer(height=10)
            
            # Column headers
            with dpg.group(horizontal=True):
                with dpg.child_window(width=450, height=30, border=False):
                    dpg.add_text("MIC: MICROPHONE PIPELINE", color=(100, 255, 150))
                with dpg.child_window(width=450, height=30, border=False):
                    dpg.add_text("SYS: SYSTEM AUDIO PIPELINE", color=(255, 150, 100))
                with dpg.child_window(width=450, height=30, border=False):
                    dpg.add_text("CTL: CONTROLS & SETTINGS", color=(255, 255, 100))
            
            # Row 1: Live Audio Visualization
            with dpg.group(horizontal=True, tag="row1"):
                self._create_audio_visualizer("mic", "Microphone Audio Levels")
                self._create_audio_visualizer("system", "System Audio Levels") 
                self._create_control_panel("device", "Device Selection & Control")
            
            # Row 2: Raw Transcription
            with dpg.group(horizontal=True, tag="row2"):
                self._create_transcript_display("mic_raw", "Raw Microphone Transcript")
                self._create_transcript_display("system_raw", "Raw System Audio Transcript")
                self._create_control_panel("transcription", "Transcription Settings")
            
            # Row 3: Refined Transcription  
            with dpg.group(horizontal=True, tag="row3"):
                self._create_transcript_display("mic_refined", "Refined Microphone Transcript")
                self._create_transcript_display("system_refined", "Refined System Audio Transcript")
                self._create_control_panel("processing", "Processing Controls")
            
            # Row 4: Intent Detection
            with dpg.group(horizontal=True, tag="row4"):
                self._create_intent_display("mic_intent", "Microphone Intent Detection")
                self._create_intent_display("system_intent", "System Audio Intent Detection")
                self._create_control_panel("status", "System Status & Logs")
        
        # Set main window as primary
        dpg.set_primary_window("main_window", True)
        
        # Mark layout as created
        self.layout_created = True
        
    def _create_audio_visualizer(self, source: str, title: str):
        """Create audio visualization panel."""
        with dpg.child_window(width=450, height=360, border=True, tag=f"{source}_audio_panel"):
            dpg.add_text(title, color=(200, 200, 255))
            dpg.add_separator()
            
            # Audio level bars
            with dpg.group(horizontal=True):
                dpg.add_text("Level:")
                dpg.add_progress_bar(
                    default_value=0.0,
                    width=300,
                    tag=f"{source}_level_bar",
                    overlay="0%"
                )
            
            with dpg.group(horizontal=True):
                dpg.add_text("Peak: ")
                dpg.add_progress_bar(
                    default_value=0.0,
                    width=300,
                    tag=f"{source}_peak_bar",
                    overlay="0%"
                )
            
            # Statistics
            dpg.add_spacer(height=5)
            dpg.add_text("Statistics:", color=(180, 180, 180))
            dpg.add_text("Chunks: 0", tag=f"{source}_chunks_text")
            dpg.add_text("Total: 0 bytes", tag=f"{source}_bytes_text") 
            dpg.add_text("Rate: 0 B/s", tag=f"{source}_rate_text")
            dpg.add_text("Queue: 0/300", tag=f"{source}_queue_text", color=(255, 200, 150))
            dpg.add_text("Blocks: 0/100", tag=f"{source}_blocks_text", color=(150, 255, 150))
            
            # Simple waveform plot
            with dpg.plot(label="Audio Waveform", height=150, width=420, tag=f"{source}_plot"):
                dpg.add_plot_axis(dpg.mvXAxis, label="Time", tag=f"{source}_plot_x")
                dpg.add_plot_axis(dpg.mvYAxis, label="Amplitude", tag=f"{source}_plot_y")
                dpg.add_line_series([], [], label="Waveform", tag=f"{source}_waveform", parent=f"{source}_plot_y")
            
    def _create_transcript_display(self, tag: str, title: str):
        """Create transcript display panel."""
        with dpg.child_window(width=450, height=180, border=True, tag=f"{tag}_panel"):
            dpg.add_text(title, color=(200, 255, 200))
            dpg.add_separator()
            
            # Transcript text area
            dpg.add_input_text(
                multiline=True,
                readonly=True,
                width=430,
                height=120,
                tag=f"{tag}_text",
                default_value="[Waiting for transcription...]"
            )
            
            # Status info
            with dpg.group(horizontal=True):
                dpg.add_text("Words: 0", tag=f"{tag}_words")
                dpg.add_spacer(width=20)
                dpg.add_text("Confidence: N/A", tag=f"{tag}_confidence")
                
    def _create_intent_display(self, tag: str, title: str):
        """Create intent detection display panel.""" 
        with dpg.child_window(width=450, height=180, border=True, tag=f"{tag}_panel"):
            dpg.add_text(title, color=(255, 200, 200))
            dpg.add_separator()
            
            # Intent information
            dpg.add_text("Detected Intent:", color=(200, 200, 200))
            dpg.add_text("None", tag=f"{tag}_intent", color=(255, 255, 100))
            
            dpg.add_text("Function Call:", color=(200, 200, 200))
            dpg.add_input_text(
                multiline=True,
                readonly=True,
                width=430,
                height=80,
                tag=f"{tag}_function",
                default_value="[No function calls detected]"
            )
            
            dpg.add_text("Confidence: N/A", tag=f"{tag}_intent_confidence")
    
    def _create_control_panel(self, panel_type: str, title: str):
        """Create control panel based on type."""
        height = 360 if panel_type == "device" else 180
        with dpg.child_window(width=450, height=height, border=True, tag=f"{panel_type}_panel"):
            dpg.add_text(title, color=(255, 255, 200))
            dpg.add_separator()
            
            if panel_type == "device":
                self._create_device_controls()
            elif panel_type == "transcription":
                self._create_transcription_controls()
            elif panel_type == "processing":
                self._create_processing_controls()
            elif panel_type == "status":
                self._create_status_panel()
    
    def _create_device_controls(self):
        """Create device selection and capture controls."""
        # Microphone section
        dpg.add_text(">> Microphone Control", color=(150, 255, 150))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Device:")
            dpg.add_combo(
                items=["Loading devices..."],
                default_value="Loading devices...",
                width=200,
                tag="mic_device_combo",
                callback=self._on_mic_device_changed
            )
        
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Start Capture",
                tag="mic_start_btn",
                callback=self._start_mic_capture,
                width=100
            )
            dpg.add_button(
                label="Stop Capture", 
                tag="mic_stop_btn",
                callback=self._stop_mic_capture,
                width=100,
                enabled=False
            )
        
        dpg.add_spacer(height=10)
        
        # System audio section
        dpg.add_text(">> System Audio Control", color=(255, 150, 150))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Device:")
            dpg.add_combo(
                items=["WASAPI Loopback (Auto-detect)"],
                default_value="WASAPI Loopback (Auto-detect)",
                width=200,
                tag="system_device_combo"
            )
        
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Start Capture",
                tag="system_start_btn",
                callback=self._start_system_capture,
                width=100
            )
            dpg.add_button(
                label="Stop Capture",
                tag="system_stop_btn", 
                callback=self._stop_system_capture,
                width=100,
                enabled=False
            )
        
        # Audio settings
        dpg.add_spacer(height=5)
        dpg.add_text("Settings:", color=(200, 200, 200))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Sample Rate:")
            dpg.add_combo(
                items=["22050", "44100", "48000"],
                default_value="44100",
                width=100,
                tag="sample_rate_combo"
            )
    
    def _create_transcription_controls(self):
        """Create transcription settings controls."""
        dpg.add_text("Model Settings:", color=(200, 200, 200))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Model Size:")
            dpg.add_combo(
                items=[
                    "tiny.en", "base", "small", "medium.en", 
                    "large-v1", "large-v2", "large-v3",
                    "distil-large-v2", "distil-large-v3"
                ],
                default_value="distil-large-v3",
                width=150,
                tag="model_size_combo"
            )
        
        with dpg.group(horizontal=True):
            dpg.add_text("Device:")
            dpg.add_combo(
                items=["auto", "cpu", "cuda"],
                default_value="cpu", 
                width=150,
                tag="transcription_device_combo"
            )
        
        dpg.add_checkbox(label="Enable VAD", tag="vad_checkbox", default_value=False)
        dpg.add_checkbox(label="Real-time Mode", tag="realtime_mode_checkbox", default_value=True)
        
        # Transcription control buttons
        dpg.add_spacer(height=10)
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Start Transcription",
                tag="transcription_start_btn",
                callback=self._start_transcription,
                width=120
            )
            dpg.add_button(
                label="Stop Transcription",
                tag="transcription_stop_btn", 
                callback=self._stop_transcription,
                width=120,
                enabled=False
            )
        
    def _create_processing_controls(self):
        """Create processing pipeline controls."""
        dpg.add_text("Processing Options:", color=(200, 200, 200))
        
        dpg.add_checkbox(label="Real-time Processing", tag="realtime_checkbox", default_value=True)
        dpg.add_checkbox(label="Text Cleaning", tag="cleaning_checkbox", default_value=True)  
        dpg.add_checkbox(label="Intent Detection", tag="intent_checkbox", default_value=True)
        
        with dpg.group(horizontal=True):
            dpg.add_text("Confidence Threshold:")
            dpg.add_slider_float(
                default_value=0.7,
                min_value=0.0,
                max_value=1.0,
                width=150,
                tag="confidence_slider"
            )
        
        # Audio level threshold control
        dpg.add_spacer(height=5)
        dpg.add_text("Audio Level Filtering:", color=(200, 200, 200))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Audio Threshold:")
            dpg.add_slider_float(
                default_value=1.0,  # 1.0% default
                min_value=0.0,
                max_value=5.0,
                width=150,
                tag="audio_threshold_slider",
                format="%.1f%%",
                callback=self._on_audio_threshold_changed
            )
        
        dpg.add_text("Only audio above threshold sent to transcription", 
                    color=(180, 180, 180), wrap=400)
        
    def _create_status_panel(self):
        """Create system status and logging panel."""
        dpg.add_text("System Status:", color=(200, 200, 200))
        
        with dpg.group(horizontal=True):
            dpg.add_text("CPU Usage:")
            dpg.add_text("N/A", tag="cpu_usage_text")
        
        with dpg.group(horizontal=True):
            dpg.add_text("Memory:")
            dpg.add_text("N/A", tag="memory_usage_text")
        
        with dpg.group(horizontal=True):
            dpg.add_text("Threads:")
            dpg.add_text("N/A", tag="thread_count_text")
        
        # Quick log display
        dpg.add_spacer(height=5)
        dpg.add_text("Recent Activity:", color=(200, 200, 200))
        dpg.add_input_text(
            multiline=True,
            readonly=True,
            width=430,
            height=80,
            tag="log_text",
            default_value="UI initialized successfully\nReady for audio capture"
        )
    
    def _load_audio_devices(self):
        """Load available audio devices."""
        try:
            pa = pyaudio.PyAudio()
            devices = []
            
            device_count = pa.get_device_count()
            for i in range(device_count):
                try:
                    device_info = pa.get_device_info_by_index(i)
                    if device_info['maxInputChannels'] > 0:
                        device_name = f"[{i}] {device_info['name']}"
                        devices.append(device_name)
                except:
                    continue
            
            pa.terminate()
            self.available_devices = devices
            
            # Update UI only if combo box exists
            if dpg.does_item_exist("mic_device_combo"):
                if devices:
                    dpg.configure_item("mic_device_combo", items=devices, default_value=devices[0])
                    self.selected_mic_device = 0  # Default to first device
                else:
                    dpg.configure_item("mic_device_combo", items=["No devices found"])
            else:
                # Store devices for later when UI is created
                pass
                
        except Exception as e:
            self._log(f"Error loading devices: {e}")
            if dpg.does_item_exist("mic_device_combo"):
                dpg.configure_item("mic_device_combo", items=["Error loading devices"])
    
    def _on_mic_device_changed(self, sender, app_data):
        """Handle microphone device selection change."""
        if app_data and app_data.startswith("["):
            # Extract device index from "[X] Device Name" format
            try:
                device_index = int(app_data.split("]")[0][1:])
                self.selected_mic_device = device_index
                self._log(f"Selected microphone device: {app_data}")
            except:
                self._log("Error parsing device selection")
    
    def _on_audio_threshold_changed(self, sender, app_data):
        """Handle audio threshold slider change."""
        try:
            # Convert percentage to decimal (1.0% -> 0.01)
            threshold_percent = float(app_data)
            threshold_decimal = threshold_percent / 100.0
            
            # Update the threshold in active captures
            if self.mic_capture and hasattr(self.mic_capture, '_config'):
                self.mic_capture._config.audio_level_threshold = threshold_decimal
            
            if self.system_capture and hasattr(self.system_capture, 'config'):
                self.system_capture.config.audio_level_threshold = threshold_decimal
            
            self._log(f"Audio threshold updated to {threshold_percent:.1f}% ({threshold_decimal:.3f})")
            
        except Exception as e:
            self._log(f"Error updating audio threshold: {e}")
    
    def _start_mic_capture(self):
        """Start microphone capture."""
        if self.mic_active:
            return
            
        try:
            # Create audio config
            sample_rate = int(dpg.get_value("sample_rate_combo"))
            config = AudioConfig(
                sample_rate=sample_rate,
                channels=1,
                format_bits=16,
                chunk_size=1024,
                input_device_index=self.selected_mic_device,
                max_queue_size=300  # Reduced for block-based processing
            )
            
            # Start capture
            self.mic_capture = MicrophoneCapture(config)
            self.mic_capture.start_capture()
            
            self.mic_active = True
            self.mic_stats['start_time'] = time.time()
            
            # Update UI
            dpg.configure_item("mic_start_btn", enabled=False)
            dpg.configure_item("mic_stop_btn", enabled=True)
            dpg.set_value("status_text", "Microphone Active")
            dpg.configure_item("status_text", color=(100, 255, 100))
            
            self._log("Microphone capture started")
            
        except Exception as e:
            self._log(f"Failed to start microphone: {e}")
            dpg.set_value("status_text", "Error")
            dpg.configure_item("status_text", color=(255, 100, 100))
    
    def _stop_mic_capture(self):
        """Stop microphone capture."""
        if not self.mic_active:
            return
            
        try:
            if self.mic_capture:
                self.mic_capture.stop_capture()
                self.mic_capture = None
            
            self.mic_active = False
            
            # Reset statistics but keep audio data for visualization
            self.mic_stats = {
                'chunks_processed': 0,
                'bytes_processed': 0,
                'max_amplitude': 0,
                'current_level': 0,
                'start_time': None
            }
            
            # Keep UI displays as-is to show last captured data
            
            # Update control UI
            dpg.configure_item("mic_start_btn", enabled=True)
            dpg.configure_item("mic_stop_btn", enabled=False)
            dpg.set_value("status_text", "Ready")
            dpg.configure_item("status_text", color=(100, 255, 100))
            
            self._log("Microphone capture stopped - data preserved")
            
        except Exception as e:
            self._log(f"Error stopping microphone: {e}")
    
    def _start_system_capture(self):
        """Start system audio capture."""
        if self.system_active:
            return
            
        try:
            # Create audio config for system audio (typically stereo)
            sample_rate = int(dpg.get_value("sample_rate_combo"))
            config = AudioConfig(
                sample_rate=sample_rate,
                channels=2,  # System audio is usually stereo
                format_bits=16,
                chunk_size=2048,  # Larger chunks for system audio
                max_queue_size=300  # Reduced for block-based processing
            )
            
            # Start capture
            self.system_capture = SystemAudioCapture(config)
            self.system_capture.start_capture()
            
            self.system_active = True
            self.system_stats['start_time'] = time.time()
            
            # Update UI
            dpg.configure_item("system_start_btn", enabled=False)
            dpg.configure_item("system_stop_btn", enabled=True)
            
            # Update status if mic isn't also active
            if not self.mic_active:
                dpg.set_value("status_text", "System Audio Active")
                dpg.configure_item("status_text", color=(255, 150, 100))
            else:
                dpg.set_value("status_text", "Both Sources Active")
                dpg.configure_item("status_text", color=(100, 255, 255))
            
            self._log("System audio capture started")
            
        except Exception as e:
            self._log(f"Failed to start system audio: {e}")
            dpg.set_value("status_text", "Error")
            dpg.configure_item("status_text", color=(255, 100, 100))
    
    def _stop_system_capture(self):
        """Stop system audio capture."""
        if not self.system_active:
            return
            
        try:
            if self.system_capture:
                self._log("Stopping system audio capture...")
                self.system_capture.stop_capture()
                self._log("System capture stopped, cleaning up...")
                self.system_capture = None
                self._log("System capture reference cleared")
            
            self.system_active = False
            
            # Reset statistics but keep audio data for visualization
            self.system_stats = {
                'chunks_processed': 0,
                'bytes_processed': 0,
                'max_amplitude': 0,
                'current_level': 0,
                'start_time': None
            }
            
            # Keep UI displays as-is to show last captured data
            
            # Update control UI
            dpg.configure_item("system_start_btn", enabled=True)
            dpg.configure_item("system_stop_btn", enabled=False)
            
            # Update status based on mic state
            if self.mic_active:
                dpg.set_value("status_text", "Microphone Active")
                dpg.configure_item("status_text", color=(100, 255, 100))
            else:
                dpg.set_value("status_text", "Ready")
                dpg.configure_item("status_text", color=(100, 255, 100))
            
            self._log("System audio capture stopped - data preserved")
            
        except Exception as e:
            import traceback
            self._log(f"Error stopping system audio: {e}")
            self._log(f"Traceback: {traceback.format_exc()}")
            # Don't re-raise the exception to prevent UI crash
    
    def _start_transcription(self):
        """Start transcription engine."""
        if self.transcription_active:
            return
        
        try:
            # Get transcription settings from UI
            model_size = dpg.get_value("model_size_combo")
            device = dpg.get_value("transcription_device_combo")
            vad_enabled = dpg.get_value("vad_checkbox")
            
            # Create transcription config
            transcription_config = TranscriptionConfig(
                model_size=model_size,
                device=device,
                vad_filter=vad_enabled,
                beam_size=1 if dpg.get_value("realtime_mode_checkbox") else 5,
                temperature=0.0,  # Use deterministic output
                chunk_length_s=5.0,  # Process in 5-second chunks
            )
            
            # Initialize transcription engine
            self.transcription_engine = TranscriptionEngine(transcription_config)
            
            self._log("Initializing transcription model...")
            dpg.set_value("status_text", "Loading Model...")
            dpg.configure_item("status_text", color=(255, 255, 100))
            
            # Initialize model (this may take several seconds)
            self.transcription_engine.initialize_model()
            
            # Set audio sources
            self.transcription_engine.set_audio_sources(
                mic_capture=self.mic_capture,
                system_capture=self.system_capture
            )
            
            # Set callbacks for real-time display
            self.transcription_engine.set_callbacks(
                mic_callback=self._on_mic_transcription,
                system_callback=self._on_system_transcription
            )
            
            # Start processing
            self.transcription_engine.start_processing()
            
            self.transcription_active = True
            
            # Update UI
            dpg.configure_item("transcription_start_btn", enabled=False)
            dpg.configure_item("transcription_stop_btn", enabled=True)
            dpg.set_value("status_text", "Transcription Active")
            dpg.configure_item("status_text", color=(255, 100, 255))
            
            self._log("Transcription started successfully")
            
        except Exception as e:
            self._log(f"Failed to start transcription: {e}")
            dpg.set_value("status_text", "Error")
            dpg.configure_item("status_text", color=(255, 100, 100))
            
            # Cleanup on error
            if self.transcription_engine:
                try:
                    self.transcription_engine.stop_processing()
                except:
                    pass
                self.transcription_engine = None
    
    def _stop_transcription(self):
        """Stop transcription engine."""
        if not self.transcription_active:
            return
        
        try:
            if self.transcription_engine:
                self._log("Stopping transcription...")
                self.transcription_engine.stop_processing()
                self.transcription_engine = None
            
            self.transcription_active = False
            
            # Update UI
            dpg.configure_item("transcription_start_btn", enabled=True)
            dpg.configure_item("transcription_stop_btn", enabled=False)
            dpg.set_value("status_text", "Ready")
            dpg.configure_item("status_text", color=(100, 255, 100))
            
            self._log("Transcription stopped")
            
        except Exception as e:
            self._log(f"Error stopping transcription: {e}")
    
    def _on_mic_transcription(self, segment: TranscriptionSegment):
        """Handle microphone transcription results."""
        try:
            # Add update to queue for thread-safe UI processing
            self.ui_update_queue.put(("mic_transcription", segment))
        except Exception as e:
            print(f"Error queuing mic transcription: {e}")  # Use print since _log might also be thread-unsafe
    
    def _on_system_transcription(self, segment: TranscriptionSegment):
        """Handle system audio transcription results."""
        try:
            # Add update to queue for thread-safe UI processing
            self.ui_update_queue.put(("system_transcription", segment))
        except Exception as e:
            print(f"Error queuing system transcription: {e}")  # Use print since _log might also be thread-unsafe
    
    def _process_ui_updates(self):
        """Process queued UI updates from transcription callbacks."""
        try:
            # Process up to 10 updates per frame to avoid blocking UI
            for _ in range(10):
                try:
                    update_type, data = self.ui_update_queue.get_nowait()
                    
                    if update_type == "mic_transcription":
                        self._update_mic_transcription_ui(data)
                    elif update_type == "system_transcription":
                        self._update_system_transcription_ui(data)
                        
                except queue.Empty:
                    break  # No more updates to process
                except Exception as e:
                    self._log(f"Error processing UI update: {e}")
                    
        except Exception as e:
            self._log(f"Error in _process_ui_updates: {e}")
    
    def _update_mic_transcription_ui(self, segment: TranscriptionSegment):
        """Update microphone transcription UI elements."""
        try:
            # Update raw transcript display
            current_text = dpg.get_value("mic_raw_text")
            timestamp = time.strftime("%H:%M:%S")
            new_text = f"[{timestamp}] {segment.text}\n{current_text}"
            
            # Keep only last 500 characters to prevent UI slowdown
            if len(new_text) > 500:
                new_text = new_text[:500]
            
            dpg.set_value("mic_raw_text", new_text)
            
            # Update word count and confidence
            words = len(segment.text.split())
            current_words = int(dpg.get_value("mic_raw_words").split()[1]) if "Words:" in dpg.get_value("mic_raw_words") else 0
            total_words = current_words + words
            
            dpg.set_value("mic_raw_words", f"Words: {total_words}")
            dpg.set_value("mic_raw_confidence", f"Confidence: {segment.confidence:.2f}")
            
            self._log(f"Mic transcription: {segment.text[:50]}..." if len(segment.text) > 50 else f"Mic transcription: {segment.text}")
            
        except Exception as e:
            self._log(f"Error updating mic transcription UI: {e}")
    
    def _update_system_transcription_ui(self, segment: TranscriptionSegment):
        """Update system audio transcription UI elements."""
        try:
            # Update raw transcript display
            current_text = dpg.get_value("system_raw_text")
            timestamp = time.strftime("%H:%M:%S")
            new_text = f"[{timestamp}] {segment.text}\n{current_text}"
            
            # Keep only last 500 characters to prevent UI slowdown
            if len(new_text) > 500:
                new_text = new_text[:500]
            
            dpg.set_value("system_raw_text", new_text)
            
            # Update word count and confidence
            words = len(segment.text.split())
            current_words = int(dpg.get_value("system_raw_words").split()[1]) if "Words:" in dpg.get_value("system_raw_words") else 0
            total_words = current_words + words
            
            dpg.set_value("system_raw_words", f"Words: {total_words}")
            dpg.set_value("system_raw_confidence", f"Confidence: {segment.confidence:.2f}")
            
            self._log(f"System transcription: {segment.text[:50]}..." if len(segment.text) > 50 else f"System transcription: {segment.text}")
            
        except Exception as e:
            self._log(f"Error updating system transcription UI: {e}")
    
    def _update_audio_displays(self):
        """Update audio visualization displays with latest data."""
        # Process any pending UI updates from transcription callbacks
        self._process_ui_updates()
        
        # Update microphone display
        if self.mic_active and self.mic_capture:
            logger.debug(f"Updating mic display - active: {self.mic_active}")
            self._update_source_display("mic", self.mic_capture, self.mic_stats, self.mic_audio_data)
        elif self.transcription_active and self.transcription_engine and self.transcription_engine._mic_capture:
            # Update queue count even when capture is stopped but transcription is active
            self._update_queue_count_only("mic", self.transcription_engine._mic_capture)
        
        # Update system audio display
        if self.system_active and self.system_capture:
            logger.debug(f"Updating system display - active: {self.system_active}")
            self._update_source_display("system", self.system_capture, self.system_stats, self.system_audio_data)
        elif self.transcription_active and self.transcription_engine and self.transcription_engine._system_capture:
            # Update queue count even when capture is stopped but transcription is active
            self._update_queue_count_only("system", self.transcription_engine._system_capture)
    
    def _reset_audio_display(self, source: str):
        """Reset audio display for a specific source."""
        try:
            # Reset progress bars
            dpg.set_value(f"{source}_level_bar", 0.0)
            dpg.configure_item(f"{source}_level_bar", overlay="0%")
            dpg.set_value(f"{source}_peak_bar", 0.0)
            dpg.configure_item(f"{source}_peak_bar", overlay="0%")
            
            # Reset statistics text
            dpg.set_value(f"{source}_chunks_text", "Chunks: 0")
            dpg.set_value(f"{source}_bytes_text", "Total: 0 bytes")
            dpg.set_value(f"{source}_rate_text", "Rate: 0 B/s")
            dpg.set_value(f"{source}_queue_text", "Queue: 0/13000")
            
            # Clear waveform plot
            dpg.set_value(f"{source}_waveform", [[], []])
            
        except Exception as e:
            self._log(f"Error resetting {source} display: {e}")
    
    def _process_audio_chunk_for_ui(self, chunk: bytes, stats: dict, audio_data: deque):
        """Process a single audio chunk for UI visualization."""
        try:
            # Analyze chunk using AudioLevelAnalyzer for consistency
            if len(chunk) >= 2:
                # Use AudioLevelAnalyzer for consistent calculations
                raw_rms, normalized_rms, raw_peak, normalized_peak = AudioLevelAnalyzer.analyze_chunk(
                    chunk, 16, 1  # Assuming 16-bit mono for UI processing
                )
                
                # Update statistics
                stats['chunks_processed'] += 1
                stats['bytes_processed'] += len(chunk)
                stats['max_amplitude'] = max(stats['max_amplitude'], raw_peak)
                stats['current_level'] = raw_rms
                
                # Store samples for waveform (downsample)
                samples = struct.unpack(f'<{len(chunk)//2}h', chunk)
                audio_data.extend(samples[::10])  # Every 10th sample
        except Exception as e:
            # Silently ignore chunk processing errors to avoid spam
            pass

    def _update_source_display(self, source: str, capture, stats: dict, audio_data: deque):
        """Update display for a specific audio source."""
        try:
            # Get audio data from UI visualization queue
            if not hasattr(capture, 'get_ui_queue'):
                logger.error(f"Capture object for {source} missing get_ui_queue method")
                return
                
            ui_queue = capture.get_ui_queue()
            transcription_queue = capture.get_audio_queue()  # This is what should be displayed
            
            # Check queue sizes
            ui_queue_size = ui_queue.qsize()
            transcription_queue_size = transcription_queue.qsize()
            
            logger.info(f"{source} - UI queue: {ui_queue_size}, Transcription queue: {transcription_queue_size}")
            
            # Process ALL audio data from UI queue (no more stealing from transcription!)
            while not ui_queue.empty():
                try:
                    chunk = ui_queue.get_nowait()
                    self._process_audio_chunk_for_ui(chunk, stats, audio_data)
                except:
                    break
            
            # Check queue sizes AFTER processing
            final_ui_queue_size = ui_queue.qsize()
            final_transcription_queue_size = transcription_queue.qsize()
            logger.info(f"{source} - After processing: UI queue: {final_ui_queue_size}, Transcription queue: {final_transcription_queue_size}")
            
            # Update UI elements
            elapsed = time.time() - stats['start_time'] if stats['start_time'] else 1
            rate = stats['bytes_processed'] / elapsed
            
            # Progress bars
            current_percent = min(100, (stats['current_level'] / 32767.0) * 100 * 5)  # Scale up
            max_percent = min(100, (stats['max_amplitude'] / 32767.0) * 100)
            
            dpg.set_value(f"{source}_level_bar", current_percent / 100.0)
            dpg.configure_item(f"{source}_level_bar", overlay=f"{current_percent:.1f}%")
            
            dpg.set_value(f"{source}_peak_bar", max_percent / 100.0)
            dpg.configure_item(f"{source}_peak_bar", overlay=f"{max_percent:.1f}%")
            
            # Statistics text
            dpg.set_value(f"{source}_chunks_text", f"Chunks: {stats['chunks_processed']:,}")
            dpg.set_value(f"{source}_bytes_text", f"Total: {stats['bytes_processed']:,} bytes")
            dpg.set_value(f"{source}_rate_text", f"Rate: {rate:.0f} B/s")
            
            # Queue status - Display TRANSCRIPTION queue status (what user cares about)
            max_queue = transcription_queue.maxsize if hasattr(transcription_queue, 'maxsize') else 300
            dpg.set_value(f"{source}_queue_text", f"Queue: {final_transcription_queue_size}/{max_queue}")
            
            # Block queue status - Display BLOCK queue for transcription processing
            if hasattr(capture, 'get_block_queue'):
                try:
                    block_queue = capture.get_block_queue()
                    block_queue_size = block_queue.qsize()
                    max_blocks = block_queue.maxsize if hasattr(block_queue, 'maxsize') else 100
                    dpg.set_value(f"{source}_blocks_text", f"Blocks: {block_queue_size}/{max_blocks}")
                except Exception as e:
                    logger.debug(f"Error getting block queue for {source}: {e}")
                    dpg.set_value(f"{source}_blocks_text", "Blocks: N/A")
            else:
                dpg.set_value(f"{source}_blocks_text", "Blocks: N/A")
            
            # Update waveform plot with full buffer display (22000 samples)
            if len(audio_data) > 10:
                recent_samples = list(audio_data)  # Show entire buffer (~5 seconds at 44.1kHz)
                
                # Normalize samples for better visibility (scale to -100 to +100)
                if recent_samples:
                    max_val = max(abs(min(recent_samples)), abs(max(recent_samples)))
                    if max_val > 0:
                        # Scale to ±100 for better visibility
                        scale_factor = 100.0 / max_val
                        scaled_samples = [sample * scale_factor for sample in recent_samples]
                    else:
                        scaled_samples = recent_samples
                else:
                    scaled_samples = recent_samples
                
                x_data = list(range(len(scaled_samples)))
                dpg.set_value(f"{source}_waveform", [x_data, scaled_samples])
                
                # Set axis limits for full buffer view
                dpg.set_axis_limits(f"{source}_plot_y", -120, 120)
                dpg.set_axis_limits(f"{source}_plot_x", 0, 22050)  # Full buffer time range
                
        except Exception as e:
            logger.error(f"Exception in _update_source_display for {source}: {e}")
            self._log(f"Error updating {source} display: {e}")
    
    def _update_queue_count_only(self, source: str, capture):
        """Update only the queue count for a specific source when capture is stopped."""
        try:
            if not hasattr(capture, 'get_audio_queue'):
                return
                
            transcription_queue = capture.get_audio_queue()
            queue_size = transcription_queue.qsize()
            max_queue = transcription_queue.maxsize if hasattr(transcription_queue, 'maxsize') else 300
            
            # Update only the queue count display
            dpg.set_value(f"{source}_queue_text", f"Queue: {queue_size}/{max_queue}")
            
            # Update block queue status
            if hasattr(capture, 'get_block_queue'):
                try:
                    block_queue = capture.get_block_queue()
                    block_queue_size = block_queue.qsize()
                    max_blocks = block_queue.maxsize if hasattr(block_queue, 'maxsize') else 100
                    dpg.set_value(f"{source}_blocks_text", f"Blocks: {block_queue_size}/{max_blocks}")
                except Exception as e:
                    logger.debug(f"Error getting block queue for {source}: {e}")
                    dpg.set_value(f"{source}_blocks_text", "Blocks: N/A")
            else:
                dpg.set_value(f"{source}_blocks_text", "Blocks: N/A")
            
            logger.debug(f"{source} queue count update: {queue_size}/{max_queue}")
            
        except Exception as e:
            logger.debug(f"Error updating {source} queue count: {e}")
    
    def _log(self, message: str):
        """Add message to log display."""
        try:
            current_log = dpg.get_value("log_text")
            timestamp = time.strftime("%H:%M:%S")
            new_log = f"[{timestamp}] {message}\n{current_log}"
            
            # Keep only last 10 lines
            lines = new_log.split('\n')[:10]
            dpg.set_value("log_text", '\n'.join(lines))
        except:
            pass  # Ignore logging errors
    
    def _update_loop(self):
        """Main update loop running in separate thread."""
        while self.is_running:
            try:
                self._update_audio_displays()
                time.sleep(0.033)  # ~30 FPS updates
            except Exception as e:
                print(f"Update loop error: {e}")
                time.sleep(0.1)
    
    def start(self):
        """Start the UI application."""
        self.is_running = True
        
        # Create the layout
        self.create_layout()
        
        # Load audio devices
        self._load_audio_devices()
        
        # Start update thread
        self.update_thread = threading.Thread(target=self._update_loop, daemon=True)
        self.update_thread.start()
        
        # Setup and show Dear PyGui
        dpg.setup_dearpygui()
        dpg.show_viewport()
        
        # Start Dear PyGui event loop (this keeps window open)
        dpg.start_dearpygui()
        
        # Cleanup
        self.stop()
    
    def stop(self):
        """Stop the UI application and cleanup resources."""
        self.is_running = False
        
        # Stop any active captures
        if self.mic_active:
            self._stop_mic_capture()
        if self.system_active:
            self._stop_system_capture()
        if self.transcription_active:
            self._stop_transcription()
        
        # Wait for update thread
        if self.update_thread and self.update_thread.is_alive():
            self.update_thread.join(timeout=1.0)
        
        # Cleanup Dear PyGui
        try:
            if dpg.is_dearpygui_running():
                dpg.stop_dearpygui()
        except:
            pass  # Ignore stop errors, focus on cleanup
        
        try:
            dpg.destroy_context()
        except:
            pass  # Ignore cleanup errors


def launch_ui():
    """Launch the Micro audio assistant UI."""
    app = MicroAudioUI()
    try:
        app.start()
    except KeyboardInterrupt:
        print("\nUI stopped by user")
    except Exception as e:
        print(f"UI error: {e}")
    finally:
        app.stop()


if __name__ == "__main__":
    launch_ui()