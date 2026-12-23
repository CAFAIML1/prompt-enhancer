"""Tests for the Prompt Enhancer MCP stdio JSON-RPC 2.0 server."""

import io
import json
from unittest.mock import patch

from prompt_enhancer import mcp_server
from prompt_enhancer.config import default_config
from prompt_enhancer.providers import EnhanceResult


def _make_cfg() -> dict:
    cfg = default_config()
    cfg["providers"]["gemini"]["api_key"] = "dummy-value-never-exposed"
    return cfg


def test_initialize_ping_and_notification():
    server = mcp_server.McpServer(config_loader=_make_cfg)

    init_resp = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        }
    )
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "prompt-enhancer"
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"
    assert "tools" in init_resp["result"]["capabilities"]

    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"}) == {
        "jsonrpc": "2.0",
        "id": 2,
        "result": {},
    }


def test_tools_list_and_sanitized_status():
    server = mcp_server.McpServer(config_loader=_make_cfg)

    tools_resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert names == {"enhance_prompt", "scan_secrets", "list_modes", "get_provider_status"}

    status_resp = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "get_provider_status"},
        }
    )
    raw = status_resp["result"]["content"][0]["text"]
    assert "dummy-value-never-exposed" not in raw
    parsed = json.loads(raw)
    assert parsed["providers"]["gemini"]["key_configured"] is True
    assert parsed["providers"]["openai"]["key_configured"] is False


def test_scan_secrets_tool_and_secret_guard_in_enhance():
    server = mcp_server.McpServer(config_loader=_make_cfg)
    sample_google = "AIza" + "0123456789abcdefGHIJKLMNO"

    scan = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "scan_secrets",
                "arguments": {"text": sample_google, "redact": True},
            },
        }
    )
    scan_data = json.loads(scan["result"]["content"][0]["text"])
    assert scan_data["has_secrets"] is True
    assert "Google API key" in scan_data["detected"]
    assert sample_google not in scan_data["redacted_text"]

    # Refuse when redact_secrets=False
    blocked = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "enhance_prompt",
                "arguments": {"text": f"Fix {sample_google}", "redact_secrets": False},
            },
        }
    )
    assert blocked["result"]["isError"] is True
    assert sample_google not in blocked["result"]["content"][0]["text"]

    # Redact automatically when redact_secrets=True
    fake_result = EnhanceResult(
        text="Fix auth configuration.\n\nReply in Ukrainian.",
        model="gemini-flash-lite-latest",
        provider="gemini",
        input_tokens=15,
        output_tokens=8,
        elapsed_sec=0.4,
    )
    with patch.object(mcp_server, "enhance_prompt_detailed", return_value=fake_result) as mock_call:
        ok = server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "enhance_prompt",
                    "arguments": {"text": f"Пофікси {sample_google}", "mode": "coding"},
                },
            }
        )
    assert ok["result"]["isError"] is False
    sent_source = mock_call.call_args[0][1]
    assert sample_google not in sent_source
    assert "<REDACTED_API_KEY>" in sent_source
    meta = json.loads(ok["result"]["content"][1]["text"])
    assert meta["redacted_secret_types"] == ["Google API key"]
    assert meta["input_tokens"] == 15


def test_prompts_resources_and_errors():
    server = mcp_server.McpServer(config_loader=_make_cfg)

    plist = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    assert len(plist["result"]["prompts"]) == 4

    pget = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "prompts/get",
            "params": {"name": "enhance-coding", "arguments": {"text": "Додай тести"}},
        }
    )
    assert "Acceptance criteria" in pget["result"]["messages"][0]["content"]["text"]

    rlist = server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
    uris = {r["uri"] for r in rlist["result"]["resources"]}
    assert "prompt-enhancer://config/summary" in uris

    rread = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "resources/read",
            "params": {"uri": "prompt-enhancer://modes"},
        }
    )
    assert "coding" in rread["result"]["contents"][0]["text"]

    unknown = server.handle_message({"jsonrpc": "2.0", "id": 5, "method": "nope/method"})
    assert unknown["error"]["code"] == -32601


def test_serve_stdio_round_trip():
    server = mcp_server.McpServer(config_loader=_make_cfg)
    inp = io.StringIO(
        "{not json\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"})
        + "\n"
    )
    out = io.StringIO()
    server.serve_stdio(inp, out)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(lines) == 2
    assert lines[0]["error"]["code"] == -32700
    assert lines[1] == {"jsonrpc": "2.0", "id": 7, "result": {}}
