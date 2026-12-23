"""Local secret detection, redaction, and local-endpoint helpers."""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Each tuple: (human-readable label, compiled regex, replacement placeholder)
_SECRET_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "Private key block",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "<REDACTED_PRIVATE_KEY>",
    ),
    (
        "Google API key",
        re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
        "<REDACTED_API_KEY>",
    ),
    (
        "OpenAI/Anthropic API key",
        re.compile(r"\bsk-(?:ant-|proj-)?[0-9A-Za-z\-_]{20,}\b"),
        "<REDACTED_API_KEY>",
    ),
    (
        "GitHub token",
        re.compile(
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{20,}\b|\bgithub_pat_[0-9A-Za-z_]{20,}\b"
        ),
        "<REDACTED_TOKEN>",
    ),
    (
        "AWS access key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "<REDACTED_AWS_KEY>",
    ),
    (
        "JWT token",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
        "<REDACTED_JWT>",
    ),
)


def is_local_provider(cfg: dict[str, Any]) -> bool:
    """Return True if the active provider targets a local loopback endpoint."""
    provider_id = cfg.get("active_provider", "gemini")
    if provider_id != "openai_compatible":
        return False
    base_url = str(cfg.get("providers", {}).get(provider_id, {}).get("base_url", "") or "").strip()
    if not base_url:
        return False
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").lower()
    return host in _LOCAL_HOSTS


def detect_secrets(text: str) -> list[str]:
    """Return deduplicated labels for potential secrets found in ``text``.

    Never returns the matched secret values themselves.
    """
    if not text:
        return []
    found: list[str] = []
    for label, pattern, _placeholder in _SECRET_RULES:
        if pattern.search(text):
            found.append(label)
    return found


def redact_secrets(text: str) -> str:
    """Replace detected secret patterns in ``text`` with safe placeholders."""
    redacted = text
    for _label, pattern, placeholder in _SECRET_RULES:
        redacted = pattern.sub(placeholder, redacted)
    return redacted
