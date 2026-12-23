# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in **Prompt Enhancer**, please **do not** open a public issue with sensitive details.

Instead, report it privately via GitHub's **Security Advisories** ("Report a vulnerability" in the repository's **Security** tab). Include steps to reproduce, impact, OS/Python/Prompt Enhancer version, and redact any secrets.

## Security Architecture (v3.0)

- **OS Credential Storage:** API keys are stored in **Windows Credential Manager** via `advapi32.dll` (`CredReadW` / `CredWriteW` / `CredDeleteW`) on Windows, or **Linux Secret Service (`libsecret` / `secret-tool`)** over stdin (never command-line arguments) on Linux — never in plaintext `config.json`. If the OS credential store is unavailable (e.g., headless Linux without D-Bus/`libsecret-tools`), Prompt Enhancer **fails closed** and requires environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`).
- **Platform storage paths:** Windows uses `%APPDATA%\Prompt Enhancer\`; Linux uses XDG directories (`~/.config/prompt-enhancer/`, `~/.local/state/prompt-enhancer/logs/`, `~/.local/share/prompt-enhancer/usage.json`).
- **Migration from v1/v2:** On first startup, existing plaintext keys in `config.json` are migrated to Windows Credential Manager and removed from JSON *only after* verified read-back.
- **No silent secret bypass:** Secret Guard (`off` / `balanced` / `strict`) warns with **masked previews** before sending detected secrets to cloud providers. Localhost endpoints are **not** bypassed silently unless `trust_localhost_for_secrets` is explicitly enabled.
- **Detection limitations:** Secret Guard is regex- and heuristic-based; it reduces accidental leaks but **cannot guarantee detection of every possible secret format**.
- **Endpoint hardening:** `httpx.Client` runs with `follow_redirects=False` so API credentials are never forwarded across unexpected `3xx` redirects. Plain `http://` is rejected for remote hosts unless `allow_insecure_http` is explicitly enabled. Gemini model names are validated and URL-encoded before building URLs.
- **Log & history sanitization:** Rotating logs (`logs/prompt_enhancer.log` / `%APPDATA%\Prompt Enhancer\logs`) and in-memory session history automatically scrub detected secrets. Usage tracking (`usage.json`) stores only numeric daily/monthly counters — never prompt text.
- **Direct API calls only:** Zero telemetry, analytics, proxy servers, or mandatory local AI downloads.
