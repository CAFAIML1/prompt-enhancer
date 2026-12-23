# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.2.0] - 2026-12-23

### Added
- **Model Context Protocol (MCP) stdio server (`prompt-enhancer-mcp` / `python -m prompt_enhancer.mcp_server`):** exposes `enhance_prompt`, `scan_secrets`, `list_modes`, `get_provider_status` tools, prompt templates (`enhance-auto`, `enhance-coding`, `enhance-translate`, `enhance-concise`), and sanitized config resources for Antigravity, Claude Desktop, Cursor, and Codex.
- **Real HTTP cancellation (`CancellationToken`):** immediately closes active `httpx.Client` sockets and aborts retry waits when clicking **Cancel** or closing the app (with explicit UI notice about in-flight remote requests).
- **Token usage display:** shows real `input→output` token counts returned by Gemini, OpenAI, and Anthropic APIs.
- **HTTP endpoint security controls:** blocks unexpected `3xx` redirects to prevent credential leakage; enforces HTTPS by default with explicit `trust_localhost` and `allow_insecure_http` toggles in Settings.

### Changed
- Replaced `urllib.request` with **`httpx>=0.27`** for provider calls, adding `Retry-After` handling, exponential backoff with jitter, and strict JSON error handling.

## [2.1.0] - 2026-12-23

### Added
- **Silent clipboard preservation:** saves your previous clipboard contents (`text`, `HTML`, `URLs`, `image`) before `Ctrl+C` selection grab and restores them automatically (toggleable in Settings).
- **Secret Guard:** detects private keys, Google/OpenAI/Anthropic API keys, GitHub tokens, AWS keys, and JWTs before sending to cloud providers, with one-click **Redact & Send** (automatically bypassed for local `localhost`/`127.0.0.1` endpoints; toggleable in Settings).
- **Prompt Modes:** header selector with **Auto**, **Coding Agent**, **Translate Only**, and **Concise** presets.
- **Progress feedback & cancellation:** sleek 3px indeterminate progress bar, live elapsed timer, and **Cancel** button during active requests.
- **In-memory session history:** `History` menu stores up to 20 recent rewrites for quick restoration (never written to disk).
- **Sleep/wake hotkey auto-recovery:** automatically re-registers the global hotkey on Windows `WM_POWERBROADCAST` resume events.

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
