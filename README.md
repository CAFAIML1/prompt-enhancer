<div align="center">

<img src="assets/icon.png" alt="Prompt Enhancer logo" width="96" height="96" />

# Prompt Enhancer

**Turn rough Ukrainian or Russian task descriptions into crisp, structured English prompts — in one hotkey.**

[![CI](https://github.com/CAFAIML1/prompt-enhancer/actions/workflows/ci.yml/badge.svg)](https://github.com/CAFAIML1/prompt-enhancer/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/CAFAIML1/prompt-enhancer)](https://github.com/CAFAIML1/prompt-enhancer/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20(Qt%206)-41CD52?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

*Save tokens, reduce ambiguity, and get noticeably better answers from Codex, Claude, Gemini, and ChatGPT without leaving your editor.*

<br />

<img src="assets/screenshot-dark.png" alt="Prompt Enhancer dark theme screenshot" width="760" />

</div>

---

## Why Prompt Enhancer?

1. **Lower token usage:** Cyrillic text typically costs **1.3–2× more tokens** than equivalent English across modern tokenizers.
2. **Higher AI output quality:** Frontier models follow structured English instructions and technical terminology more reliably.
3. **Zero copy-paste friction:** Instead of opening a separate chat to ask *"write me an English prompt for this"*, highlight your messy draft, press **`Ctrl+Alt+E`**, review/edit, and paste straight into Codex, Antigravity, Claude, or ChatGPT.

## Features

- **Native Desktop GUI (`PySide6 / Qt 6`)** with **Dark** (default) and **Light** themes
- **Global Hotkey (`Ctrl+Alt+E`)** with **sleep/wake auto-recovery** (`WM_POWERBROADCAST`) that grabs selected text from non-terminal apps (skips Windows Terminal, `cmd`, PowerShell, and `mintty`)
- **Silent Clipboard Preservation:** automatically saves and restores your existing clipboard (`text`, `HTML`, `URLs`, `images`) after grabbing selected text
- **Secret Guard:** detects API keys, private keys, GitHub tokens, AWS keys, and JWTs before sending to cloud providers, offering one-click **Redact & Send** (automatically skipped for local `localhost` / `127.0.0.1` models)
- **Prompt Modes:** switch between **Auto**, **Coding Agent**, **Translate Only**, and **Concise** right in the header
- **Live Feedback & Cancel:** indeterminate progress bar, elapsed timer, and one-click **Cancel** so you never wonder if the app froze
- **In-Memory Session History:** restore any of your last 20 rewrites from the `History` menu (never saved to disk)
- **System Tray Icon** with `Open`, `Settings...`, and `Quit` menu + single-instance IPC (`QLocalServer`)
- **Modular LLM Providers** (powered by **`httpx`** with real socket cancellation, redirect blocking, HTTPS-by-default enforcement, exponential backoff + jitter, `Retry-After`, and real token usage display):
  - **Gemini** (default, fast `gemini-flash-lite-latest` with free tier available)
  - **OpenAI** (`gpt-4o-mini`, `gpt-4.1-mini`, etc.)
  - **Anthropic** (`claude-haiku-4-5`, `claude-sonnet-4-5`)
  - **OpenAI-compatible** (`Ollama`, `OpenRouter`, `LM Studio` — API key optional for local servers)
- **Resilient Requests:** Automatic retries with backoff and fallback model switching on `404` / `429` / `500` / `502` / `503` / `504`
- **Safe Rewriting:** Preserves code, file paths, commands, logs, and quoted text verbatim; never invents requirements; adds `Reply in Ukrainian.` / `Reply in Russian.` automatically
- **Settings UI:** Live `Test connection` button, configurable hotkey, theme, temperature, timeouts, retries, and Windows autostart toggle
- **MCP Server Support:** built-in stdio **Model Context Protocol** server (`prompt-enhancer-mcp`) so Antigravity, Claude Desktop, Cursor, and Codex can automate prompt rewriting and local secret scanning

## How It Works

```mermaid
flowchart LR
    A["Draft task (UA / RU)"] -->|"Select + Ctrl+Alt+E"| B["Prompt Enhancer GUI"]
    B -->|"HTTPS API"| C["Fast LLM (Gemini / OpenAI / Anthropic / Local)"]
    C -->|"Structured English prompt"| D["Review & Edit"]
    D -->|"Ctrl+Shift+Enter"| E["Clipboard + Focus Restored"]
    E -->|"Ctrl+V"| F["Codex / Claude / Gemini / ChatGPT"]
```

## Quick Start

### Option 1: Standalone `.exe` (Recommended for Windows)

1. Get a free Gemini API key at [Google AI Studio](https://aistudio.google.com/apikey) (or configure OpenAI / Anthropic / Ollama in Settings).
2. Download `Prompt Enhancer.exe` from the **Releases** page — or build it locally:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
   ```
3. Launch **Prompt Enhancer** from the Desktop, Start Menu, or System Tray.

### Option 2: Run from Source

```powershell
git clone https://github.com/CAFAIML1/prompt-enhancer.git
cd prompt-enhancer
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` installs `PySide6`, creates **Startup** (`--minimized`) and **Start Menu** shortcuts, and launches the app.

### Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

## Keyboard Shortcuts

| Shortcut | Scope | Action |
|---|---|---|
| `Ctrl+Alt+E` | Global | Grab selected text (outside terminals) and open the window |
| `Ctrl+Enter` | In app | Enhance source text into an English prompt |
| `Ctrl+Shift+Enter` | In app | Copy enhanced prompt, hide window, and restore focus |
| `Ctrl+,` | In app | Open Settings |
| `Esc` | In app | Hide window to the system tray |

## Supported Providers

| Provider | Default Model | API Key Source | Env Var Fallback |
|---|---|---|---|
| **Gemini** | `gemini-flash-lite-latest` | [Google AI Studio](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` |
| **OpenAI** | `gpt-4o-mini` | [OpenAI Platform](https://platform.openai.com/api-keys) | `OPENAI_API_KEY` |
| **Anthropic** | `claude-haiku-4-5` | [Anthropic Console](https://console.anthropic.com/settings/keys) | `ANTHROPIC_API_KEY` |
| **OpenAI-compatible** | `qwen2.5:7b` | Optional (e.g., local [Ollama](https://ollama.com) / [OpenRouter](https://openrouter.ai/keys)) | — |

## MCP Integration (Automation)

Prompt Enhancer ships a built-in stdio **Model Context Protocol (MCP)** server exposing:
- **Tools:** `enhance_prompt`, `scan_secrets`, `list_modes`, `get_provider_status` (never exposes API keys)
- **Prompts:** `enhance-auto`, `enhance-coding`, `enhance-translate`, `enhance-concise`
- **Resources:** `prompt-enhancer://config/summary`, `prompt-enhancer://modes`

Run directly:
```powershell
python -m prompt_enhancer.mcp_server
# or after pip install:
prompt-enhancer-mcp
```

Add to Antigravity / Claude Desktop / Cursor (`mcp_config.json`):
```json
{
  "mcpServers": {
    "prompt-enhancer": {
      "command": "python",
      "args": ["-m", "prompt_enhancer.mcp_server"]
    }
  }
}
```

Or to Codex (`~/.codex/config.toml`):
```toml
[mcp_servers.prompt_enhancer]
command = "python"
args = ["-m", "prompt_enhancer.mcp_server"]
```

## Standalone `.exe` & Configuration

Everything can be edited directly in **Settings** (`Ctrl+,`). The template is available in [`config.example.json`](config.example.json).

- **Running from source:** uses `./config.json` (git-ignored).
- **Running `.exe`:** uses `%APPDATA%\Prompt Enhancer\config.json`.
- **Portable `.exe` mode:** place a `config.json` next to `Prompt Enhancer.exe` and it takes priority automatically.
- **Automatic recovery:** v1 configs are migrated cleanly to v2; corrupt JSON files are backed up to `config.json.bak` and reset safely; writes are atomic (temp file + `os.replace`).

## Project Structure

```text
prompt-enhancer/
├── app.pyw                     # Windowed entry point with Win32 crash dialog
├── prompt_enhancer.pyw         # Backwards-compatible v1 launch shim
├── build_exe.ps1               # PyInstaller .exe builder + shortcut installer
├── install.ps1                 # Source installer (PySide6 + shortcuts)
├── uninstall.ps1               # Clean shutdown + shortcut remover
├── config.example.json         # Clean v2 config template (no secrets)
├── pyproject.toml              # Package metadata, Ruff & pytest config
├── requirements.txt            # Runtime dependency (PySide6)
├── requirements-dev.txt        # Dev dependencies (pytest, ruff, pre-commit, pyinstaller)
├── prompt_enhancer/
│   ├── __main__.py             # Allows `python -m prompt_enhancer`
│   ├── app.py                  # Bootstrap, single-instance IPC, system tray
│   ├── cancellation.py         # CancellationToken with active socket closer
│   ├── config.py               # v2 schema, migration, atomic I/O, autostart
│   ├── icons.py                # Programmatic vector app icon
│   ├── main_window.py          # Main editor window & async EnhanceWorker
│   ├── mcp_server.py           # Stdio MCP server (JSON-RPC 2.0)
│   ├── prompts.py              # System prompt templates & cleanup helpers
│   ├── providers.py            # httpx adapters (Gemini, OpenAI, Anthropic, Local)
│   ├── security.py             # Secret Guard detection, redaction & local check
│   ├── settings_dialog.py      # 2-tab Settings UI + connection tester
│   ├── styles.py               # Dark & Light QSS stylesheets
│   └── win32_hotkey.py         # Win32 hotkey, selection grabber & focus helpers
├── scripts/
│   ├── build_icon.py           # Multi-resolution .ico generator (16–256 px)
│   └── generate_assets.py      # Generates assets/icon.png & screenshot-dark.png
├── tests/                      # Offline unit & offscreen Qt GUI tests
└── .github/                    # CI/Release workflows & issue/PR templates
```

## Development & Testing

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pre-commit install

# Lint & format check
ruff format --check .
ruff check .

# Run offline tests (works on Windows and Linux)
$env:QT_QPA_PLATFORM = "offscreen"
pytest -v
```

## Security & Privacy

- Requests go directly from your machine to your configured LLM endpoint — no proxy servers, analytics, or telemetry.
- Only `http://` and `https://` URLs are accepted for custom OpenAI-compatible endpoints, and Gemini model names are validated before URL construction.
- See [SECURITY.md](SECURITY.md) for details and vulnerability reporting.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request.

## License

Licensed under the [MIT License](LICENSE) — Copyright © 2026 CAFAIML.
