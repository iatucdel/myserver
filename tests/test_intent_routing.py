"""Verify prompt, tool visibility and dispatch independently of the LLM."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app import llm, turn
from app.mcp_client import DeviceMCPClient
from app.routing import READ_ACTIONS
from eval_scripts.legacy_gate import Intent, classify
from eval_scripts.eval_group3_rag import TECHNICAL_QUESTIONS


@pytest.fixture
def device():
    client = DeviceMCPClient("test", AsyncMock())
    for name in ("stm32_read_sensors", "stm32_get_faults", "stm32_get_channel_config",
                 "stm32_config_channel", "stm32_control_datalogger", "self.board.set_volume"):
        client._register_tool({"name": name, "description": name})
    client.call_tool = AsyncMock(return_value='{"temperature_c":29}')
    return client


def test_manual_questions():
    for case in TECHNICAL_QUESTIONS:
        assert classify(case["question"]) == Intent.MANUAL, case["id"]


@pytest.mark.parametrize("provider", ["gemini", "groq"])
@pytest.mark.parametrize("rag_enabled", [True, False])
def test_guidance_and_execution_prompts(provider, rag_enabled, device, monkeypatch):
    api = AsyncMock()
    api.post.return_value = httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
        "choices": [{"message": {"content": "ok"}}],
    })
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)
    monkeypatch.setattr(llm, "_get_gemini_api_keys", lambda: ["fake"])
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setattr(llm, "RAG_ENABLED", rag_enabled)
    monkeypatch.setattr(llm, "FULL_CONTEXT_DOCS_ENABLED", not rag_enabled)
    monkeypatch.setattr(llm, "_load_static_docs", lambda: "FULL_DOC_MARKER")
    lookup = AsyncMock()
    monkeypatch.setattr(llm.rag_store, "retrieve", lookup)

    def prompt(question):
        asyncio.run(llm.ask_llm(question, mcp_client=device))
        body = api.post.await_args.kwargs["json"]
        if provider == "gemini":
            return body["system_instruction"]["parts"][0]["text"]
        return body["messages"][0]["content"]

    guide = prompt("Hướng dẫn cách bật ngõ ra CH12.")
    assert "Không thực thi thao tác được mô tả" in guide
    assert "không chuyển sang xin quyền thực thi" in guide
    assert ("chỉ gọi search_technical_documents" in guide) == rag_enabled
    assert ("FULL_DOC_MARKER" in guide) == (not rag_enabled)
    allowed = ", ".join(sorted(READ_ACTIONS))
    assert allowed in guide and "set_output" not in READ_ACTIONS
    assert allowed not in prompt("Bật ngõ ra CH12.")
    lookup.assert_not_awaited()
    device.call_tool.assert_not_awaited()


@pytest.mark.parametrize("message, expected", [
    ("CH4 dùng cảm biến gì?", Intent.MANUAL),
    ("Cấu hình hiện tại của CH4 là gì?", Intent.READ),
    ("Đọc cấu hình kênh 4 và so sánh với mặc định.", Intent.COMPARE),
    ("Đừng bật CH12, chỉ kiểm tra trạng thái.", Intent.READ),
    ("Chỉnh độ sáng màn hình ESP32 về 55%", Intent.CONTROL),
    ("Tại sao trạm đang báo lỗi?", Intent.DIAGNOSE),
    ("Mã lỗi 0x1001 có nghĩa gì?", Intent.MANUAL),
    ("Xin chào!", Intent.CHAT),
])
def test_intent(message, expected):
    assert classify(message) == expected


def test_read_blocks_write_even_if_model_invents_call(device):
    with turn.request_scope() as scope:
        for gemini in (True, False):
            tools = llm._tools_for_turn(device, gemini=gemini)
            names = [t.get("function", t)["name"] for t in tools]
            assert "stm32_get_channel_config" in names
            assert "stm32_config_channel" not in names
        result = asyncio.run(llm._execute_mcp_tool(
            device, "stm32_control_datalogger", {"action": "set_output", "param_int": 12}
        ))
        assert "error" in result
    device.call_tool.assert_not_awaited()

@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_agent_mixed_read_and_docs(provider, device, monkeypatch):
    api = AsyncMock()
    calls = [(llm.SEARCH, {"query": "CH4 PB1"}), ("stm32_get_channel_config", {"channel_id": 4})]
    api.post.side_effect = [
        httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": n, "args": a}} for n, a in calls]}}],
            "choices": [{"message": {"role": "assistant", "tool_calls": [
                {"id": n, "function": {"name": n, "arguments": json.dumps(a)}} for n, a in calls]}}],
        }),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "PB1"}]}}],
                                  "choices": [{"message": {"content": "PB1"}}]}),
    ]
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setattr(llm, "RAG_ENABLED", True)
    lookup = AsyncMock(return_value=([], "manual evidence"))
    monkeypatch.setattr(llm.rag_store, "retrieve", lookup)
    device.call_tool.return_value = '{"channel_id":4,"is_enabled":false}'
    assert asyncio.run(llm.ask_llm("Đối chiếu CH4", mcp_client=device)) == "PB1"
    lookup.assert_awaited_once_with("CH4 PB1")
    device.call_tool.assert_awaited_once_with(*calls[1])
    body = json.dumps(api.post.await_args.kwargs["json"])
    assert "manual evidence" in body and "is_enabled" in body
    assert api.post.await_count == 2


@pytest.mark.parametrize("message", [
    "CH1 dùng chân ADC nào?", "Chân nối CH4 ở đâu?",
    "Tôi cần một chân để kết nối với STM32.",
    "Hệ số hiệu chuẩn mặc định của CH4?", "Cho tôi sơ đồ chân.",
])
def test_no_search_before_model_tool_call(message, monkeypatch):
    lookup = AsyncMock(return_value=([], "manual evidence"))
    monkeypatch.setattr(llm.rag_store, "retrieve", lookup)
    monkeypatch.setattr(llm, "RAG_ENABLED", True)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(llm, "_get_gemini_api_keys", lambda: ["fake"])
    api = AsyncMock()
    api.post.return_value = httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": "Bạn dùng bo mạch nào?"}]}}]
    })
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)
    assert asyncio.run(llm.ask_llm(message)) == "Bạn dùng bo mạch nào?"
    lookup.assert_not_awaited()
    assert api.post.await_count == 1
    assert llm.SEARCH in json.dumps(api.post.await_args.kwargs["json"]["tools"])


def test_local_search_limits(monkeypatch):
    lookup = AsyncMock(return_value=([], "manual"))
    monkeypatch.setattr(llm.rag_store, "retrieve", lookup)
    async def run():
        with turn.request_scope() as scope:
            assert not llm._tools_for_turn(None, gemini=True)
            assert "error" in await llm._dispatch(None, llm.SEARCH, {"query": "CH4"})
            scope.rag = True
            assert "error" in await llm._dispatch(None, llm.SEARCH, {"query": " "})
            for q in ["CH4", " CH4 ", "PB1"]:
                assert "context" in await llm._dispatch(None, llm.SEARCH, {"query": q})
            assert "error" in await llm._dispatch(None, llm.SEARCH, {"query": "CH1"})
            assert lookup.await_count == 2
    asyncio.run(run())


@pytest.mark.parametrize("message,action,param", [
    ("Đừng bật CH12, chỉ kiểm tra", "set_output", 12),
    ("Bật ngõ ra CH12", "set_output", 13),
    ("Bật ghi dữ liệu", "set_logging", 0),
    ("Đề xuất cấu hình CH1", "factory_reset", 1),
    ("Nếu pH thấp thì bật ghi dữ liệu", "set_logging", 1),
    ("Tắt ngõ ra CH12", "disable_channel", 12),
    ("Reset MCU", "reset_mcu", 0),
])
def test_unauthorized_action(device, message, action, param):
    with turn.request_scope() as scope:
        scope.write_request = llm.write_request(message)
        result = asyncio.run(llm._dispatch(device, "stm32_control_datalogger",
                            {"action": action, "param_int": param, "param_str": "1"}))
        assert "error" in result
        device.call_tool.assert_not_awaited()


def test_registry_real_schema_and_invalidation(device):
    device.call_tool = DeviceMCPClient.call_tool.__get__(device)
    cfg = {"channel_id": 1, "is_enabled": True, "metric_type": 5, "metric_type_name": "ph",
           "unit_type_name": "pH", "success": True}
    data = {"link_state": 3, "temperature": 7.4, "channels": [{"channel_id": 1, "status": 1, "value": 7.4}]}
    async def fake(name, args, timeout):
        return json.dumps(data if name == "stm32_read_sensors" else cfg)
    device._call_tool = AsyncMock(side_effect=fake)
    async def run():
        with turn.request_scope() as scope:
            for value in (7.4, 6.9):
                data["channels"][0]["value"] = value
                result = await llm._dispatch(device, "stm32_read_sensors", {})
                obj = json.loads(result["result"])
                assert "temperature" not in obj
                assert obj["channels"][0]["metric"] == "ph"
                assert obj["channels"][0]["value"] == value
            assert scope.metrics["metadata_calls"] == 1
            assert "value" not in device.registry.snapshot()[1]
            assert not DeviceMCPClient("other", AsyncMock()).registry.snapshot()
            await device.handle_incoming({"stm32_proposal_result": {"accepted": True, "channel_id": 1}})
            assert not device.registry.snapshot()
            cfg.update(custom_metric="conductivity", custom_unit="µS/cm")
            result = await llm._dispatch(device, "stm32_read_sensors", {})
            assert "conductivity" in result["result"]
            assert scope.metrics["metadata_calls"] == 2
            await device.call_tool("stm32_control_datalogger", {"action": "disable_channel", "param_int": 1})
            assert not device.registry.snapshot()
    asyncio.run(run())


@pytest.mark.parametrize("status,value", [(3, 12), (2, 12), (0, 12), (1, True), (1, float("nan")), (1, None)])
def test_registry_invalid(device, status, value):
    data = {"channels": [{"channel_id": 4, "status": status, "value": value}]}
    result = asyncio.run(device.registry.enrich(data, None))
    assert "value" not in result["channels"][0]


def test_registry_expiry_and_stalled_packet(device, monkeypatch):
    from app import channel_registry
    clock = 100
    monkeypatch.setattr(channel_registry, "time", type("Clock", (), {"monotonic": lambda: clock}))
    device.registry.remember(5, {"channel_id": 5, "metric_type": "ph", "unit_type": "pH", "is_enabled": True})
    data = {"channels": [], "timestamp_sec": 50}
    assert 5 in device.registry.snapshot()
    asyncio.run(device.registry.enrich(data, None))
    clock += 61
    assert not device.registry.snapshot()
    assert "error" in asyncio.run(device.registry.enrich(data, None))
    assert "error" in asyncio.run(device.registry.enrich({"channels": [], "link_state": 5}, None))


def test_config_preserves_calibration_on_partial_proposal(device):
    cfg = {"channel_id": 1, "is_enabled": True, "interface_mode_name": "adc",
           "metric_type_name": "temp", "unit_type_name": "c", "calib_type_name": "linear",
           "adc": {"scale_a": 100, "offset_b": 0}, "sample_interval_ms": 1000,
           "alarm_low": 0, "alarm_high": 50, "alarm_hysteresis": 1}
    device.call_tool.side_effect = [json.dumps(cfg), '{"pending_confirmation":true}']
    with turn.request_scope() as scope:
        scope.write_request = llm.write_request("Đề xuất cấu hình CH1 chu kỳ 2000 ms")
        result = asyncio.run(llm._dispatch(device, "stm32_config_channel",
                             {"channel_id": 1, "sample_interval_ms": 2000}))
        assert "pending_confirmation" in result["result"]
        args = device.call_tool.await_args.args[1]
        assert args["scale_a"] == 100 and args["alarm_high"] == 50
        assert args["apply_mode"] == "proposal" and args["sample_interval_ms"] == 2000


def test_config_read_failed_no_write(device):
    device.call_tool.return_value = '{"success":false}'
    with turn.request_scope() as scope:
        scope.write_request = llm.write_request("Đề xuất cấu hình CH1 chu kỳ 2000 ms")
        assert "error" in asyncio.run(llm._dispatch(device, "stm32_config_channel",
                                     {"channel_id": 1, "sample_interval_ms": 2000}))
        device.call_tool.assert_awaited_once_with("stm32_get_channel_config", {"channel_id": 1})


def test_simulator_rejects_sensor_name_as_unit():
    from ESP32.mcp_simulator import ESP32MCPSimulator, SIMULATED_MCP_TOOLS
    sim = ESP32MCPSimulator(log=lambda *_: None)
    client = DeviceMCPClient("sim", AsyncMock())
    for tool in SIMULATED_MCP_TOOLS:
        client._register_tool(tool)
    args = {"channel_id": 1, "unit_type": "LM35"}
    _, error = llm._validate_and_coerce_tool_args(client, "stm32_config_channel", args)
    assert "unit_type" in error
    response = sim.handle_request({"id": 1, "method": "tools/call",
                                  "params": {"name": "stm32_config_channel", "arguments": args}})
    assert response["result"]["isError"]
    args["unit_type"] = "C"
    assert not llm._validate_and_coerce_tool_args(client, "stm32_config_channel", args)[1]
