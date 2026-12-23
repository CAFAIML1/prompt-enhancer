# Contributing to Prompt Enhancer

Thank you for your interest in contributing! Bug reports, feature ideas, docs improvements, and pull requests are all welcome.

## Development Setup

1. Fork and clone the repository.
2. Create a virtual environment and install dev dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```
3. (Optional) Enable `pre-commit` hooks:
   ```powershell
   pre-commit install
   ```
4. Configure API keys via **Settings** (stored securely in Windows Credential Manager) or set environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`); optionally copy `config.example.json` to `config.json` for non-secret settings. **Never place API keys in `config.json` or commit `config.json`.**

## Running Checks

Before opening a pull request, make sure formatting, linting, and tests pass:

```powershell
ruff format --check .
ruff check .
$env:QT_QPA_PLATFORM = "offscreen"
pytest -v
```

## Coding Guidelines

- Target **Python 3.10+**.
- Keep the LLM provider layer lightweight (`httpx>=0.27`, no heavy vendor SDK dependencies).
- Guard any Win32 / `ctypes` calls behind `sys.platform == "win32"` so tests remain runnable on Linux CI.
- Add concise docstrings for new public functions and classes.
- Write offline unit tests in `tests/` for bug fixes and new behavior (mock HTTP calls instead of hitting live APIs).

## Pull Request Process

1. Create a feature branch from `main` (e.g., `feat/my-improvement` or `fix/hotkey-edge-case`).
2. Keep changes focused and small.
3. Update `README.md` or `CHANGELOG.md` if your change affects users.
4. Fill out the PR template and ensure GitHub Actions CI passes.
