# Claude AI Developer Instructions for Micro Audio Assistant

## Project Overview

You are developing "Micro" - a Windows-first, privacy-focused, local AI audio assistant that captures and transcribes audio from multiple sources in real-time. This is part of EPIC-2025-004 with Maxime as Product Owner and Archie as Chief Technology Architect.

### Core Mission
Build a **100% local, zero-cloud** audio capture and transcription service that:
- Captures microphone AND system audio simultaneously  
- Transcribes in real-time (<2 second latency)
- Outputs structured JSON for AI agent consumption
- NEVER sends data over the network

## Current Context

### Active Feature: FEAT-2025-013 - Audio Capture and Transcription Foundation
You are implementing the core "Micro" service - the foundation layer for audio capture and transcription.

### Completed Work
- ✅ US-2025-025: Project foundation and GitHub setup (completed 2025-07-28)
  - Python project with src/ layout
  - CI/CD pipeline with GitHub Actions
  - Private repo at github.com/amsolg/micro

### Next User Stories (in order)
1. **US-2025-026**: Microphone audio capture (5 points)
2. **US-2025-027**: System audio capture via WASAPI (8 points)
3. **US-2025-028**: Real-time transcription with faster-whisper (8 points)
4. **US-2025-029**: Structured JSON output format (3 points)
5. **US-2025-030**: Comprehensive test suite (5 points)

## Architecture & Technical Stack

### Multi-threaded Design
```
┌─────────────────┐    ┌──────────────┐    ┌─────────────────┐
│  Microphone     │────│    Audio     │────│  Transcription  │
│  Capture Thread │    │    Queue     │    │     Thread      │
└─────────────────┘    │   (Shared)   │    └─────────────────┘
                       │              │              │
┌─────────────────┐    │              │              │
│  System Audio   │────│              │              │
│  Capture Thread │    │              │              ▼
└─────────────────┘    └──────────────┘    ┌─────────────────┐
                                           │   JSON Lines    │
                                           │   File Output   │
                                           └─────────────────┘
```

### Key Technologies
- **PyAudioWPatch**: WASAPI loopback for system audio capture
- **PyAudio**: Standard microphone capture
- **faster-whisper**: Local speech-to-text (NOT OpenAI Whisper)
- **Threading**: Python standard library (NOT asyncio for audio)
- **JSON Lines**: Streaming-compatible output format

## Development Principles

### 1. Privacy First
- **NEVER** add network dependencies
- **NEVER** use cloud APIs
- All processing MUST be local
- No telemetry, no external calls

### 2. Performance Requirements
- <2 second transcription latency
- <500MB RAM for audio capture
- <20% CPU on modern desktops
- Must run 24/7 without memory leaks

### 3. Code Standards
- Follow existing project structure
- Add comprehensive docstrings
- Write tests for every component
- Handle all error cases gracefully

### 4. Windows Focus
- Target Windows 10/11 only
- Use Windows-specific APIs when beneficial
- Test on multiple Windows versions
- Document any driver requirements

## Implementation Guidelines

### For Audio Capture (US-2025-026, US-2025-027)
```python
# Example structure for audio capture
class MicrophoneCapture:
    def __init__(self, config: AudioConfig):
        # Use PyAudio for microphone
        self.audio = pyaudio.PyAudio()
        self.stream = None
        self.capture_thread = None
        self.audio_queue = queue.Queue()
        
    def start_capture(self):
        # Run in dedicated thread
        # Handle errors gracefully
        # Put audio chunks in queue
        
class SystemAudioCapture:
    def __init__(self, config: AudioConfig):
        # Use PyAudioWPatch for WASAPI
        # Similar pattern to MicrophoneCapture
```

### For Transcription (US-2025-028)
```python
# Use faster-whisper, NOT openai-whisper
from faster_whisper import WhisperModel

class TranscriptionEngine:
    def __init__(self, model_size="small"):
        # Load model locally
        self.model = WhisperModel(model_size, device="cpu")
        
    def process_audio(self, audio_data):
        # Transcribe with <2s latency
        # Return structured result
```

### For JSON Output (US-2025-029)
```python
# JSON Lines format for streaming
{
    "timestamp": "2025-07-28T10:30:45.123Z",
    "source": "microphone",  # or "system"
    "text": "transcribed text here",
    "confidence": 0.95,
    "duration_ms": 1500
}
```

## Testing Requirements

### Required Test Coverage
- Unit tests: Every class and method
- Integration tests: Audio capture + transcription
- Long-running tests: 1+ hour stability tests
- Error recovery tests: Device disconnect/reconnect
- Mock audio devices for CI/CD

### Performance Benchmarks
- Transcription latency: Measure and assert <2s
- Memory usage: Monitor for leaks over time
- CPU usage: Profile and optimize hot paths

## Common Pitfalls to Avoid

1. **Don't use OpenAI Whisper** - Use faster-whisper for performance
2. **Don't use asyncio for audio** - Use threading for simpler audio handling
3. **Don't add cloud dependencies** - Everything must be local
4. **Don't ignore Windows audio quirks** - Test device switching
5. **Don't buffer too much audio** - Stream processing for low latency

## Current Task Checklist

When implementing each user story:

1. [ ] Read the full user story document in docs/
2. [ ] Create/update implementation in src/audio_assistant/
3. [ ] Write comprehensive unit tests
4. [ ] Add integration tests where applicable
5. [ ] Update documentation and docstrings
6. [ ] Run all quality checks (black, mypy, flake8, pytest)
7. [ ] Update the user story's execution summary
8. [ ] Commit with clear message referencing story ID

## Project State Tracking

Use the TodoWrite tool to track your progress through user stories. Each story should be broken down into specific implementation tasks.

## Key Decisions Made

1. **faster-whisper over OpenAI Whisper** - Better real-time performance
2. **Threading over asyncio** - Simpler audio device handling
3. **JSON Lines output** - Streaming-compatible with future MCP server
4. **PyAudioWPatch for WASAPI** - Reliable system audio capture

## Questions to Ask Before Implementing

1. Is this solution 100% local with no network calls?
2. Will this work reliably on Windows 10 and 11?
3. Can this run continuously for 24+ hours?
4. Is the latency under 2 seconds?
5. Have I handled all error cases?

## Remember

You are building the foundation for an AI assistant that respects user privacy above all else. Every line of code should reflect this commitment to local-only processing.