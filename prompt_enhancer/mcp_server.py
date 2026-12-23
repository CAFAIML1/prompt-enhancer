"""Model Context Protocol (MCP) stdio server for Prompt Enhancer.

Exposes Prompt Enhancer tools, prompts, and sanitized configuration resources over
newline-delimited JSON-RPC 2.0 on stdin/stdout so other AI assistants and coding
agents (Antigravity, Claude Desktop, Cursor, Codex) can automate prompt rewriting.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from typing import Any, TextIO

from . import __version__
from .config import effective_api_key, load_config
from .prompts import PROMPT_MODES, build_system_prompt
from .providers import PROVIDER_META, ProviderError, enhance_prompt_detailed
from .security import detect_secrets, is_local_provider, redact_secrets

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05",)
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

_MODE_DESCRIPTIONS: dict[str, str] = {
    "auto": (
        "Adaptive structure: short plain prompt for simple requests, "
        "Markdown sections for complex ones."
    ),
    "coding": "Tailored for AI coding agents (Goal, Context, Constraints, Acceptance criteria).",
    "translate": "Faithful technical English translation without adding headings or restructuring.",
    "concise": "Minimal-token imperative English prompt for maximum token savings.",
}

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "enhance_prompt",
        "description": (
            "Rewrite a rough Ukrainian or Russian task description into a clear, structured "
            "English prompt while preserving code, paths, commands, logs, and quoted text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Raw task description in Ukrainian or Russian.",
                },
                "mode": {
                    "type": "string",
                    "enum": list(PROMPT_MODES.keys()),
                    "default": "auto",
                    "description": "Prompt engineering mode preset.",
                },
                "reply_language": {
                    "type": "string",
                    "enum": ["auto", "Ukrainian", "Russian", "English", "none"],
                    "default": "auto",
                    "description": "Target reply language instruction appended to the prompt.",
                },
                "provider": {
                    "type": "string",
                    "enum": list(PROVIDER_META.keys()),
                    "description": (
                        "Optional provider override (defaults to active configured provider)."
                    ),
                },
                "redact_secrets": {
                    "type": "boolean",
                    "default": True,
                    "description": (
                        "When Secret Guard detects sensitive data for cloud providers, "
                        "automatically redact it before sending (false = refuse request)."
                    ),
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "scan_secrets",
        "description": (
            "Scan text locally for common secret patterns (API keys, private keys, GitHub tokens, "
            "AWS keys, JWTs) without sending anything to an external LLM."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to scan locally."},
                "redact": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include redacted text in the response.",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "list_modes",
        "description": "List available prompt engineering mode presets and their descriptions.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_provider_status",
        "description": (
            "Return sanitized status of configured LLM providers and security settings "
            "(never exposes API keys)."
        ),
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
        "name": "Prompt Modes",
        "description": "Available prompt engineering mode presets.",
        "mimeType": "application/json",
    },
]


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
        "prompt_mode": cfg.get("prompt_mode", "auto"),
        "reply_language": cfg.get("reply_language", "auto"),
        "secret_guard": bool(cfg.get("secret_guard", True)),
        "preserve_clipboard": bool(cfg.get("preserve_clipboard", True)),
        "trust_localhost": bool(cfg.get("trust_localhost", True)),
        "allow_insecure_http": bool(cfg.get("allow_insecure_http", False)),
        "providers": providers_summary,
    }


def _modes_payload() -> list[dict[str, str]]:
    return [
        {"id": mode_id, "label": label, "description": _MODE_DESCRIPTIONS.get(mode_id, "")}
        for mode_id, label in PROMPT_MODES.items()
    ]


class McpServer:
    """In-process and stdio JSON-RPC 2.0 handler implementing MCP."""

    def __init__(self, config_loader: Callable[[], dict[str, Any]] = load_config) -> None:
        self._config_loader = config_loader

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Handle a single JSON-RPC 2.0 message (returns None for notifications)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(
                message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request"
            )

        method = message.get("method")
        has_id = "id" in message
        req_id = message.get("id")
        params = message.get("params") if isinstance(message.get("params"), dict) else {}

        if not has_id:
            # Notifications (e.g. notifications/initialized, notifications/cancelled) get no reply.
            return None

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
                    "capabilities": {
                        "tools": {},
                        "prompts": {},
                        "resources": {},
                    },
                    "serverInfo": {
                        "name": "prompt-enhancer",
                        "version": __version__,
                    },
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
                    "name": f"enhance-{mode_id}",
                    "description": _MODE_DESCRIPTIONS.get(mode_id, label),
                    "arguments": [
                        {
                            "name": "text",
                            "description": "Draft task description in Ukrainian or Russian",
                            "required": True,
                        },
                        {
                            "name": "reply_language",
                            "description": (
                                "Reply language (auto, Ukrainian, Russian, English, none)"
                            ),
                            "required": False,
                        },
                    ],
                }
                for mode_id, label in PROMPT_MODES.items()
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

        if name == "list_modes":
            return _jsonrpc_result(req_id, _tool_text(json.dumps(_modes_payload(), indent=2)))

        if name == "get_provider_status":
            cfg = self._config_loader()
            return _jsonrpc_result(
                req_id,
                _tool_text(json.dumps(_sanitized_config_summary(cfg), indent=2)),
            )

        if name == "scan_secrets":
            text = str(args.get("text", ""))
            detected = detect_secrets(text)
            payload: dict[str, Any] = {
                "has_secrets": bool(detected),
                "detected": detected,
            }
            if args.get("redact"):
                payload["redacted_text"] = redact_secrets(text)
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

        mode = str(args.get("mode", "auto") or "auto")
        if mode not in PROMPT_MODES:
            return _jsonrpc_result(
                req_id, _tool_text(f"Error: Unknown mode {mode!r}.", is_error=True)
            )

        reply_lang = str(args.get("reply_language", "auto") or "auto")
        if reply_lang == "none":
            reply_lang = ""

        cfg = self._config_loader()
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
        if cfg.get("secret_guard", True) and not is_local_provider(effective_cfg):
            found = detect_secrets(source)
            if found:
                if args.get("redact_secrets", True):
                    source = redact_secrets(source)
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
            result = enhance_prompt_detailed(
                cfg,
                source,
                reply_lang,
                mode=mode,
                provider_override=provider_override,
            )
        except ProviderError as e:
            return _jsonrpc_result(req_id, _tool_text(str(e), is_error=True))

        meta = {
            "provider": result.provider,
            "model": result.model,
            "mode": mode,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "elapsed_sec": round(result.elapsed_sec, 3),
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
        mode = name.removeprefix("enhance-")
        if mode not in PROMPT_MODES:
            return _jsonrpc_error(req_id, -32602, f"Unknown prompt: {name!r}")

        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        text = str(args.get("text", ""))
        reply_lang = str(args.get("reply_language", "auto") or "auto")
        system_prompt = build_system_prompt(reply_lang, mode=mode)
        return _jsonrpc_result(
            req_id,
            {
                "description": _MODE_DESCRIPTIONS.get(mode, PROMPT_MODES[mode]),
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": f"{system_prompt}\n\n---\n\n{text}",
                        },
                    }
                ],
            },
        )

    def _handle_resource_read(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        uri = str(params.get("uri", ""))
        if uri == "prompt-enhancer://config/summary":
            body = json.dumps(_sanitized_config_summary(self._config_loader()), indent=2)
        elif uri == "prompt-enhancer://modes":
            body = json.dumps(_modes_payload(), indent=2)
        else:
            return _jsonrpc_error(req_id, -32002, f"Resource not found: {uri!r}")
        return _jsonrpc_result(
            req_id,
            {
                "contents": [
                    {"uri": uri, "mimeType": "application/json", "text": body},
                ]
            },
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
