"""Exercise the simulator through its JSON-RPC boundary, without any API calls."""
import json

import pytest

from app.routing import permit_write
from ESP32.mcp_simulator import ESP32MCPSimulator


@pytest.fixture
def device():
    return ESP32MCPSimulator(log=lambda _: None, clock=lambda: 100, seed=42)


def call(device, tool, error=False, **args):
    reply = device.handle_request({"id": 1, "jsonrpc": "2.0", "method": "tools/call",
                                   "params": {"name": "stm32_" + tool, "arguments": args}})["result"]
    assert reply["isError"] is error, reply
    if not error:
        return json.loads(reply["content"][0]["text"])


def test_profiles_and_sampling(device):
    sample = call(device, "read_sensors")
    assert sample["channels"] == [{"channel_id": 1, "status": 1, "value": sample["temperature"]}]
    assert sample == call(device, "read_sensors")
    cfg = call(device, "get_channel_config", channel_id=1)
    assert (cfg["metric_type"], cfg["metric_type_name"], cfg["unit_type"], cfg["unit_type_name"]) == (1, "temp", 0, "c")
    assert cfg["adc"]["scale_a"] == 100
    device.clock = lambda: 101
    assert sample["temperature"] != call(device, "read_sensors")["temperature"]
    water = ESP32MCPSimulator(log=lambda _: None, profile="water", seed=42)
    assert call(water, "get_channel_config", channel_id=3)["metric_type_name"] == "ph"
    assert call(water, "read_sensors")["active_channel_count"] == 5
    assert not call(device, "get_channel_config", channel_id=3)["is_enabled"]


@pytest.mark.parametrize("choice,code", [(True, 0), (False, 0x15), (None, 0x16)])
def test_proposal_lifecycle(device, choice, code):
    request = dict(channel_id=1, sample_interval_ms=2000, scale_a="100", metric_type="temperature", unit_type="C")
    start = call(device, "config_channel", **request)
    call(device, "config_channel", error=True, apply_mode="direct", **request)
    assert call(device, "read_sensors")["last_proposal"]["pending"]
    assert call(device, "get_channel_config", channel_id=1)["sample_interval_ms"] == 1000
    if choice is None:
        device.clock = lambda: 160
    event = device.resolve_pending_proposal(choice is not False)["stm32_proposal_result"]
    assert event["sequence_id"] == start["sequence_id"]
    assert event["status_code"] == code and event["accepted"] == (code == 0)
    assert device.poll_event() is None and device.resolve_pending_proposal(True) is None
    assert call(device, "get_channel_config", channel_id=1)["sample_interval_ms"] == (2000 if choice else 1000)


@pytest.mark.parametrize("args", [
    {"channel_id": True}, {"channel_id": 18}, {"channel_id": 1, "scale_a": "nan"},
    {"channel_id": 1, "sample_interval_ms": 49}, {"channel_id": 1, "interface_mode": "rs485"},
    {"channel_id": 15, "interface_mode": "rs485", "modbus_data_type": "wrong"},
    {"channel_id": 1, "apply_mode": "other"}, {"channel_id": 1, "metric_type": "LM35"},
])
def test_invalid_config_no_mutation(device, args):
    call(device, "config_channel", error=True, **args)
    assert device.state["last_proposal"] is None and device.state["config_version"] == 1


def test_pin_conflict_and_missing_sample(device):
    call(device, "config_channel", channel_id=7, apply_mode="direct")
    call(device, "config_channel", channel_id=8, interface_mode="din", error=True)
    assert call(device, "read_sensors")["channels"][-1]["status"] == 3


def test_fault_is_not_disconnect(device):
    device.toggle_simulated_fault()
    assert call(device, "get_faults")["faults"][0]["code"] == 4099
    assert call(device, "read_sensors")["channels"][0]["status"] == 1
    device.online = False
    assert call(device, "read_sensors")["channels"] == []
    call(device, "config_channel", channel_id=1, apply_mode="direct", error=True)
    device.online = True
    assert call(device, "read_sensors")["active_channel_count"] == 1


def test_output_wire_format_and_guard(device):
    args = {"action": "set_output", "param_int": 12, "param_str": "0", "param_float": "1"}
    assert not permit_write("tat ngo ra ch12", "stm32_control_datalogger", args)
    call(device, "control_datalogger", **args)
    result = call(device, "control_datalogger", action="get_output_state", param_int=12)
    assert result["result_msg"] == "CH12 OUT=1" and result["result_code"] == 1
    assert result["success"] and result["status"] == 2


@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_pending_never_needs_another_generation(device, provider, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import httpx
    from app import llm
    from app.mcp_client import DeviceMCPClient
    from ESP32.mcp_simulator import SIMULATED_MCP_TOOLS

    client = DeviceMCPClient("test", AsyncMock())
    for tool in SIMULATED_MCP_TOOLS:
        client._register_tool(tool)

    async def respond(name, args, timeout):
        return json.dumps(call(device, name.removeprefix("stm32_"), **args))

    client._call_tool = AsyncMock(side_effect=respond)
    args = {"channel_id": 1, "sample_interval_ms": 2000}
    name = "stm32_config_channel"
    api = AsyncMock()
    api.post.side_effect = [httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"functionCall": {"name": name, "args": args}}]}}],
        "choices": [{"message": {"tool_calls": [{"id": "1", "function": {
            "name": name, "arguments": json.dumps(args)}}]}}],
    }), httpx.Response(429)]
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)
    answer = asyncio.run(llm.ask_llm("Đề xuất cấu hình CH1 chu kỳ 2000 ms", mcp_client=client))
    assert "ENTER" in answer and "BACK" in answer and "chưa được áp dụng" in answer
    assert api.post.await_count == 1 and client.proposal_pending
    assert device.state["channels_config"][1]["sample_interval_ms"] == 1000
