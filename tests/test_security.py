"""Tests for Secret Guard detection, redaction, and local provider detection."""

from prompt_enhancer.config import default_config
from prompt_enhancer.security import detect_secrets, is_local_provider, redact_secrets


def _sample_values() -> dict[str, str]:
    # Assembled dynamically so static scanners do not flag synthetic test fixtures.
    return {
        "google": "AIza" + "0123456789abcdefGHIJKLMNO",
        "openai": "sk-" + "proj-" + "abcdefghijklmnopqrstuvwxyz1234",
        "github": "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345",
        "aws": "AKIA" + "0123456789ABCDEF",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF1234567890",
        "pem": (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtest\n-----END RSA PRIVATE KEY-----"
        ),
    }


def test_detect_secrets_clean_text():
    assert detect_secrets("Please add retry logic with exponential backoff to api.py") == []
    assert detect_secrets("") == []


def test_detect_secrets_identifies_all_patterns():
    samples = _sample_values()
    combined = "\n".join(samples.values())
    labels = detect_secrets(combined)
    assert "Private key block" in labels
    assert "Google API key" in labels
    assert "OpenAI/Anthropic API key" in labels
    assert "GitHub token" in labels
    assert "AWS access key" in labels
    assert "JWT token" in labels


def test_redact_secrets_replaces_values_and_keeps_context():
    samples = _sample_values()
    source = f"Fix auth using {samples['google']} and {samples['github']} in config.py"
    cleaned = redact_secrets(source)
    assert samples["google"] not in cleaned
    assert samples["github"] not in cleaned
    assert "<REDACTED_API_KEY>" in cleaned
    assert "<REDACTED_TOKEN>" in cleaned
    assert "Fix auth using" in cleaned
    assert "in config.py" in cleaned


def test_is_local_provider():
    cfg = default_config()
    assert not is_local_provider(cfg)

    cfg["active_provider"] = "openai_compatible"
    for url in (
        "http://localhost:11434/v1",
        "http://127.0.0.1:1234/v1",
        "http://[::1]:8080/v1",
    ):
        cfg["providers"]["openai_compatible"]["base_url"] = url
        assert is_local_provider(cfg)

    cfg["providers"]["openai_compatible"]["base_url"] = "https://openrouter.ai/api/v1"
    assert not is_local_provider(cfg)
