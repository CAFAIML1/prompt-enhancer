"""Tests for Secret Guard v3 detection, levels, masked previews, and redaction."""

from prompt_enhancer.config import default_config
from prompt_enhancer.security import (
    detect_secrets,
    is_local_provider,
    redact_secrets,
    scan_secrets,
    should_skip_secret_guard,
)


def _sample_values() -> dict[str, str]:
    # Assembled dynamically so static scanners do not flag synthetic fixtures.
    return {
        "google": "AIza" + "0123456789abcdefGHIJKLMNO",
        "openai": "sk-" + "proj-" + "abcdefghijklmnopqrstuvwxyz1234",
        "github": "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345",
        "aws": "AKIA" + "0123456789ABCDEF",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF1234567890",
        "db": "postgresql://" + "admin:s3cr3tP4ss" + "@db.internal:5432/app",
        "cred": "api_key" + " = " + "mySuperLongKey123",
        "pem": (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtest\n-----END RSA PRIVATE KEY-----"
        ),
        "email": "user" + "@" + "example.com",
    }


def test_detect_secrets_clean_text():
    assert detect_secrets("Please add retry logic with exponential backoff to api.py") == []
    assert detect_secrets("") == []


def test_scan_secrets_returns_masked_previews():
    samples = _sample_values()
    findings = scan_secrets(samples["google"], level="balanced")
    assert len(findings) == 1
    assert findings[0].label == "Google API key"
    assert samples["google"] not in findings[0].masked_preview
    assert "…" in findings[0].masked_preview


def test_balanced_vs_strict_levels():
    samples = _sample_values()
    combined = "\n".join(samples.values())

    bal_labels = detect_secrets(combined, level="balanced")
    assert "Private key block" in bal_labels
    assert "Google API key" in bal_labels
    assert "Database connection URI" in bal_labels
    assert "Credential assignment" in bal_labels
    assert "Email address" not in bal_labels

    strict_labels = detect_secrets(combined, level="strict")
    assert "Email address" in strict_labels
    assert detect_secrets(combined, level="off") == []


def test_redact_secrets_replaces_values_and_keeps_context():
    samples = _sample_values()
    source = f"Fix auth using {samples['google']} and {samples['github']} in config.py"
    cleaned = redact_secrets(source)
    assert samples["google"] not in cleaned
    assert samples["github"] not in cleaned
    assert "<REDACTED_API_KEY>" in cleaned
    assert "<REDACTED_TOKEN>" in cleaned
    assert "in config.py" in cleaned


def test_explicit_localhost_secret_guard_policy():
    cfg = default_config()
    assert not is_local_provider(cfg)
    assert not should_skip_secret_guard(cfg)

    cfg["active_provider"] = "openai_compatible"
    cfg["providers"]["openai_compatible"]["base_url"] = "http://localhost:11434/v1"
    assert is_local_provider(cfg)
    # No longer bypassed silently by default!
    assert not should_skip_secret_guard(cfg)

    cfg["trust_localhost_for_secrets"] = True
    assert should_skip_secret_guard(cfg)
