#!/usr/bin/env python3
"""Launch script for the Micro audio assistant UI."""

import sys
import os

# Add the src directory to the Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from audio_assistant.ui.main_window import launch_ui

if __name__ == "__main__":
    launch_ui()