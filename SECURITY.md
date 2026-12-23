# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in **Prompt Enhancer**, please **do not** open a public issue with sensitive details.

Instead, report it privately via GitHub's **Security Advisories** ("Report a vulnerability" in the repository's **Security** tab), or contact the maintainer directly. Include:

- A description of the issue and its potential impact.
- Steps to reproduce or a minimal proof of concept.
- Your OS, Python version, and Prompt Enhancer version (source or `.exe`).

You can expect an initial response as soon as possible, and coordinated disclosure once a fix is ready.

## Privacy & Local Security Model

- **Direct API calls only:** Prompt Enhancer sends text strictly to the LLM endpoint you configure (Gemini, OpenAI, Anthropic, or your chosen OpenAI-compatible URL). There is no telemetry, analytics, or proxy server.
- **Local secret storage:** API keys are stored locally in `config.json` (or `%APPDATA%\Prompt Enhancer\config.json` for `.exe` builds) and can alternatively be supplied via environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`).
- **Endpoint hardening:** Only `http://` and `https://` URLs are allowed for custom OpenAI-compatible endpoints, and Gemini model names are validated and URL-encoded before building request URLs.
- **Terminal safety:** Global hotkey auto-copy skips known terminal window classes so `Ctrl+C` never terminates running CLI commands.

## Never Commit Your Config

`config.json` is listed in `.gitignore`. Always verify `git status` before pushing changes and use `config.example.json` as a template.
