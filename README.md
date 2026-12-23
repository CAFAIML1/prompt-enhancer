<div align="center">

<img src="assets/icon.png" alt="Prompt Enhancer logo" width="96" height="96" />

# Prompt Enhancer

**Turn rough Ukrainian or Russian task descriptions into crisp, structured English prompts — in one hotkey.**

[![CI](https://github.com/CAFAIML1/prompt-enhancer/actions/workflows/ci.yml/badge.svg)](https://github.com/CAFAIML1/prompt-enhancer/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/CAFAIML1/prompt-enhancer)](https://github.com/CAFAIML1/prompt-enhancer/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux-0078D6?logo=linux&logoColor=white)](https://github.com/CAFAIML1/prompt-enhancer/releases)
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

- **OS Credential Storage:** API keys are stored in **Windows Credential Manager** (`advapi32.dll`) on Windows or **Linux Secret Service** (`libsecret` / `secret-tool`) on Linux — never in plaintext `config.json` (fail-closed; env vars supported as alternative)
- **Secret Guard v3:** `off` / `balanced` / `strict` detection levels with **masked preview dialog** and one-click **Redact & Send** (DB URIs, API keys, OAuth/JWT, SSH/PEM/PuTTY, credential assignments; strict adds email/card/IBAN). Localhost is no longer bypassed silently without explicit opt-in
- **Deterministic Technical Preservation:** masks fenced code blocks, stack traces, URLs, and file paths with `[[PE_KEEP_N]]` tokens before calling any LLM and restores them verbatim — plus fidelity warnings if identifiers or negative restrictions drop
- **Fast / Deep Pipeline:** **Fast** (1 LLM call) for everyday tasks or **Deep** (2 calls: structured intent/requirement extraction + prompt construction + ambiguity/assumption notes) for complex specs
- **10 Modular Profiles + Editor:** built-in profiles for **General Assistant**, **Software Engineering**, **Coding Agent**, **Unity Game Dev**, **AI Agent Orchestration**, **Research & Analysis**, **Technical Docs**, **Creative Direction**, **Translate Only**, and **Concise** — plus custom JSON create/edit/import/export
- **Cost Management & Controlled Fallback:** pre-flight `~estimate` tokens/cost, real API token usage, `max_output_tokens`, per-request/daily/monthly budgets (`usage.json` stores numbers only), `enable_fallback`, and `block_expensive_fallback`
- **Localization (`EN` / `UK`):** switch interface language between English and Ukrainian instantly in Settings
- **Native Desktop GUI (`PySide6 / Qt 6`)** with **Dark** (default) and **Light** themes, persistent window/splitter geometry, `Retry`, `Cancel` (real socket close via `httpx`), progress bar, and secret-sanitized in-memory `History`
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

`install.ps1` installs runtime dependencies (`PySide6`, `httpx`), creates **Startup** (`--minimized`) and **Start Menu** shortcuts, and launches the app.

### Linux (`.deb`, Portable `.tar.gz`, or Source)

**Option A — Debian / Ubuntu (`.deb`):**
```bash
sudo apt install ./prompt-enhancer_3.1.0_amd64.deb
# Optional, for desktop keyring storage:
sudo apt install libsecret-tools
```

**Option B — Portable tarball (`.tar.gz`, any x86_64 Linux):**
```bash
tar -xzf prompt-enhancer-linux-x86_64.tar.gz
cd prompt-enhancer-linux-x86_64
./install.sh          # add --autostart to launch minimized on login
```

**Option C — Run from source:**
```bash
git clone https://github.com/CAFAIML1/prompt-enhancer.git
cd prompt-enhancer
./install.sh
```

**Uninstall (Linux):**
```bash
./uninstall.sh
# or for .deb:
sudo apt remove prompt-enhancer
```

**Global shortcut on Linux (X11 / Wayland):**
Bind `Ctrl+Alt+E` in your desktop settings (GNOME Settings → Keyboard, KDE Shortcuts, Sway, or Hyprland) to:
```bash
prompt-enhancer --grab
```
The `--grab` flag reads your current X11/Wayland primary selection and triggers enhancement automatically.

**Standalone CLI & MCP:**
```bash
prompt-enhancer --version
prompt-enhancer-mcp        # or: prompt-enhancer --mcp
```

### Uninstall (Windows)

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
- **Tools:** `enhance_prompt` (supports `mode`/profile ID, `pipeline_mode`: `fast`/`deep`, `reply_language`, `redact_secrets`), `scan_secrets` (`balanced`/`strict`), `list_modes`, `list_profiles`, `get_provider_status` (never exposes API keys)
- **Prompts:** `enhance-<profile_id>` for every built-in and custom profile (e.g., `enhance-general`, `enhance-coding_agent`, `enhance-unity_gamedev`, `enhance-translate`, `enhance-concise`)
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
- **Running packaged binary:** uses `%APPDATA%\Prompt Enhancer\config.json` (Windows) or `$XDG_CONFIG_HOME/prompt-enhancer/config.json` (Linux; `~/.config/prompt-enhancer/config.json`).
- **Portable mode:** place a `config.json` next to `Prompt Enhancer.exe` or `prompt-enhancer` and it takes priority automatically.
- **Automatic recovery:** v1/v2 configs are migrated cleanly to v3 (plaintext API keys are moved to the OS credential store and removed from `config.json` after read-back verification); corrupt JSON files are backed up to `config.json.bak` and reset safely; writes are atomic (temp file + `os.replace`).

## Project Structure

```text
prompt-enhancer/
├── app.pyw                     # Primary GUI/CLI entry point (Windows & Linux)
├── prompt_enhancer.pyw         # Backwards-compatible v1 launch shim
├── build_exe.ps1               # PyInstaller .exe builder + shortcut installer (Windows)
├── install.ps1                 # Source installer (Windows)
├── uninstall.ps1               # Clean shutdown + shortcut remover (Windows)
├── install.sh                  # Bundle/source installer (Linux)
├── uninstall.sh                # Clean shutdown + user file remover (Linux)
├── packaging/linux/            # Freedesktop .desktop entry
├── config.example.json         # Clean v3 config template (no secrets)
├── pyproject.toml              # Package metadata, Ruff & pytest config
├── requirements.txt            # Runtime dependencies (PySide6, httpx)
├── requirements-dev.txt        # Dev dependencies (pytest, ruff, pre-commit, pyinstaller)
├── prompt_enhancer/
│   ├── __main__.py             # Allows `python -m prompt_enhancer`
│   ├── app.py                  # Bootstrap, logging, single-instance IPC, tray
│   ├── cancellation.py         # CancellationToken with active socket closer
│   ├── config.py               # v3 schema, vault migration, atomic I/O, autostart
│   ├── credentials.py          # Win32 Credential Manager (fail-closed)
│   ├── evaluator.py            # Offline deterministic prompt quality evaluator
│   ├── i18n.py                 # English / Ukrainian UI translations
│   ├── icons.py                # Programmatic vector app icon
│   ├── logging_setup.py        # Rotating logs with secret redaction filter
│   ├── main_window.py          # Main window, profiles, Fast/Deep, cost & notes UI
│   ├── mcp_server.py           # Stdio MCP server (JSON-RPC 2.0)
│   ├── pipeline.py             # Fast (1-call) & Deep (2-call) orchestration
│   ├── preserver.py            # Deterministic code/path/URL/traceback preserver
│   ├── pricing.py              # Script-aware token/cost estimator & fallback guard
│   ├── profile_editor.py       # Profile CRUD & JSON import/export dialog
│   ├── profiles.py             # 10 versioned built-in + custom profile store
│   ├── prompts.py              # Legacy prompt helpers & fence cleanup
│   ├── providers.py            # httpx adapters (Gemini, OpenAI, Anthropic, Local)
│   ├── secret_dialog.py        # Masked Secret Guard preview dialog
│   ├── security.py             # Secret Guard v3 (levels, Luhn, redaction)
│   ├── settings_dialog.py      # 4-tab Settings (Keys, Security, Cost, General)
│   ├── styles.py               # Dark & Light QSS stylesheets
│   ├── usage_store.py          # Daily/monthly numeric budget tracker
│   └── win32_hotkey.py         # Win32 hotkey, SendInput, clipboard & wake recovery
├── scripts/
│   ├── build_icon.py           # Multi-resolution .ico generator (16–256 px)
│   ├── build_linux.sh          # PyInstaller + .tar.gz + .deb builder (Linux)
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

- **OS credential storage:** API keys are stored in **Windows Credential Manager** (`advapi32.dll`) on Windows or **Linux Secret Service** (`libsecret` / `secret-tool` over stdin, never argv) on Linux — never in plaintext `config.json`, failing closed to environment variables if unavailable.
- **Secret Guard v3:** warns with **masked previews** before sending detected secrets to cloud providers (`off` / `balanced` / `strict`), with explicit `trust_localhost_for_secrets` opt-in.
- **Endpoint hardening:** `httpx` runs with `follow_redirects=False` and HTTPS-by-default enforcement for remote hosts; Gemini model names are validated and URL-encoded before requests.
- **Redacted logs & history:** rotating logs and in-memory session history scrub detected secrets; `usage.json` stores numeric counters only.
- **Direct API calls only:** zero telemetry, analytics, proxy servers, or mandatory local AI downloads.
- See [SECURITY.md](SECURITY.md) for details and vulnerability reporting.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request.

## License

Licensed under the [MIT License](LICENSE) — Copyright © 2026 CAFAIML.
