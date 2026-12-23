# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-23

### Added
- Standalone **PySide6 (Qt 6)** desktop GUI with **Dark** and **Light** themes.
- System tray icon (`Open`, `Settings...`, `Quit`) and single-instance `QLocalServer` IPC.
- Modular LLM provider architecture: **Gemini** (default), **OpenAI**, **Anthropic**, and **OpenAI-compatible** (Ollama, OpenRouter, LM Studio).
- Two-tab **Settings** dialog with live `Test connection` button and Windows autostart toggle.
- Automatic retries and fallback model switching on `404`/`429`/`500`/`502`/`503`/`504`.
- Standalone Windows `.exe` packaging via PyInstaller (`build_exe.ps1`) with custom multi-resolution icon (`assets/icon.ico`).
- Portable `config.json` mode alongside `%APPDATA%\Prompt Enhancer\config.json`.
- Offline `pytest` suite, `ruff` configuration, `pre-commit` hooks, GitHub Actions CI & Release workflows, and community docs.

### Security & Reliability
- Atomic config writes (temp file + `os.replace`) and corrupt JSON backup/recovery.
- Clamped numeric config bounds (`temperature`, `timeout_sec`, `retries_per_model`).
- Strict `http`/`https` validation for OpenAI-compatible `base_url` and Gemini model path sanitization.
- Cross-platform guards for Win32 `ctypes` calls so tests run cleanly on Linux CI.

## [1.0.0] - 2026-12-23

### Added
- Initial `tkinter` global hotkey utility (`Ctrl+Alt+E`) powered by Gemini API.
- Terminal-safe selection grabber and editable output window with `Reply in Ukrainian.` / `Reply in Russian.` auto-detection.
