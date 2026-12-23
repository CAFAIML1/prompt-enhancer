"""Secret Guard v3: configurable secret/PII detection, masked previews, and redaction.

Important: regex-based detection reduces accidental exposure but cannot guarantee
identification of every possible secret format.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SECRET_GUARD_LEVELS = ("off", "balanced", "strict")


@dataclass(frozen=True)
class SecretFinding:
    """A single detected sensitive fragment (always stores a masked preview)."""

    label: str
    masked_preview: str
    start: int
    end: int
    placeholder: str
    level: str


def _is_valid_luhn(value: str) -> bool:
    digits = [int(ch) for ch in value if ch.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    total = 0
    parity = len(digits) % 2
    for idx, digit in enumerate(digits):
        d = digit
        if idx % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mask_preview(raw: str) -> str:
    compact = " ".join(raw.split())
    if len(compact) <= 8:
        return "*" * len(compact)
    return f"{compact[:4]}…{compact[-3:]}"


# (label, compiled regex, replacement placeholder, min_level, optional validator)
_Rule = tuple[str, re.Pattern[str], str, str, Any]

_SECRET_RULES: tuple[_Rule, ...] = (
    (
        "Private key block",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "<REDACTED_PRIVATE_KEY>",
        "balanced",
        None,
    ),
    (
        "PuTTY private key",
        re.compile(r"PuTTY-User-Key-File-\d+:[\s\S]{10,}"),
        "<REDACTED_PRIVATE_KEY>",
        "balanced",
        None,
    ),
    (
        "SSH public/private key line",
        re.compile(r"\bssh-(?:rsa|ed25519|ecdsa)\s+[A-Za-z0-9+/=]{40,}"),
        "<REDACTED_SSH_KEY>",
        "balanced",
        None,
    ),
    (
        "Google API key",
        re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
        "<REDACTED_API_KEY>",
        "balanced",
        None,
    ),
    (
        "OpenAI/Anthropic API key",
        re.compile(r"\bsk-(?:ant-|proj-)?[0-9A-Za-z\-_]{20,}\b"),
        "<REDACTED_API_KEY>",
        "balanced",
        None,
    ),
    (
        "Stripe live key",
        re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b"),
        "<REDACTED_API_KEY>",
        "balanced",
        None,
    ),
    (
        "Slack token",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"),
        "<REDACTED_TOKEN>",
        "balanced",
        None,
    ),
    (
        "GitHub token",
        re.compile(
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{20,}\b|\bgithub_pat_[0-9A-Za-z_]{20,}\b"
        ),
        "<REDACTED_TOKEN>",
        "balanced",
        None,
    ),
    (
        "HuggingFace token",
        re.compile(r"\bhf_[0-9A-Za-z]{20,}\b"),
        "<REDACTED_TOKEN>",
        "balanced",
        None,
    ),
    (
        "Telegram bot token",
        re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"),
        "<REDACTED_TOKEN>",
        "balanced",
        None,
    ),
    (
        "AWS access key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "<REDACTED_AWS_KEY>",
        "balanced",
        None,
    ),
    (
        "JWT token",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
        "<REDACTED_JWT>",
        "balanced",
        None,
    ),
    (
        "Bearer authorization header",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*"),
        "Bearer <REDACTED_TOKEN>",
        "balanced",
        None,
    ),
    (
        "Database connection URI",
        re.compile(
            r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqps?)://[^:\s/@]+:[^@\s]+@[^\s'\"]+",
            re.IGNORECASE,
        ),
        "<REDACTED_DB_URI>",
        "balanced",
        None,
    ),
    (
        "Credential assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api_?key|access_?token|client_?secret)"
            r"\s*[:=]\s*['\"]?[^\s'\";,]{6,}['\"]?"
        ),
        "<REDACTED_CREDENTIAL>",
        "balanced",
        None,
    ),
    # Strict-only PII patterns
    (
        "Email address",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "<REDACTED_EMAIL>",
        "strict",
        None,
    ),
    (
        "Payment card number",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
        "<REDACTED_CARD>",
        "strict",
        _is_valid_luhn,
    ),
    (
        "IBAN",
        re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
        "<REDACTED_IBAN>",
        "strict",
        None,
    ),
)


def _rule_enabled(rule_level: str, active_level: str) -> bool:
    if active_level == "off":
        return False
    if active_level == "strict":
        return True
    return rule_level == "balanced"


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


def should_skip_secret_guard(cfg: dict[str, Any]) -> bool:
    """Return True when Secret Guard should be bypassed under explicit policy."""
    level = str(cfg.get("secret_guard_level", "balanced") or "balanced")
    if not cfg.get("secret_guard", True) or level == "off":
        return True
    return is_local_provider(cfg) and bool(cfg.get("trust_localhost_for_secrets", False))


def scan_secrets(text: str, level: str = "balanced") -> list[SecretFinding]:
    """Scan ``text`` and return masked :class:`SecretFinding` instances."""
    if not text or level == "off":
        return []
    findings: list[SecretFinding] = []
    for label, pattern, placeholder, rule_level, validator in _SECRET_RULES:
        if not _rule_enabled(rule_level, level):
            continue
        for match in pattern.finditer(text):
            raw = match.group(0)
            if validator is not None and not validator(raw):
                continue
            findings.append(
                SecretFinding(
                    label=label,
                    masked_preview=_mask_preview(raw),
                    start=match.start(),
                    end=match.end(),
                    placeholder=placeholder,
                    level=rule_level,
                )
            )
    findings.sort(key=lambda f: f.start)
    return findings


def detect_secrets(text: str, level: str = "balanced") -> list[str]:
    """Return deduplicated labels for potential secrets found in ``text``."""
    seen: list[str] = []
    for finding in scan_secrets(text, level=level):
        if finding.label not in seen:
            seen.append(finding.label)
    return seen


def redact_secrets(text: str, level: str = "balanced") -> str:
    """Replace detected secret patterns in ``text`` with safe placeholders."""
    if not text or level == "off":
        return text
    redacted = text
    for _label, pattern, placeholder, rule_level, validator in _SECRET_RULES:
        if not _rule_enabled(rule_level, level):
            continue

        def _replace(match: re.Match[str], ph: str = placeholder, val: Any = validator) -> str:
            raw = match.group(0)
            if val is not None and not val(raw):
                return raw
            return ph

        redacted = pattern.sub(_replace, redacted)
    return redacted
