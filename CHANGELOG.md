# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.1.0] - 2026-12-23

### Added
- **Full Linux desktop support & release artifacts (`.deb` + `.tar.gz`):**
  - Automated `build-linux` job in `.github/workflows/release.yml` building `prompt-enhancer-linux-x86_64.tar.gz` and `prompt-enhancer_3.1.0_amd64.deb`, smoke-tested (`--version`, `--mcp`, and `apt-get install`) with unified `SHA256SUMS.txt`.
  - Freedesktop desktop entry (`packaging/linux/prompt-enhancer.desktop`), `install.sh` (bundle & source modes, optional `--autostart`), `uninstall.sh`, and `scripts/build_linux.sh`.
- **Linux Secret Service (`libsecret` / `secret-tool`) in `credentials.py`:** stores API keys in the desktop keyring via stdin (never argv), failing closed to environment variables if `libsecret-tools` or a D-Bus session bus is unavailable.
- **XDG Base Directory support:** frozen Linux builds store config under `$XDG_CONFIG_HOME/prompt-enhancer`, logs under `$XDG_STATE_HOME/prompt-enhancer/logs`, usage under `$XDG_DATA_HOME/prompt-enhancer/usage.json`, and autostart under `~/.config/autostart/prompt-enhancer.desktop` (portable `config.json` next to binary still takes precedence).
- **Linux selection grab & CLI flags:**
  - `--grab` IPC command grabs X11/Wayland primary selection (`QClipboard.Mode.Selection`) for desktop shortcut binding (`prompt-enhancer --grab`).
  - `--version` / `-V` and `--mcp` flags work headlessly before creating `QApplication`.
  - Tray action `Grab selection` (`Взяти виділення` in Ukrainian) on Linux and safe `closeEvent` exit when no system tray is available (e.g., default GNOME).
- **CI shell syntax check:** `bash -n install.sh uninstall.sh scripts/build_linux.sh` runs on Linux CI runners.
- **Cross-platform offline tests (`tests/test_linux_support.py`).**

### Fixed
- `app.pyw` fatal error handler falls back to `stderr` on non-Windows platforms instead of calling Win32 `MessageBoxW`.
- Settings dialog shows platform-appropriate credential store names, hotkey guidance, and autostart labels.

## [3.0.0] - 2026-12-23

### Added
- **Windows Credential Manager (`prompt_enhancer/credentials.py`):** stores API keys securely via `advapi32.dll` (`CredReadW`/`CredWriteW`/`CredDeleteW`) with fail-closed behavior and verified `v1/v2 → v3` migration that strips plaintext keys from `config.json`.
- **Prompt Engineering Engine 3.0 (`preserver.py`, `pipeline.py`, `evaluator.py`):**
  - Deterministic placeholder protection and verbatim restoration for fenced code blocks, stack traces, URLs, and Windows/Unix file paths.
  - Optional **Fast** (1 call) and **Deep** (2 calls: structured JSON analysis + prompt construction + deterministic fidelity check) pipeline modes.
  - Deterministic offline quality evaluator and 9-category regression dataset (`tests/eval_dataset.json`).
- **Modular Profile System (`profiles.py`, `profile_editor.py`):** 10 built-in versioned profiles (**General Assistant**, **Software Engineering**, **Coding Agent**, **Unity Game Development**, **AI Agent Orchestration**, **Research & Analysis**, **Technical Documentation**, **Creative Direction**, **Translate Only**, **Concise**) plus custom user JSON CRUD, import, and export.
- **Cost Management & Controlled Fallback (`pricing.py`, `usage_store.py`):** script-aware token estimates, indicative cost estimates, `max_output_tokens` across all providers, per-request/daily/monthly budgets (numeric-only `usage.json`), `enable_fallback`, and `block_expensive_fallback`.
- **Secret Guard v3 (`security.py`, `secret_dialog.py`):** `off`/`balanced`/`strict` levels, masked fragment preview dialog, DB URIs, credential assignments, Slack/Stripe/HuggingFace/Telegram/SSH/PuTTY keys, Luhn-checked payment cards & emails/IBANs in `strict`, and explicit `trust_localhost_for_secrets` opt-in.
- **Ukrainian & English Localization (`i18n.py`):** instant `EN` / `UK` interface switching including tray menu.
- **Redacting Rotating Logging (`logging_setup.py`):** scrubs secrets from rotating log files and fatal crash dialogs.
- **MCP v3:** `list_profiles`, `pipeline_mode`, and Secret Guard v3 integrated into `prompt_enhancer.mcp_server`.

### Fixed
- Upgraded simulated `Ctrl+C` from legacy `keybd_event` to Win32 `SendInput` with non-freezing modifier waits.
- Preserved desired hotkey spec on transient `RegisterHotKey` wake failures so future resume events retry cleanly.
- Broadened `strip_fences()` to support info strings with `-`, `+`, and spaces (e.g. `` ```c++ ``, `` ```plain-text ``).
- Persisted `profile_id`, `pipeline_mode`, `reply_language`, and window/splitter geometry across restarts.
- Sanitized in-memory session history entries even after "Send anyway".
- Slimmed PyInstaller `.exe` builds by excluding unused optional packages (`pygments`, `numpy`, `PIL`).

### Migration (`v2 → v3`)
- On first launch of `v3.0.0`, existing plaintext `api_key` values in `config.json` are automatically migrated into Windows Credential Manager and removed from JSON after read-back verification.
- Legacy `prompt_mode` maps automatically (`auto → general`, `coding → coding_agent`).
- Non-Windows users should provide keys via environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`).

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
