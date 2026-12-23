"""Modular LLM provider callers powered by httpx with real cancellation and usage tracking."""

from __future__ import annotations

import os
import random
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from .cancellation import CancellationToken, RequestCancelledError
from .config import ENV_API_KEYS, effective_api_key
from .pricing import is_more_expensive
from .prompts import build_system_prompt, strip_fences

RETRYABLE_CODES = {429, 500, 502, 503, 504}
_INVALID_MODEL_CHARS = ("/", "\\", "?", "#")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_MAX_RETRY_AFTER_SEC = 30.0
_MAX_BACKOFF_SEC = 15.0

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


@dataclass(frozen=True)
class EnhanceResult:
    """Structured result returned by :func:`enhance_prompt_detailed`."""

    text: str
    model: str
    provider: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    elapsed_sec: float = 0.0
    fallback_reason: str = ""


class ProviderError(RuntimeError):
    """Raised when an LLM provider call fails or returns an invalid response."""

    def __init__(
        self,
        message: str,
        code: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def _validate_http_url(
    url: str,
    *,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
) -> str:
    """Validate URL scheme and host according to HTTPS-by-default security policy."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ProviderError(f"Invalid endpoint URL (only http/https allowed): {url!r}")
    if parsed.scheme == "http":
        host = (parsed.hostname or "").lower()
        if host in _LOCAL_HOSTS:
            if not (trust_localhost or allow_insecure_http):
                raise ProviderError(
                    "Plain HTTP to localhost is disabled by your security settings. "
                    "Enable 'Trust localhost HTTP endpoints' or use HTTPS."
                )
        elif not allow_insecure_http:
            raise ProviderError(
                f"Plain HTTP endpoint rejected for security ({host}). "
                "Use HTTPS or explicitly enable 'Allow insecure HTTP' in Settings."
            )
    return url


def _sanitize_gemini_model(model: str) -> str:
    """Validate and URL-encode a Gemini model identifier."""
    if not model or ".." in model or any(ch in model for ch in _INVALID_MODEL_CHARS):
        raise ProviderError(f"Invalid Gemini model name: {model!r}")
    return urllib.parse.quote(model, safe="")


def _extract_error_detail(response: httpx.Response) -> str:
    try:
        parsed = response.json()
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
    return (response.text or "").strip()[:400]


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    if seconds < 0:
        return None
    return min(seconds, _MAX_RETRY_AFTER_SEC)


def _to_int_or_none(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _post_json(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_sec: float,
    model_label: str,
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
) -> dict[str, Any]:
    _validate_http_url(
        url,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
    if cancel_token is not None:
        cancel_token.raise_if_cancelled()

    timeout = httpx.Timeout(timeout_sec, connect=min(10.0, timeout_sec))
    client = httpx.Client(timeout=timeout, follow_redirects=False)
    closer = client.close
    if cancel_token is not None:
        cancel_token.register_closer(closer)

    try:
        response = client.post(
            url,
            json=body,
            headers={"Content-Type": "application/json", **headers},
        )
    except httpx.TimeoutException:
        if cancel_token is not None and cancel_token.is_cancelled:
            raise RequestCancelledError("Request cancelled.") from None
        raise ProviderError(f"{model_label} request timed out", 504) from None
    except httpx.TransportError as e:
        if cancel_token is not None and cancel_token.is_cancelled:
            raise RequestCancelledError("Request cancelled.") from None
        raise ProviderError(f"Network error ({model_label}): {e}") from None
    finally:
        if cancel_token is not None:
            cancel_token.unregister_closer(closer)
        client.close()

    if cancel_token is not None:
        cancel_token.raise_if_cancelled()

    if 300 <= response.status_code < 400:
        raise ProviderError(
            f"{model_label} returned an unexpected HTTP redirect ({response.status_code}), "
            "blocked to prevent credential leakage.",
            response.status_code,
        )

    if response.status_code >= 400:
        detail = _extract_error_detail(response)
        retry_after = (
            _parse_retry_after(response.headers.get("retry-after"))
            if response.status_code in (429, 503)
            else None
        )
        raise ProviderError(
            f"{model_label} API error {response.status_code}: {detail}",
            response.status_code,
            retry_after=retry_after,
        )

    try:
        data = response.json()
    except ValueError:
        raise ProviderError(f"Invalid JSON response from {model_label}.") from None

    if not isinstance(data, dict):
        raise ProviderError(f"Unexpected JSON payload type from {model_label}.")
    return data


def _call_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    base_url: str = "",
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
) -> tuple[str, int | None, int | None]:
    del base_url
    safe_model = _sanitize_gemini_model(model)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent"
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": source}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }
    data = _post_json(
        url,
        {"x-goog-api-key": api_key},
        body,
        timeout_sec,
        f"Gemini ({model})",
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (KeyError, IndexError, TypeError):
        reason = data.get("promptFeedback", {}).get("blockReason") or str(data)[:400]
        raise ProviderError(f"Empty response from Gemini ({model}): {reason}") from None
    if not text.strip():
        raise ProviderError(f"Empty text returned by Gemini ({model})")
    usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
    return (
        text,
        _to_int_or_none(usage.get("promptTokenCount")),
        _to_int_or_none(usage.get("candidatesTokenCount")),
    )


def _call_openai_chat(
    url: str,
    headers: dict[str, str],
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    label: str,
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
) -> tuple[str, int | None, int | None]:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": source},
        ],
        "temperature": temperature,
        "max_tokens": max_output_tokens,
    }
    data = _post_json(
        url,
        headers,
        body,
        timeout_sec,
        label,
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError(f"Empty response from {label}: {str(data)[:400]}") from None
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if not str(content).strip():
        raise ProviderError(f"Empty text returned by {label}")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return (
        str(content),
        _to_int_or_none(usage.get("prompt_tokens")),
        _to_int_or_none(usage.get("completion_tokens")),
    )


def _call_openai(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    base_url: str = "",
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
) -> tuple[str, int | None, int | None]:
    del base_url
    return _call_openai_chat(
        "https://api.openai.com/v1/chat/completions",
        {"Authorization": f"Bearer {api_key}"},
        model,
        system_prompt,
        source,
        temperature,
        timeout_sec,
        f"OpenAI ({model})",
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
        max_output_tokens=max_output_tokens,
    )


def _call_openai_compatible(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    base_url: str = "",
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
) -> tuple[str, int | None, int | None]:
    root = (base_url or PROVIDER_META["openai_compatible"]["default_base_url"]).rstrip("/")
    url = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
    _validate_http_url(
        url,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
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
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
        max_output_tokens=max_output_tokens,
    )


def _call_anthropic(
    api_key: str,
    model: str,
    system_prompt: str,
    source: str,
    temperature: float,
    timeout_sec: float,
    base_url: str = "",
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
) -> tuple[str, int | None, int | None]:
    del base_url
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    body = {
        "model": model,
        "max_tokens": max_output_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": source}],
        "temperature": temperature,
    }
    data = _post_json(
        url,
        headers,
        body,
        timeout_sec,
        f"Anthropic ({model})",
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
    try:
        blocks = data["content"]
        text = "".join(
            b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        )
    except (KeyError, TypeError):
        raise ProviderError(f"Empty response from Anthropic ({model}): {str(data)[:400]}") from None
    if not text.strip():
        raise ProviderError(f"Empty text returned by Anthropic ({model})")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return (
        text,
        _to_int_or_none(usage.get("input_tokens")),
        _to_int_or_none(usage.get("output_tokens")),
    )


_CALLERS = {
    "gemini": _call_gemini,
    "openai": _call_openai,
    "anthropic": _call_anthropic,
    "openai_compatible": _call_openai_compatible,
}


def _resolve_api_key(provider_id: str, pcfg: dict[str, Any]) -> str:
    return effective_api_key({"providers": {provider_id: pcfg}}, provider_id)


def _compute_backoff(attempt: int, retry_after: float | None = None) -> float:
    if retry_after is not None:
        return retry_after
    jitter = random.uniform(0.0, 0.4)  # noqa: S311
    return min(1.0 * (2**attempt) + jitter, _MAX_BACKOFF_SEC)


def _sleep_cancellable(delay: float, cancel_token: CancellationToken | None) -> None:
    if cancel_token is not None:
        if cancel_token.wait(delay):
            raise RequestCancelledError("Request cancelled.")
    else:
        time.sleep(delay)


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
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
    max_output_tokens: int = 2048,
    enable_fallback: bool = True,
    block_expensive_fallback: bool = True,
    custom_pricing: dict[str, Any] | None = None,
    system_prompt_override: str | None = None,
    raw_output: bool = False,
) -> EnhanceResult:
    if provider_id not in _CALLERS:
        raise ProviderError(f"Unknown provider: {provider_id}")
    meta = PROVIDER_META[provider_id]
    api_key = _resolve_api_key(provider_id, pcfg)
    if meta["key_required"] and not api_key:
        raise ProviderError(f"Missing API key for {meta['name']}. Open Settings to add your key.")

    primary = str(pcfg.get("model", "") or "").strip()
    fallbacks = pcfg.get("fallback_models", []) if enable_fallback else []
    if isinstance(fallbacks, str):
        fallbacks = [m.strip() for m in fallbacks.split(",") if m.strip()]
    if block_expensive_fallback and primary:
        fallbacks = [
            m for m in fallbacks if not is_more_expensive(m, primary, custom_pricing=custom_pricing)
        ]
    models = list(dict.fromkeys(m for m in [primary, *fallbacks] if m))
    if not models:
        raise ProviderError(f"No model configured for {meta['name']}.")

    base_url = str(pcfg.get("base_url", "") or "").strip()
    system_prompt = (
        system_prompt_override
        if system_prompt_override is not None
        else build_system_prompt(reply_language, mode=mode)
    )
    caller = _CALLERS[provider_id]
    tries = max(1, int(retries_per_model))
    started = time.monotonic()

    last_err: ProviderError | None = None
    first_failure_reason = ""
    for model_idx, model in enumerate(models):
        for attempt in range(tries):
            if cancel_token is not None:
                cancel_token.raise_if_cancelled()
            try:
                raw, in_tok, out_tok = caller(
                    api_key,
                    model,
                    system_prompt,
                    source,
                    temperature,
                    timeout_sec,
                    base_url,
                    cancel_token=cancel_token,
                    allow_insecure_http=allow_insecure_http,
                    trust_localhost=trust_localhost,
                    max_output_tokens=max_output_tokens,
                )
                return EnhanceResult(
                    text=raw if raw_output else strip_fences(raw),
                    model=model,
                    provider=provider_id,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    elapsed_sec=time.monotonic() - started,
                    fallback_reason=first_failure_reason if model_idx > 0 else "",
                )
            except ProviderError as e:
                last_err = e
                if not first_failure_reason and model_idx == 0:
                    first_failure_reason = f"{model} failed ({e.code or 'error'})"
                if e.code == 404:
                    if on_status:
                        on_status(f"{model} unavailable (404), switching...")
                    break
                if e.code not in RETRYABLE_CODES:
                    raise
                if on_status:
                    on_status(f"{model} busy ({e.code}), retrying ({attempt + 1}/{tries})...")
                if attempt < tries - 1:
                    _sleep_cancellable(_compute_backoff(attempt, e.retry_after), cancel_token)

    if last_err is None:
        raise ProviderError(f"No response received from {meta['name']}.")
    raise last_err


def enhance_prompt_detailed(
    cfg: dict[str, Any],
    source: str,
    reply_language: str,
    *,
    on_status: Callable[[str], None] | None = None,
    mode: str | None = None,
    provider_override: str | None = None,
    cancel_token: CancellationToken | None = None,
    system_prompt_override: str | None = None,
    raw_output: bool = False,
) -> EnhanceResult:
    """Rewrite a UA/RU task description and return structured result with token usage."""
    provider_id = provider_override or cfg.get("active_provider", "gemini")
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
        cancel_token=cancel_token,
        allow_insecure_http=bool(cfg.get("allow_insecure_http", False)),
        trust_localhost=bool(cfg.get("trust_localhost", True)),
        max_output_tokens=int(cfg.get("max_output_tokens", 2048)),
        enable_fallback=bool(cfg.get("enable_fallback", True)),
        block_expensive_fallback=bool(cfg.get("block_expensive_fallback", True)),
        custom_pricing=cfg.get("custom_pricing"),
        system_prompt_override=system_prompt_override,
        raw_output=raw_output,
    )


def enhance_prompt(
    cfg: dict[str, Any],
    source: str,
    reply_language: str,
    on_status: Callable[[str], None] | None = None,
    mode: str | None = None,
    cancel_token: CancellationToken | None = None,
) -> tuple[str, str]:
    """Backwards-compatible wrapper returning ``(enhanced_prompt, model_used)``."""
    result = enhance_prompt_detailed(
        cfg,
        source,
        reply_language,
        on_status=on_status,
        mode=mode,
        cancel_token=cancel_token,
    )
    return result.text, result.model


def test_connection(
    provider_id: str,
    provider_cfg: dict[str, Any],
    timeout_sec: float = 15,
    *,
    cancel_token: CancellationToken | None = None,
    allow_insecure_http: bool = False,
    trust_localhost: bool = True,
) -> tuple[str, float]:
    """Verify provider credentials and connectivity using a short sample prompt.

    Returns ``(model_used, elapsed_seconds)``.
    """
    result = _enhance_with_provider(
        provider_id=provider_id,
        pcfg=provider_cfg,
        source="Привіт, зроби короткий тест",
        reply_language="auto",
        temperature=0.2,
        timeout_sec=timeout_sec,
        retries_per_model=1,
        cancel_token=cancel_token,
        allow_insecure_http=allow_insecure_http,
        trust_localhost=trust_localhost,
    )
    return result.model, result.elapsed_sec
