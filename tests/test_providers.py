"""Offline tests for httpx-based LLM providers, cancellation, security policy, and usage."""

import json
from unittest.mock import patch

import httpx
import pytest

from prompt_enhancer import providers
from prompt_enhancer.cancellation import CancellationToken, RequestCancelledError


def _make_response(
    status_code: int,
    payload: dict | None = None,
    *,
    headers: dict[str, str] | None = None,
    text: str | None = None,
) -> httpx.Response:
    req = httpx.Request("POST", "https://example.com/api")
    if text is not None:
        return httpx.Response(
            status_code, content=text.encode("utf-8"), headers=headers, request=req
        )
    return httpx.Response(
        status_code,
        content=json.dumps(payload or {}).encode("utf-8"),
        headers={"content-type": "application/json", **(headers or {})},
        request=req,
    )


class _FakeClient:
    def __init__(self, handler, *args, **kwargs):
        self._handler = handler
        self.closed = False

    def post(self, url, json=None, headers=None):
        return self._handler(url, json=json, headers=headers)

    def close(self):
        self.closed = True


def test_retry_and_fallback_on_503():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url, **kwargs):
        calls.append(model)
        if model == "m1":
            raise providers.ProviderError("overloaded", 503)
        return "```markdown\nRewritten prompt\n```", 12, 8

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers, "_sleep_cancellable", lambda *_: None),
    ):
        res = providers._enhance_with_provider(
            "gemini",
            {"api_key": "k", "model": "m1", "fallback_models": ["m2"]},
            "src",
            "auto",
            0.3,
            10,
            2,
        )
    assert res.text == "Rewritten prompt"
    assert res.model == "m2"
    assert res.input_tokens == 12
    assert res.output_tokens == 8
    assert calls == ["m1", "m1", "m2"]


def test_404_switches_immediately_without_retry():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url, **kwargs):
        calls.append(model)
        if model == "m1":
            raise providers.ProviderError("not found", 404)
        return "ok-from-m2", 5, 3

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers, "_sleep_cancellable", lambda *_: None),
    ):
        res = providers._enhance_with_provider(
            "gemini",
            {"api_key": "k", "model": "m1", "fallback_models": ["m2"]},
            "src",
            "auto",
            0.3,
            10,
            3,
        )
    assert res.text == "ok-from-m2"
    assert res.model == "m2"
    assert calls == ["m1", "m2"]


def test_400_raises_immediately_without_fallback():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url, **kwargs):
        calls.append(model)
        raise providers.ProviderError("bad request", 400)

    with (
        patch.dict(providers._CALLERS, {"gemini": fake_caller}),
        patch.object(providers, "_sleep_cancellable", lambda *_: None),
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


def test_httpx_timeout_maps_to_504():
    def timeout_handler(url, json=None, headers=None):
        raise httpx.ReadTimeout("timed out")

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(timeout_handler, **kw)),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._post_json("https://example.com/api", {}, {}, 5, "Test")
    assert exc_info.value.code == 504


def test_blocks_http_redirects_to_prevent_credential_leak():
    def redirect_handler(url, json=None, headers=None):
        return _make_response(302, headers={"location": "https://evil.example/steal"})

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(redirect_handler, **kw)),
        pytest.raises(providers.ProviderError, match="redirect") as exc_info,
    ):
        providers._post_json(
            "https://example.com/api", {"Authorization": "Bearer x"}, {}, 5, "Test"
        )
    assert exc_info.value.code == 302


def test_invalid_json_response_raises_provider_error():
    def bad_json_handler(url, json=None, headers=None):
        return _make_response(200, text="<html>not json</html>")

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(bad_json_handler, **kw)),
        pytest.raises(providers.ProviderError, match="Invalid JSON"),
    ):
        providers._post_json("https://example.com/api", {}, {}, 5, "Test")


def test_retry_after_header_is_parsed():
    def rate_limit_handler(url, json=None, headers=None):
        return _make_response(
            429,
            {"error": {"message": "Rate limit exceeded"}},
            headers={"retry-after": "2.5"},
        )

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(rate_limit_handler, **kw)),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._post_json("https://example.com/api", {}, {}, 5, "Test")
    assert exc_info.value.code == 429
    assert exc_info.value.retry_after == 2.5


def test_cancel_token_aborts_backoff_and_closes_active_client():
    token = CancellationToken()
    closed = {"flag": False}
    token.register_closer(lambda: closed.__setitem__("flag", True))
    token.cancel()
    assert closed["flag"] is True

    with pytest.raises(RequestCancelledError):
        providers._sleep_cancellable(30.0, token)

    def never_called(url, json=None, headers=None):
        raise AssertionError("Should not execute after cancel")

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(never_called, **kw)),
        pytest.raises(RequestCancelledError),
    ):
        providers._post_json("https://example.com/api", {}, {}, 5, "Test", cancel_token=token)


def test_http_policy_enforces_https_and_configurable_localhost():
    with pytest.raises(providers.ProviderError, match="http/https"):
        providers._validate_http_url("file:///etc/passwd")

    with pytest.raises(providers.ProviderError, match="HTTPS"):
        providers._validate_http_url("http://remote.example.com/v1/chat/completions")

    assert (
        providers._validate_http_url(
            "http://remote.example.com/v1/chat/completions", allow_insecure_http=True
        )
        == "http://remote.example.com/v1/chat/completions"
    )

    assert (
        providers._validate_http_url(
            "http://localhost:11434/v1/chat/completions", trust_localhost=True
        )
        == "http://localhost:11434/v1/chat/completions"
    )

    with pytest.raises(providers.ProviderError, match="localhost"):
        providers._validate_http_url(
            "http://localhost:11434/v1/chat/completions", trust_localhost=False
        )


def test_rejects_invalid_gemini_model_traversal():
    with pytest.raises(providers.ProviderError, match="Invalid Gemini model"):
        providers._call_gemini("dummy-key", "../other-endpoint", "sys", "src", 0.3, 5)


def test_all_four_providers_payloads_headers_and_usage():
    captured: list[tuple[str, dict[str, str], dict, str]] = []

    def fake_post(url, headers, body, timeout_sec, label, **_kwargs):
        captured.append((url, headers, body, label))
        if "generativelanguage" in url:
            return {
                "candidates": [{"content": {"parts": [{"text": "gem-out"}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 20},
            }
        if "anthropic" in url:
            return {
                "content": [{"type": "text", "text": "ant-out"}],
                "usage": {"input_tokens": 11, "output_tokens": 21},
            }
        return {
            "choices": [{"message": {"content": "oai-out"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 22},
        }

    with patch.object(providers, "_post_json", fake_post):
        assert providers._call_gemini("gk", "gmodel", "sys", "usr", 0.3, 10) == ("gem-out", 10, 20)
        assert providers._call_openai("ok", "omodel", "sys", "usr", 0.3, 10) == ("oai-out", 12, 22)
        assert providers._call_anthropic("ak", "amodel", "sys", "usr", 0.3, 10) == (
            "ant-out",
            11,
            21,
        )
        assert providers._call_openai_compatible(
            "", "lmodel", "sys", "usr", 0.3, 10, "http://localhost:11434/v1"
        ) == ("oai-out", 12, 22)
        assert providers._call_openai_compatible(
            "rk", "rmodel", "sys", "usr", 0.3, 10, "https://openrouter.ai/api/v1/"
        ) == ("oai-out", 12, 22)

    assert captured[0][1] == {"x-goog-api-key": "gk"}
    assert captured[1][1] == {"Authorization": "Bearer ok"}
    assert captured[1][0] == "https://api.openai.com/v1/chat/completions"
    assert captured[2][1]["x-api-key"] == "ak"
    assert captured[2][1]["anthropic-version"] == "2023-06-01"
    assert "Authorization" not in captured[3][1]
    assert captured[3][0] == "http://localhost:11434/v1/chat/completions"
    assert captured[4][1] == {"Authorization": "Bearer rk"}
    assert captured[4][0] == "https://openrouter.ai/api/v1/chat/completions"


def test_enable_fallback_false_and_block_expensive_fallback():
    calls: list[str] = []

    def fake_caller(api_key, model, sys_p, src, temp, timeout, base_url, **kwargs):
        calls.append(model)
        raise providers.ProviderError("overloaded", 503)

    with (
        patch.dict(providers._CALLERS, {"openai": fake_caller}),
        patch.object(providers, "_sleep_cancellable", lambda *_: None),
    ):
        # enable_fallback=False stops at primary
        with pytest.raises(providers.ProviderError):
            providers._enhance_with_provider(
                "openai",
                {"api_key": "k", "model": "gpt-4o-mini", "fallback_models": ["gpt-4.1-nano"]},
                "src",
                "auto",
                0.3,
                10,
                1,
                enable_fallback=False,
            )
        assert calls == ["gpt-4o-mini"]

        # block_expensive_fallback skips gpt-4o (more expensive than gpt-4o-mini)
        calls.clear()
        with pytest.raises(providers.ProviderError):
            providers._enhance_with_provider(
                "openai",
                {"api_key": "k", "model": "gpt-4o-mini", "fallback_models": ["gpt-4o"]},
                "src",
                "auto",
                0.3,
                10,
                1,
                enable_fallback=True,
                block_expensive_fallback=True,
            )
        assert calls == ["gpt-4o-mini"]


def test_http_error_does_not_leak_api_key():
    dummy_key = "test-placeholder-value-12345"

    def err_handler(url, json=None, headers=None):
        return _make_response(401, {"error": {"message": "Incorrect API key provided."}})

    with (
        patch.object(providers.httpx, "Client", lambda **kw: _FakeClient(err_handler, **kw)),
        pytest.raises(providers.ProviderError) as exc_info,
    ):
        providers._call_openai(dummy_key, "gpt-4o-mini", "sys", "src", 0.3, 5)
    assert exc_info.value.code == 401
    assert dummy_key not in str(exc_info.value)
