"""Tests for the Prompt Enhancer v3 MCP stdio JSON-RPC 2.0 server."""

import io
import json
from pathlib import Path
from unittest.mock import patch

from prompt_enhancer import __version__, mcp_server
from prompt_enhancer.config import default_config
from prompt_enhancer.pipeline import PipelineResult
from prompt_enhancer.profiles import ProfileStore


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
    assert init_resp["result"]["serverInfo"]["version"] == __version__
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"}) == {
        "jsonrpc": "2.0",
        "id": 2,
        "result": {},
    }


def test_tools_list_and_sanitized_status(tmp_path: Path):
    store = ProfileStore(user_dir=tmp_path / "profiles")
    server = mcp_server.McpServer(config_loader=_make_cfg, profile_store=store)

    tools_resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {
        "enhance_prompt",
        "scan_secrets",
        "list_modes",
        "list_profiles",
        "get_provider_status",
    } == names

    profiles_resp = server.handle_message(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_profiles"}}
    )
    profiles = json.loads(profiles_resp["result"]["content"][0]["text"])
    assert len(profiles) == 10

    status_resp = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_provider_status"},
        }
    )
    raw = status_resp["result"]["content"][0]["text"]
    assert "dummy-value-never-exposed" not in raw
    parsed = json.loads(raw)
    assert parsed["providers"]["gemini"]["key_configured"] is True


def test_scan_secrets_and_pipeline_enhance(tmp_path: Path):
    store = ProfileStore(user_dir=tmp_path / "profiles")
    server = mcp_server.McpServer(config_loader=_make_cfg, profile_store=store)
    sample_google = "AIza" + "0123456789abcdefGHIJKLMNO"

    blocked = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "enhance_prompt",
                "arguments": {"text": f"Fix {sample_google}", "redact_secrets": False},
            },
        }
    )
    assert blocked["result"]["isError"] is True
    assert sample_google not in blocked["result"]["content"][0]["text"]

    fake = PipelineResult(
        text="Fix auth configuration.\n\nReply in Ukrainian.",
        model="gemini-flash-lite-latest",
        provider="gemini",
        profile_id="coding_agent",
        pipeline_mode="deep",
        input_tokens=40,
        output_tokens=20,
        total_calls=2,
        elapsed_sec=0.8,
        ambiguities=["Which auth provider?"],
    )
    with patch.object(mcp_server, "run_pipeline", return_value=fake) as mock_call:
        ok = server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "enhance_prompt",
                    "arguments": {
                        "text": f"Пофікси {sample_google}",
                        "mode": "coding",
                        "pipeline_mode": "deep",
                    },
                },
            }
        )
    assert ok["result"]["isError"] is False
    sent_source = mock_call.call_args[0][1]
    assert sample_google not in sent_source
    meta = json.loads(ok["result"]["content"][1]["text"])
    assert meta["pipeline_mode"] == "deep"
    assert meta["total_calls"] == 2
    assert meta["redacted_secret_types"] == ["Google API key"]


def test_prompts_resources_and_serve_stdio(tmp_path: Path):
    store = ProfileStore(user_dir=tmp_path / "profiles")
    server = mcp_server.McpServer(config_loader=_make_cfg, profile_store=store)

    plist = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    assert len(plist["result"]["prompts"]) == 10

    pget = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "prompts/get",
            "params": {"name": "enhance-unity_gamedev", "arguments": {"text": "Оптимізуй URP"}},
        }
    )
    assert "Unity" in pget["result"]["messages"][0]["content"]["text"]

    inp = io.StringIO("{bad\n" + json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}) + "\n")
    out = io.StringIO()
    server.serve_stdio(inp, out)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == -32700
    assert lines[1]["result"] == {}
