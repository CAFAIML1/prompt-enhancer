"""Offline tests for LLM provider routing, retries, fallbacks, and URL validation."""

import io
import urllib.error
from unittest.mock import patch

import pytest

from prompt_enhancer import providers


def test_retry_and_fallback_on_503():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url):
        calls.append(model)
        if model == "m1":
            raise providers.ProviderError("overloaded", 503)
        return "```markdown\nRewritten prompt\n```"

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers.time, "sleep", lambda _: None),
    ):
        text, used = providers._enhance_with_provider(
            "gemini",
            {"api_key": "k", "model": "m1", "fallback_models": ["m2"]},
            "src",
            "auto",
            0.3,
            10,
            2,
        )
    assert text == "Rewritten prompt"
    assert used == "m2"
    assert calls == ["m1", "m1", "m2"]


def test_404_switches_immediately_without_retry():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url):
        calls.append(model)
        if model == "m1":
            raise providers.ProviderError("not found", 404)
        return "ok-from-m2"

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers.time, "sleep", lambda _: None),
    ):
        text, used = providers._enhance_with_provider(
            "gemini",
            {"api_key": "k", "model": "m1", "fallback_models": ["m2"]},
            "src",
            "auto",
            0.3,
            10,
            3,
        )
    assert text == "ok-from-m2"
    assert used == "m2"
    assert calls == ["m1", "m2"]


def test_400_raises_immediately_without_fallback():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url):
        calls.append(model)
        raise providers.ProviderError("bad request", 400)

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers.time, "sleep", lambda _: None),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._enhance_with_provider(
            "gemini",
            {"api_key": "k", "model": "m1", "fallback_models": ["m2"]},
            "src",
            "auto",
            0.3,
            10,
            2,
        )
    assert exc_info.value.code == 400
    assert calls == ["m1"]


def test_wrapped_timeout_in_urlerror_maps_to_504():
    with (
        patch.object(
            providers.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError(TimeoutError("timed out")),
        ),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._post_json("https://example.com/api", {}, {}, 5, "Test")
    assert exc_info.value.code == 504


def test_rejects_non_http_base_url():
    with pytest.raises(providers.ProviderError, match="http/https"):
        providers._call_openai_compatible("", "model", "sys", "src", 0.3, 5, "file:///etc/passwd")


def test_rejects_invalid_gemini_model_traversal():
    with pytest.raises(providers.ProviderError, match="Invalid Gemini model"):
        providers._call_gemini("secret-key", "../other-endpoint", "sys", "src", 0.3, 5)


def test_all_four_providers_payloads_and_headers():
    captured: list[tuple[str, dict[str, str], dict, str]] = []

    def fake_post(url, headers, body, timeout_sec, label):
        captured.append((url, headers, body, label))
        if "generativelanguage" in url:
            return {"candidates": [{"content": {"parts": [{"text": "gem-out"}]}}]}
        if "anthropic" in url:
            return {"content": [{"type": "text", "text": "ant-out"}]}
        return {"choices": [{"message": {"content": "oai-out"}}]}

    with patch.object(providers, "_post_json", fake_post):
        assert providers._call_gemini("gk", "gmodel", "sys", "usr", 0.3, 10) == "gem-out"
        assert providers._call_openai("ok", "omodel", "sys", "usr", 0.3, 10) == "oai-out"
        assert providers._call_anthropic("ak", "amodel", "sys", "usr", 0.3, 10) == "ant-out"
        assert (
            providers._call_openai_compatible(
                "", "lmodel", "sys", "usr", 0.3, 10, "http://localhost:11434/v1"
            )
            == "oai-out"
        )
        assert (
            providers._call_openai_compatible(
                "rk", "rmodel", "sys", "usr", 0.3, 10, "https://openrouter.ai/api/v1/"
            )
            == "oai-out"
        )

    assert captured[0][1] == {"x-goog-api-key": "gk"}
    assert captured[1][1] == {"Authorization": "Bearer ok"}
    assert captured[1][0] == "https://api.openai.com/v1/chat/completions"
    assert captured[2][1]["x-api-key"] == "ak"
    assert captured[2][1]["anthropic-version"] == "2023-06-01"
    assert "Authorization" not in captured[3][1]
    assert captured[3][0] == "http://localhost:11434/v1/chat/completions"
    assert captured[4][1] == {"Authorization": "Bearer rk"}
    assert captured[4][0] == "https://openrouter.ai/api/v1/chat/completions"


def test_http_error_does_not_leak_api_key():
    dummy_key = "test-placeholder-token-12345"
    err = urllib.error.HTTPError(
        url="https://api.openai.com/v1/chat/completions",
        code=401,
        msg="Unauthorized",
        hdrs=None,
        fp=io.BytesIO(b'{"error": {"message": "Incorrect API key provided."}}'),
    )
    with (
        patch.object(providers.urllib.request, "urlopen", side_effect=err),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._call_openai(dummy_key, "gpt-4o-mini", "sys", "src", 0.3, 5)
    assert exc_info.value.code == 401
    assert dummy_key not in str(exc_info.value)
