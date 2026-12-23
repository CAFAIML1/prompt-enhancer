"""Model Context Protocol (MCP) stdio server for Prompt Enhancer 3.0.

Exposes Prompt Enhancer tools, modular profiles, Fast/Deep pipeline, and sanitized
configuration resources over newline-delimited JSON-RPC 2.0 on stdin/stdout.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from typing import Any, TextIO

from . import __version__
from .config import effective_api_key, load_config
from .pipeline import run_pipeline
from .profiles import ProfileStore, build_profile_system_prompt
from .providers import PROVIDER_META, ProviderError
from .security import detect_secrets, redact_secrets, should_skip_secret_guard

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05",)
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_text(payload: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": payload}],
        "isError": is_error,
    }


def _sanitized_config_summary(cfg: dict[str, Any]) -> dict[str, Any]:
    providers_summary: dict[str, dict[str, Any]] = {}
    for pid, meta in PROVIDER_META.items():
        pcfg = cfg.get("providers", {}).get(pid, {})
        entry: dict[str, Any] = {
            "name": meta["name"],
            "model": pcfg.get("model", ""),
            "fallback_models": list(pcfg.get("fallback_models", [])),
            "key_configured": bool(effective_api_key(cfg, pid)),
        }
        if meta["base_url_supported"]:
            entry["base_url"] = pcfg.get("base_url", meta["default_base_url"])
        providers_summary[pid] = entry

    return {
        "version": __version__,
        "active_provider": cfg.get("active_provider", "gemini"),
        "profile_id": cfg.get("profile_id", "general"),
        "pipeline_mode": cfg.get("pipeline_mode", "fast"),
        "reply_language": cfg.get("reply_language", "auto"),
        "secret_guard": bool(cfg.get("secret_guard", True)),
        "secret_guard_level": cfg.get("secret_guard_level", "balanced"),
        "trust_localhost_for_secrets": bool(cfg.get("trust_localhost_for_secrets", False)),
        "preserve_clipboard": bool(cfg.get("preserve_clipboard", True)),
        "trust_localhost": bool(cfg.get("trust_localhost", True)),
        "allow_insecure_http": bool(cfg.get("allow_insecure_http", False)),
        "providers": providers_summary,
    }


def _profiles_payload(store: ProfileStore) -> list[dict[str, Any]]:
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "builtin": p.builtin,
            "recommended_sections": p.recommended_sections,
        }
        for p in store.list_profiles()
    ]


_TOOLS: list[dict[str, Any]] = [
    {
        "name": "enhance_prompt",
        "description": (
            "Rewrite a rough Ukrainian or Russian task into a structured English prompt "
            "using deterministic technical preservation and optional Fast/Deep pipeline."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw task in Ukrainian or Russian."},
                "mode": {
                    "type": "string",
                    "description": (
                        "Profile ID (or legacy alias: auto, coding, translate, concise)."
                    ),
                    "default": "general",
                },
                "pipeline_mode": {
                    "type": "string",
                    "enum": ["fast", "deep"],
                    "default": "fast",
                    "description": "fast (1 call) or deep (2 calls with requirement extraction).",
                },
                "reply_language": {
                    "type": "string",
                    "enum": ["auto", "Ukrainian", "Russian", "English", "none"],
                    "default": "auto",
                    "description": "Reply language instruction appended to the prompt.",
                },
                "provider": {
                    "type": "string",
                    "enum": list(PROVIDER_META.keys()),
                    "description": "Optional provider override.",
                },
                "redact_secrets": {
                    "type": "boolean",
                    "default": True,
                    "description": (
                        "Automatically redact detected secrets before calling cloud providers "
                        "(false = refuse request)."
                    ),
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "scan_secrets",
        "description": (
            "Scan text locally for common secret/PII patterns without calling an external LLM."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to scan locally."},
                "level": {
                    "type": "string",
                    "enum": ["balanced", "strict"],
                    "default": "balanced",
                },
                "redact": {"type": "boolean", "default": False},
            },
            "required": ["text"],
        },
    },
    {
        "name": "list_modes",
        "description": "List available prompt engineering profiles and descriptions.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_profiles",
        "description": "List all built-in and custom prompt profiles with metadata.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_provider_status",
        "description": "Return sanitized provider status and security settings (no API keys).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

_RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "prompt-enhancer://config/summary",
        "name": "Configuration Summary",
        "description": "Sanitized Prompt Enhancer settings (API keys excluded).",
        "mimeType": "application/json",
    },
    {
        "uri": "prompt-enhancer://modes",
        "name": "Prompt Profiles",
        "description": "Available built-in and custom prompt engineering profiles.",
        "mimeType": "application/json",
    },
]


class McpServer:
    """In-process and stdio JSON-RPC 2.0 handler implementing MCP."""

    def __init__(
        self,
        config_loader: Callable[[], dict[str, Any]] = load_config,
        profile_store: ProfileStore | None = None,
    ) -> None:
        self._config_loader = config_loader
        self._profile_store = profile_store or ProfileStore()

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Handle a single JSON-RPC 2.0 message (returns None for notifications)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(
                message.get("id") if isinstance(message, dict) else None,
                -32600,
                "Invalid Request",
            )

        method = message.get("method")
        if "id" not in message:
            return None

        req_id = message.get("id")
        params = message.get("params") if isinstance(message.get("params"), dict) else {}

        if method == "initialize":
            client_ver = str(params.get("protocolVersion", DEFAULT_PROTOCOL_VERSION))
            negotiated = (
                client_ver
                if client_ver in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {}, "prompts": {}, "resources": {}},
                    "serverInfo": {"name": "prompt-enhancer", "version": __version__},
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": _TOOLS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if method == "prompts/list":
            prompts = [
                {
                    "name": f"enhance-{p.id}",
                    "description": p.description,
                    "arguments": [
                        {"name": "text", "description": "Draft task (UA/RU)", "required": True},
                        {
                            "name": "reply_language",
                            "description": "auto, Ukrainian, Russian, English, or none",
                            "required": False,
                        },
                    ],
                }
                for p in self._profile_store.list_profiles()
            ]
            return _jsonrpc_result(req_id, {"prompts": prompts})

        if method == "prompts/get":
            return self._handle_prompt_get(req_id, params)

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": _RESOURCES})

        if method == "resources/read":
            return self._handle_resource_read(req_id, params)

        return _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}

        if name in ("list_modes", "list_profiles"):
            return _jsonrpc_result(
                req_id, _tool_text(json.dumps(_profiles_payload(self._profile_store), indent=2))
            )

        if name == "get_provider_status":
            cfg = self._config_loader()
            return _jsonrpc_result(
                req_id,
                _tool_text(json.dumps(_sanitized_config_summary(cfg), indent=2)),
            )

        if name == "scan_secrets":
            text = str(args.get("text", ""))
            level = str(args.get("level", "balanced") or "balanced")
            detected = detect_secrets(text, level=level)
            payload: dict[str, Any] = {
                "has_secrets": bool(detected),
                "detected": detected,
                "level": level,
            }
            if args.get("redact"):
                payload["redacted_text"] = redact_secrets(text, level=level)
            return _jsonrpc_result(req_id, _tool_text(json.dumps(payload, indent=2)))

        if name == "enhance_prompt":
            return self._tool_enhance_prompt(req_id, args)

        return _jsonrpc_error(req_id, -32602, f"Unknown tool: {name!r}")

    def _tool_enhance_prompt(self, req_id: Any, args: dict[str, Any]) -> dict[str, Any]:
        raw_text = str(args.get("text", "") or "").strip()
        if not raw_text:
            return _jsonrpc_result(
                req_id, _tool_text("Error: 'text' must not be empty.", is_error=True)
            )

        cfg = self._config_loader()
        mode = str(args.get("mode") or cfg.get("profile_id", "general"))
        pipeline_mode = str(args.get("pipeline_mode") or cfg.get("pipeline_mode", "fast"))
        reply_lang = str(args.get("reply_language", "auto") or "auto")
        if reply_lang == "none":
            reply_lang = ""

        provider_override = args.get("provider")
        if provider_override is not None:
            provider_override = str(provider_override).strip() or None
            if provider_override and provider_override not in PROVIDER_META:
                return _jsonrpc_result(
                    req_id,
                    _tool_text(f"Error: Unknown provider {provider_override!r}.", is_error=True),
                )

        effective_cfg = dict(cfg)
        if provider_override:
            effective_cfg["active_provider"] = provider_override

        redacted_types: list[str] = []
        source = raw_text
        level = str(cfg.get("secret_guard_level", "balanced") or "balanced")
        if not should_skip_secret_guard(effective_cfg):
            found = detect_secrets(source, level=level)
            if found:
                if args.get("redact_secrets", True):
                    source = redact_secrets(source, level=level)
                    redacted_types = found
                else:
                    return _jsonrpc_result(
                        req_id,
                        _tool_text(
                            "Blocked by Secret Guard: potential sensitive data detected "
                            f"({', '.join(found)}). Set redact_secrets=true or remove secrets.",
                            is_error=True,
                        ),
                    )

        try:
            result = run_pipeline(
                cfg,
                source,
                reply_lang,
                profile_id=mode,
                pipeline_mode=pipeline_mode,
                provider_override=provider_override,
                profile_store=self._profile_store,
            )
        except ProviderError as e:
            return _jsonrpc_result(req_id, _tool_text(str(e), is_error=True))

        meta = {
            "provider": result.provider,
            "model": result.model,
            "profile_id": result.profile_id,
            "pipeline_mode": result.pipeline_mode,
            "total_calls": result.total_calls,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "estimated_cost_usd": result.estimated_cost_usd,
            "elapsed_sec": round(result.elapsed_sec, 3),
            "fallback_reason": result.fallback_reason,
            "ambiguities": result.ambiguities,
            "assumptions": result.assumptions,
            "fidelity_warnings": result.fidelity_warnings,
            "redacted_secret_types": redacted_types,
        }
        return _jsonrpc_result(
            req_id,
            {
                "content": [
                    {"type": "text", "text": result.text},
                    {"type": "text", "text": json.dumps(meta, indent=2)},
                ],
                "isError": False,
            },
        )

    def _handle_prompt_get(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name", ""))
        if not name.startswith("enhance-"):
            return _jsonrpc_error(req_id, -32602, f"Unknown prompt: {name!r}")
        pid = name.removeprefix("enhance-")
        profile = self._profile_store.get_profile(pid)
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        text = str(args.get("text", ""))
        reply_lang = str(args.get("reply_language", "auto") or "auto")
        system_prompt = build_profile_system_prompt(profile, reply_lang)
        return _jsonrpc_result(
            req_id,
            {
                "description": profile.description,
                "messages": [
                    {
                        "role": "user",
                        "content": {"type": "text", "text": f"{system_prompt}\n\n---\n\n{text}"},
                    }
                ],
            },
        )

    def _handle_resource_read(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        uri = str(params.get("uri", ""))
        if uri == "prompt-enhancer://config/summary":
            body = json.dumps(_sanitized_config_summary(self._config_loader()), indent=2)
        elif uri == "prompt-enhancer://modes":
            body = json.dumps(_profiles_payload(self._profile_store), indent=2)
        else:
            return _jsonrpc_error(req_id, -32002, f"Resource not found: {uri!r}")
        return _jsonrpc_result(
            req_id,
            {"contents": [{"uri": uri, "mimeType": "application/json", "text": body}]},
        )

    def serve_stdio(
        self,
        in_stream: TextIO = sys.stdin,
        out_stream: TextIO = sys.stdout,
    ) -> None:
        """Read newline-delimited JSON-RPC messages from ``in_stream`` and write replies."""
        for line in in_stream:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped)
            except json.JSONDecodeError:
                response: dict[str, Any] | None = _jsonrpc_error(None, -32700, "Parse error")
            else:
                response = self.handle_message(message)

            if response is not None:
                out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
                out_stream.flush()


def main() -> int:
    """Entry point for the ``prompt-enhancer-mcp`` stdio server."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    McpServer().serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
