# Contributing to Audio Assistant

First off, thank you for considering contributing to Audio Assistant! It's people like you that make Audio Assistant such a great tool.

## Code of Conduct

This project and everyone participating in it is governed by our Code of Conduct. By participating, you are expected to uphold this code. Please report unacceptable behavior to the project maintainers.

## How Can I Contribute?

### Reporting Bugs

Before creating bug reports, please check existing issues as you might find out that you don't need to create one. When you are creating a bug report, please include as many details as possible:

* **Use a clear and descriptive title** for the issue to identify the problem.
* **Describe the exact steps which reproduce the problem** in as many details as possible.
* **Provide specific examples to demonstrate the steps**.
* **Describe the behavior you observed after following the steps** and point out what exactly is the problem with that behavior.
* **Explain which behavior you expected to see instead and why.**
* **Include screenshots and animated GIFs** if possible.
* **Include your environment details** (OS, Python version, etc.).

### Suggesting Enhancements

Enhancement suggestions are tracked as GitHub issues. When creating an enhancement suggestion, please include:

* **Use a clear and descriptive title** for the issue to identify the suggestion.
* **Provide a step-by-step description of the suggested enhancement** in as many details as possible.
* **Provide specific examples to demonstrate the steps**.
* **Describe the current behavior** and **explain which behavior you expected to see instead** and why.
* **Explain why this enhancement would be useful** to most Audio Assistant users.

### Pull Requests

1. Fork the repo and create your branch from `main`.
2. If you've added code that should be tested, add tests.
3. If you've changed APIs, update the documentation.
4. Ensure the test suite passes.
5. Make sure your code follows the project's code style.
6. Issue that pull request!

## Development Process

### Setting Up Your Development Environment

1. Fork and clone the repository:
```bash
git clone https://github.com/yourusername/audio-assistant.git
cd audio-assistant
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install development dependencies:
```bash
pip install -e ".[dev,docs]"
```

4. Install pre-commit hooks:
```bash
pre-commit install
```

### Development Workflow

1. Create a new branch for your feature or bugfix:
```bash
git checkout -b feature/your-feature-name
```

2. Make your changes and write tests.

3. Run the test suite:
```bash
pytest
```

4. Check code quality:
```bash
# Format code
black src tests

# Sort imports
isort src tests

# Run linter
flake8 src tests

# Type checking
mypy src

# Or run all checks with pre-commit
pre-commit run --all-files
```

5. Commit your changes:
```bash
git add .
git commit -m "Add feature: your feature description"
```

6. Push to your fork and submit a pull request.

### Coding Style

* We use [Black](https://github.com/psf/black) for code formatting with 88-character line length.
* We use [isort](https://github.com/PyCQA/isort) for import sorting.
* We follow [PEP 8](https://www.python.org/dev/peps/pep-0008/) style guidelines.
* We use type hints where possible and check them with [mypy](http://mypy-lang.org/).

### Testing

* Write tests for any new functionality.
* Maintain or improve code coverage.
* Tests should be clear, concise, and test one thing.
* Use pytest fixtures for test setup.
* Place tests in the `tests/` directory mirroring the source structure.

Example test:
```python
def test_feature_behavior():
    """Test that feature behaves correctly."""
    # Arrange
    instance = MyClass()
    
    # Act
    result = instance.my_method()
    
    # Assert
    assert result == expected_value
```

### Documentation

* Update the README.md if you change functionality.
* Add docstrings to all public modules, functions, classes, and methods.
* Use Google style docstrings.
* Update or add examples if relevant.

### Commit Messages

* Use the present tense ("Add feature" not "Added feature").
* Use the imperative mood ("Move cursor to..." not "Moves cursor to...").
* Limit the first line to 72 characters or less.
* Reference issues and pull requests liberally after the first line.

Example:
```
Add system audio capture for Windows

- Implement WASAPI-based audio capture
- Add configuration for audio device selection
- Include tests for Windows-specific functionality

Fixes #123
```

## Project Structure

```
audio-assistant/
├── src/
│   └── audio_assistant/    # Main package
├── tests/                  # Test suite
├── docs/                   # Documentation
└── .github/               # GitHub specific files
```

## Release Process

1. Update version in `src/audio_assistant/__init__.py`
2. Update CHANGELOG.md
3. Create a release PR
4. After merge, tag the release
5. Build and publish to PyPI

## Questions?

Feel free to open an issue with your question or reach out to the maintainers directly.

Thank you for contributing!