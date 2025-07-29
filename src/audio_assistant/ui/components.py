"""UI component classes for the Micro audio assistant interface."""

from typing import List, Optional, Callable
from collections import deque

import dearpygui.dearpygui as dpg


class AudioVisualizerWidget:
    """Widget for real-time audio visualization."""
    
    def __init__(self, tag: str, title: str, width: int = 450, height: int = 200):
        self.tag = tag
        self.title = title
        self.width = width
        self.height = height
        self.audio_data = deque(maxlen=1000)
        
    def create(self, parent: Optional[str] = None):
        """Create the audio visualizer widget."""
        with dpg.child_window(
            width=self.width,
            height=self.height,
            border=True,
            tag=f"{self.tag}_panel",
            parent=parent
        ):
            dpg.add_text(self.title, color=(200, 200, 255))
            dpg.add_separator()
            
            # Level meters
            self._create_level_meters()
            
            # Statistics display
            self._create_statistics()
            
            # Waveform plot
            self._create_waveform_plot()
    
    def _create_level_meters(self):
        """Create audio level meter bars."""
        with dpg.group(horizontal=True):
            dpg.add_text("RMS Level:")
            dpg.add_progress_bar(
                default_value=0.0,
                width=300,
                tag=f"{self.tag}_rms_bar",
                overlay="0%"
            )
        
        with dpg.group(horizontal=True):
            dpg.add_text("Peak Level:")
            dpg.add_progress_bar(
                default_value=0.0,
                width=300,
                tag=f"{self.tag}_peak_bar",
                overlay="0%"
            )
    
    def _create_statistics(self):
        """Create statistics display."""
        dpg.add_spacer(height=5)
        dpg.add_text("Statistics:", color=(180, 180, 180))
        
        with dpg.group(horizontal=True):
            dpg.add_text("Chunks:", color=(160, 160, 160))
            dpg.add_text("0", tag=f"{self.tag}_chunks_stat")
        
        with dpg.group(horizontal=True):
            dpg.add_text("Data Rate:", color=(160, 160, 160))
            dpg.add_text("0 B/s", tag=f"{self.tag}_rate_stat")
    
    def _create_waveform_plot(self):
        """Create waveform visualization plot."""
        with dpg.plot(
            label="Waveform",
            height=60,
            width=self.width - 20,
            tag=f"{self.tag}_waveform_plot"
        ):
            dpg.add_plot_axis(dpg.mvXAxis, label="", tag=f"{self.tag}_plot_x", no_tick_labels=True)
            dpg.add_plot_axis(dpg.mvYAxis, label="", tag=f"{self.tag}_plot_y", no_tick_labels=True)
            dpg.add_line_series(
                [], [],
                label="Audio",
                tag=f"{self.tag}_waveform_series",
                parent=f"{self.tag}_plot_y"
            )
    
    def update_levels(self, rms_level: float, peak_level: float):
        """Update the level meter displays."""
        rms_percent = min(100, rms_level * 100)
        peak_percent = min(100, peak_level * 100)
        
        dpg.set_value(f"{self.tag}_rms_bar", rms_percent / 100.0)
        dpg.configure_item(f"{self.tag}_rms_bar", overlay=f"{rms_percent:.1f}%")
        
        dpg.set_value(f"{self.tag}_peak_bar", peak_percent / 100.0)
        dpg.configure_item(f"{self.tag}_peak_bar", overlay=f"{peak_percent:.1f}%")
    
    def update_statistics(self, chunks: int, data_rate: float):
        """Update statistics display."""
        dpg.set_value(f"{self.tag}_chunks_stat", f"{chunks:,}")
        dpg.set_value(f"{self.tag}_rate_stat", f"{data_rate:.0f} B/s")
    
    def update_waveform(self, audio_samples: List[float]):
        """Update waveform visualization."""
        if len(audio_samples) > 0:
            x_data = list(range(len(audio_samples)))
            dpg.set_value(f"{self.tag}_waveform_series", [x_data, audio_samples])


class DeviceSelectionWidget:
    """Widget for audio device selection."""
    
    def __init__(self, tag: str, title: str, on_device_changed: Optional[Callable] = None):
        self.tag = tag
        self.title = title
        self.on_device_changed = on_device_changed
        self.devices = []
    
    def create(self, parent: Optional[str] = None):
        """Create the device selection widget."""
        with dpg.group(tag=f"{self.tag}_group", parent=parent):
            dpg.add_text(self.title, color=(200, 255, 200))
            
            with dpg.group(horizontal=True):
                dpg.add_text("Device:")
                dpg.add_combo(
                    items=["Loading..."],
                    default_value="Loading...",
                    width=250,
                    tag=f"{self.tag}_combo",
                    callback=self._on_selection_changed
                )
    
    def _on_selection_changed(self, sender, app_data):
        """Handle device selection change."""
        if self.on_device_changed:
            self.on_device_changed(app_data)
    
    def update_devices(self, devices: List[str], default_selection: Optional[str] = None):
        """Update the list of available devices."""
        self.devices = devices
        
        if devices:
            default = default_selection or devices[0]
            dpg.configure_item(f"{self.tag}_combo", items=devices, default_value=default)
        else:
            dpg.configure_item(f"{self.tag}_combo", items=["No devices found"])


class ControlPanelWidget:
    """Widget for control panels with buttons and settings."""
    
    def __init__(self, tag: str, title: str, width: int = 450, height: int = 150):
        self.tag = tag
        self.title = title
        self.width = width
        self.height = height
    
    def create(self, parent: Optional[str] = None):
        """Create the control panel widget."""
        with dpg.child_window(
            width=self.width,
            height=self.height,
            border=True,
            tag=f"{self.tag}_panel",
            parent=parent
        ):
            dpg.add_text(self.title, color=(255, 255, 200))
            dpg.add_separator()
            
            # Content will be added by specific implementations
            self._create_content()
    
    def _create_content(self):
        """Override this method to add specific content."""
        dpg.add_text("Control panel placeholder")
    
    def add_button(self, label: str, callback: Callable, enabled: bool = True, width: int = 100):
        """Add a button to the control panel."""
        return dpg.add_button(
            label=label,
            callback=callback,
            enabled=enabled,
            width=width,
            parent=f"{self.tag}_panel"
        )
    
    def add_combo(self, label: str, items: List[str], default: str, callback: Optional[Callable] = None):
        """Add a combo box to the control panel."""
        with dpg.group(horizontal=True, parent=f"{self.tag}_panel"):
            dpg.add_text(f"{label}:")
            return dpg.add_combo(
                items=items,
                default_value=default,
                callback=callback,
                width=150
            )
    
    def add_checkbox(self, label: str, default: bool = False, callback: Optional[Callable] = None):
        """Add a checkbox to the control panel."""
        return dpg.add_checkbox(
            label=label,
            default_value=default,
            callback=callback,
            parent=f"{self.tag}_panel"
        )


class TranscriptDisplayWidget:
    """Widget for displaying transcription results."""
    
    def __init__(self, tag: str, title: str, width: int = 450, height: int = 150):
        self.tag = tag
        self.title = title
        self.width = width
        self.height = height
    
    def create(self, parent: Optional[str] = None):
        """Create the transcript display widget."""
        with dpg.child_window(
            width=self.width,
            height=self.height,
            border=True,
            tag=f"{self.tag}_panel",
            parent=parent
        ):
            dpg.add_text(self.title, color=(200, 255, 200))
            dpg.add_separator()
            
            # Main transcript area
            dpg.add_input_text(
                multiline=True,
                readonly=True,
                width=self.width - 20,
                height=self.height - 80,
                tag=f"{self.tag}_text",
                default_value="[Waiting for transcription...]"
            )
            
            # Status information
            with dpg.group(horizontal=True):
                dpg.add_text("Words:", color=(160, 160, 160))
                dpg.add_text("0", tag=f"{self.tag}_word_count")
                
                dpg.add_spacer(width=20)
                dpg.add_text("Confidence:", color=(160, 160, 160))
                dpg.add_text("N/A", tag=f"{self.tag}_confidence")
    
    def update_transcript(self, text: str, word_count: int = 0, confidence: float = 0.0):
        """Update the transcript display."""
        dpg.set_value(f"{self.tag}_text", text)
        dpg.set_value(f"{self.tag}_word_count", str(word_count))
        
        if confidence > 0:
            dpg.set_value(f"{self.tag}_confidence", f"{confidence:.1%}")
        else:
            dpg.set_value(f"{self.tag}_confidence", "N/A")
    
    def clear(self):
        """Clear the transcript display."""
        self.update_transcript("[Cleared]", 0, 0.0)