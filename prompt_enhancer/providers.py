"""Modular LLM provider callers with retries, URL validation, and model fallback."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from .config import ENV_API_KEYS
from .prompts import build_system_prompt, strip_fences

RETRYABLE_CODES = {429, 500, 502, 503, 504}
_INVALID_MODEL_CHARS = ("/", "\\", "?", "#")

PROVIDER_META: dict[str, dict[str, Any]] = {
    "gemini": {
        "name": "Gemini",
        "key_required": True,
        "base_url_supported": False,
        "default_base_url": "",
        "key_url": "https://aistudio.google.com/apikey",
        "suggestions": [
            "gemini-flash-lite-latest",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-flash-latest",
            "gemini-3.5-flash",
        ],
    },
    "openai": {
        "name": "OpenAI",
        "key_required": True,
        "base_url_supported": False,
        "default_base_url": "",
        "key_url": "https://platform.openai.com/api-keys",
        "suggestions": [
            "gpt-4o-mini",
            "gpt-4.1-mini",
            "gpt-4.1-nano",
            "gpt-4o",
        ],
    },
    "anthropic": {
        "name": "Anthropic",
        "key_required": True,
        "base_url_supported": False,
        "default_base_url": "",
        "key_url": "https://console.anthropic.com/settings/keys",
        "suggestions": [
            "claude-haiku-4-5",
            "claude-sonnet-4-5",
        ],
    },
    "openai_compatible": {
        "name": "OpenAI-compatible",
        "key_required": False,
        "base_url_supported": True,
        "default_base_url": "http://localhost:11434/v1",
        "key_url": "https://openrouter.ai/keys",
        "suggestions": [
            "qwen2.5:7b",
            "llama3.1:8b",
            "mistral:7b",
            "google/gemini-2.5-flash",
        ],
    },
}


class ProviderError(RuntimeError):
    """Raised when an LLM provider call fails or returns an invalid response."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def _validate_http_url(url: str) -> str:
    """Validate that a target URL uses http/https and includes a host."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ProviderError(f"Invalid endpoint URL (only http/https allowed): {url!r}")
    return url


def _sanitize_gemini_model(model: str) -> str:
    """Validate and URL-encode a Gemini model identifier."""
    if not model or ".." in model or any(ch in model for ch in _INVALID_MODEL_CHARS):
        raise ProviderError(f"Invalid Gemini model name: {model!r}")
    return urllib.parse.quote(model, safe="")


def _extract_error_detail(raw_body: str) -> str:
    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])
            if err:
                return str(err)
            if parsed.get("message"):
                return str(parsed["message"])
    except (ValueError, TypeError):
        pass
    return raw_body.strip()[:400]


def _post_json(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_sec: float,
    model_label: str,
) -> dict[str, Any]:
    _validate_http_url(url)
    req = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        detail = _extract_error_detail(raw)
        raise ProviderError(f"{model_label} API error {e.code}: {detail}", e.code) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise ProviderError(f"{model_label} request timed out", 504) from None
        raise ProviderError(f"Network error ({model_label}): {e.reason}") from None
    except TimeoutError:
        raise ProviderError(f"{model_label} request timed out", 504) from None


def _call_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    _base_url: str = "",
) -> str:
    safe_model = _sanitize_gemini_model(model)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent"
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": source}]}],
        "generationConfig": {"temperature": temperature},
    }
    data = _post_json(url, {"x-goog-api-key": api_key}, body, timeout_sec, f"Gemini ({model})")
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (KeyError, IndexError, TypeError):
        reason = data.get("promptFeedback", {}).get("blockReason") or json.dumps(data)[:400]
        raise ProviderError(f"Empty response from Gemini ({model}): {reason}") from None
    if not text.strip():
        raise ProviderError(f"Empty text returned by Gemini ({model})")
    return text


def _call_openai_chat(
    url: str,
    headers: dict[str, str],
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    label: str,
) -> str:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": source},
        ],
        "temperature": temperature,
    }
    data = _post_json(url, headers, body, timeout_sec, label)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError(f"Empty response from {label}: {json.dumps(data)[:400]}") from None
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if not str(content).strip():
        raise ProviderError(f"Empty text returned by {label}")
    return str(content)


def _call_openai(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    _base_url: str = "",
) -> str:
    return _call_openai_chat(
        "https://api.openai.com/v1/chat/completions",
        {"Authorization": f"Bearer {api_key}"},
        model,
        system_prompt,
        source,
        temperature,
        timeout_sec,
        f"OpenAI ({model})",
    )


def _call_openai_compatible(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    base_url: str = "",
) -> str:
    root = (base_url or PROVIDER_META["openai_compatible"]["default_base_url"]).rstrip("/")
    url = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
    _validate_http_url(url)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    return _call_openai_chat(
        url,
        headers,
        model,
        system_prompt,
        source,
        temperature,
        timeout_sec,
        f"OpenAI-compatible ({model})",
    )


def _call_anthropic(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    _base_url: str = "",
) -> str:
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    body = {
        "model": model,
        "max_tokens": 2048,
        "system": system_prompt,
        "messages": [{"role": "user", "content": source}],
        "temperature": temperature,
    }
    data = _post_json(url, headers, body, timeout_sec, f"Anthropic ({model})")
    try:
        blocks = data["content"]
        text = "".join(
            b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        )
    except (KeyError, TypeError):
        raise ProviderError(
            f"Empty response from Anthropic ({model}): {json.dumps(data)[:400]}"
        ) from None
    if not text.strip():
        raise ProviderError(f"Empty text returned by Anthropic ({model})")
    return text


_CALLERS = {
    "gemini": _call_gemini,
    "openai": _call_openai,
    "anthropic": _call_anthropic,
    "openai_compatible": _call_openai_compatible,
}


def _resolve_api_key(provider_id: str, pcfg: dict[str, Any]) -> str:
    key = str(pcfg.get("api_key", "") or "").strip()
    if key:
        return key
    env_name = ENV_API_KEYS.get(provider_id)
    if env_name:
        return os.environ.get(env_name, "").strip()
    return ""


def _enhance_with_provider(
    provider_id: str,
    pcfg: dict[str, Any],
    source: str,
    reply_language: str,
    temperature: float,
    timeout_sec: float,
    retries_per_model: int,
    on_status: Callable[[str], None] | None = None,
    mode: str = "auto",
) -> tuple[str, str]:
    if provider_id not in _CALLERS:
        raise ProviderError(f"Unknown provider: {provider_id}")
    meta = PROVIDER_META[provider_id]
    api_key = _resolve_api_key(provider_id, pcfg)
    if meta["key_required"] and not api_key:
        raise ProviderError(f"Missing API key for {meta['name']}. Open Settings to add your key.")

    primary = str(pcfg.get("model", "") or "").strip()
    fallbacks = pcfg.get("fallback_models", [])
    if isinstance(fallbacks, str):
        fallbacks = [m.strip() for m in fallbacks.split(",") if m.strip()]
    models = list(dict.fromkeys(m for m in [primary, *fallbacks] if m))
    if not models:
        raise ProviderError(f"No model configured for {meta['name']}.")

    base_url = str(pcfg.get("base_url", "") or "").strip()
    system_prompt = build_system_prompt(reply_language, mode=mode)
    caller = _CALLERS[provider_id]
    tries = max(1, int(retries_per_model))

    last_err: ProviderError | None = None
    for model in models:
        for attempt in range(tries):
            try:
                raw = caller(
                    api_key, model, system_prompt, source, temperature, timeout_sec, base_url
                )
                return strip_fences(raw), model
            except ProviderError as e:
                last_err = e
                if e.code == 404:
                    if on_status:
                        on_status(f"{model} unavailable (404), switching...")
                    break
                if e.code not in RETRYABLE_CODES:
                    raise
                if on_status:
                    on_status(f"{model} busy ({e.code}), retrying ({attempt + 1}/{tries})...")
                if attempt < tries - 1:
                    time.sleep(1.5 * (attempt + 1))

    if last_err is None:
        raise ProviderError(f"No response received from {meta['name']}.")
    raise last_err


def enhance_prompt(
    cfg: dict[str, Any],
    source: str,
    reply_language: str,
    on_status: Callable[[str], None] | None = None,
    mode: str | None = None,
) -> tuple[str, str]:
    """Rewrite a rough UA/RU task description into a structured English prompt.

    Returns ``(enhanced_prompt, model_used)``.
    """
    provider_id = cfg.get("active_provider", "gemini")
    pcfg = cfg.get("providers", {}).get(provider_id, {})
    prompt_mode = mode if mode is not None else str(cfg.get("prompt_mode", "auto"))
    return _enhance_with_provider(
        provider_id=provider_id,
        pcfg=pcfg,
        source=source,
        reply_language=reply_language,
        temperature=float(cfg.get("temperature", 0.3)),
        timeout_sec=float(cfg.get("timeout_sec", 20)),
        retries_per_model=int(cfg.get("retries_per_model", 2)),
        on_status=on_status,
        mode=prompt_mode,
    )


def test_connection(
    provider_id: str,
    provider_cfg: dict[str, Any],
    timeout_sec: float = 15,
) -> tuple[str, float]:
    """Verify provider credentials and connectivity using a short sample prompt.

    Returns ``(model_used, elapsed_seconds)``.
    """
    t0 = time.monotonic()
    _text, model_used = _enhance_with_provider(
        provider_id=provider_id,
        pcfg=provider_cfg,
        source="Привіт, зроби короткий тест",
        reply_language="auto",
        temperature=0.2,
        timeout_sec=timeout_sec,
        retries_per_model=1,
    )
    return model_used, time.monotonic() - t0
