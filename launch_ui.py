"""Launch the Micro audio assistant UI."""

import sys
import logging
from pathlib import Path

# Add src to path so we can import our modules
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

try:
    from audio_assistant.ui.main_window import launch_ui
except ImportError as e:
    print(f"Error importing UI modules: {e}")
    print("Make sure you have installed all dependencies:")
    print("  pip install -r requirements.txt")
    sys.exit(1)


def main():
    """Launch the main UI application."""
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger = logging.getLogger(__name__)
    logger.info("Starting Micro Audio Assistant UI...")
    
    try:
        # Launch the UI using the built-in launcher
        launch_ui()
        
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
    except Exception as e:
        logger.error(f"Application error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    logger.info("Application shutdown complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())