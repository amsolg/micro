# Audio Assistant

A Python-based audio capture and transcription tool for creating an intelligent audio assistant.

## Features

- **Audio Capture**: Record system audio and microphone input
- **Real-time Transcription**: Convert audio to text using modern speech recognition
- **Modular Architecture**: Clean, extensible codebase following Python best practices
- **CLI Interface**: Easy-to-use command-line interface
- **Cross-platform**: Works on Windows, macOS, and Linux

## Installation

### Prerequisites

- Python 3.9 or higher
- pip package manager
- Git

### Quick Start

1. Clone the repository:
```bash
git clone https://github.com/yourusername/audio-assistant.git
cd audio-assistant
```

2. Create a virtual environment:
```bash
python -m venv venv

# On Windows
venv\Scripts\activate

# On macOS/Linux
source venv/bin/activate
```

3. Install the package in development mode:
```bash
pip install -e ".[dev]"
```

### Installation from PyPI

Once published, you can install directly from PyPI:
```bash
pip install audio-assistant
```

## Usage

### Command Line Interface

Run the audio assistant:
```bash
audio-assistant
```

With verbose logging:
```bash
audio-assistant -v  # INFO level
audio-assistant -vv # DEBUG level
```

### Python API

```python
from audio_assistant import AudioAssistant

# Initialize the assistant
assistant = AudioAssistant()

# Start recording
assistant.start_recording()

# Stop and get transcription
text = assistant.stop_and_transcribe()
print(f"Transcribed: {text}")
```

## Development

### Setting Up Development Environment

1. Install development dependencies:
```bash
pip install -e ".[dev,docs]"
```

2. Install pre-commit hooks:
```bash
pre-commit install
```

3. Run tests:
```bash
pytest
```

### Code Quality

We use several tools to maintain code quality:

- **Black**: Code formatting
- **isort**: Import sorting
- **flake8**: Linting
- **mypy**: Type checking
- **pytest**: Testing framework

Run all checks:
```bash
# Format code
black src tests

# Sort imports
isort src tests

# Run linter
flake8 src tests

# Type checking
mypy src

# Run tests with coverage
pytest --cov=audio_assistant
```

### Project Structure

```
audio-assistant/
├── src/
│   └── audio_assistant/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       └── py.typed
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   └── test_*.py
├── docs/
├── .github/
│   └── workflows/
├── pyproject.toml
├── setup.py
├── requirements.txt
├── requirements-dev.txt
├── README.md
├── LICENSE
├── CONTRIBUTING.md
└── .gitignore
```

## Contributing

We welcome contributions! Please see our [Contributing Guidelines](CONTRIBUTING.md) for details.

### Reporting Issues

Please report bugs and request features using the [GitHub Issues](https://github.com/yourusername/audio-assistant/issues).

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Roadmap

- [ ] Basic audio capture from microphone
- [ ] System audio capture
- [ ] Real-time transcription
- [ ] Speaker diarization
- [ ] Multi-language support
- [ ] Cloud integration options
- [ ] GUI interface

## Acknowledgments

- Built with modern Python packaging standards
- Inspired by the need for accessible audio transcription tools
- Thanks to all contributors and the open-source community

## Support

For support, please:
1. Check the [documentation](https://audio-assistant.readthedocs.io/)
2. Search existing [issues](https://github.com/yourusername/audio-assistant/issues)
3. Create a new issue if needed

---

**Current Version**: 0.1.0  
**Python Support**: 3.9+  
**Status**: Alpha - Under active development