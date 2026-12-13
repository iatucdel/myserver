import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.mcp_client import DeviceMCPClient, MCPCallError, sanitize_tool_name


def test_sanitize_tool_name() -> None:
    assert sanitize_tool_name("self.board.set_brightness") == "self_board_set_brightness"
    assert sanitize_tool_name("stm32_read_sensors") == "stm32_read_sensors"
    assert sanitize_tool_name("123.sensor") == "t_123_sensor"
    assert sanitize_tool_name("   ") == "tool"


def test_mcp_discover_tools_with_pagination_and_call() -> None:
    async def _run() -> None:
        sent: list[dict[str, Any]] = []

        async def fake_send(msg: dict[str, Any]) -> None:
            sent.append(msg)
            payload = msg["payload"]
            req_id = payload["id"]
            method = payload["method"]
            params = payload["params"]

            if method == "initialize":
                asyncio.create_task(
                    client.handle_incoming(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "protocolVersion": "2024-11-05",
                                "serverInfo": {"name": "esp32-s3", "version": "1.0.0"},
                            },
                        }
                    )
                )
            elif method == "tools/list":
                cursor = params.get("cursor", "")
                if cursor == "":
                    resp = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "tools": [
                                {
                                    "name": "self.board.set_brightness",
                                    "description": "Set AMOLED brightness",
                                    "inputSchema": {
                                        "type": "object",
                                        "properties": {"brightness": {"type": "integer"}},
                                        "required": ["brightness"],
                                    },
                                }
                            ],
                            "nextCursor": "page_2",
                        },
                    }
                else:
                    resp = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "tools": [
                                {
                                    "name": "stm32_read_sensors",
                                    "description": "Read STM32 telemetry",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ],
                            "nextCursor": "",
                        },
                    }
                asyncio.create_task(client.handle_incoming(resp))
            elif method == "tools/call":
                assert params["name"] == "self.board.set_brightness"
                assert params["arguments"] == {"brightness": 80}
                asyncio.create_task(
                    client.handle_incoming(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "content": [{"type": "text", "text": "true"}],
                                "isError": False,
                            },
                        }
                    )
                )

        client = DeviceMCPClient(session_id="sess-1", send_json=fake_send)
        tools = await client.discover_tools()

        assert client.is_ready is True
        assert client.server_info["name"] == "esp32-s3"
        assert [t.original_name for t in tools] == [
            "self.board.set_brightness",
            "stm32_read_sensors",
        ]
        assert client.resolve_original_name("self_board_set_brightness") == "self.board.set_brightness"

        llm_tools = client.get_tools_for_llm()
        assert [t["function"]["name"] for t in llm_tools] == [
            "self_board_set_brightness",
            "stm32_read_sensors",
        ]

        # Call using sanitized LLM tool name -> must send original ESP32 name
        out = await client.call_tool("self_board_set_brightness", {"brightness": 80})
        assert out == "true"
        assert client.pending_count == 0

    asyncio.run(_run())


def test_mcp_error_is_error_and_timeout_cleanup() -> None:
    async def _run() -> None:
        async def fake_send(msg: dict[str, Any]) -> None:
            payload = msg["payload"]
            req_id = payload["id"]
            tool_name = payload["params"]["name"]

            if tool_name == "unknown_tool":
                asyncio.create_task(
                    client.handle_incoming(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {"code": -32601, "message": "Unknown tool"},
                        }
                    )
                )
            elif tool_name == "failing_tool":
                asyncio.create_task(
                    client.handle_incoming(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "content": [{"type": "text", "text": "UART bus busy"}],
                                "isError": True,
                            },
                        }
                    )
                )
            # "hang_tool" intentionally never replies

        client = DeviceMCPClient(session_id="sess-2", send_json=fake_send)

        with pytest.raises(MCPCallError, match="Unknown tool"):
            await client.call_tool("unknown_tool", {})

        with pytest.raises(MCPCallError, match="UART bus busy"):
            await client.call_tool("failing_tool", {})

        with pytest.raises(MCPCallError, match="timed out"):
            await client.call_tool("hang_tool", {}, timeout=0.05)

        assert client.pending_count == 0

        # Late response after timeout must be safely ignored
        await client.handle_incoming(
            {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": "late"}]}}
        )
        assert client.pending_count == 0

    asyncio.run(_run())


def test_mcp_stm32_recovery_and_close_abort() -> None:
    async def _run() -> None:
        alerts: list[str] = []

        async def on_alert(msg: str) -> None:
            alerts.append(msg)

        async def noop_send(msg: dict[str, Any]) -> None:
            return None

        client = DeviceMCPClient(
            session_id="sess-3",
            send_json=noop_send,
            on_stm32_recovery=on_alert,
        )

        # Proactive non-JSON-RPC alert
        await client.handle_incoming(
            {"stm32_recovery": "Bo thu thap du lieu STM32 khong phan hoi"}
        )
        assert client.stm32_degraded is True
        assert alerts == ["Bo thu thap du lieu STM32 khong phan hoi"]

        # Closing client must immediately fail in-flight call
        inflight = asyncio.create_task(client.call_tool("stm32_read_sensors", {}, timeout=5.0))
        await asyncio.sleep(0.01)
        assert client.pending_count == 1
        client.close("WebSocket disconnected")

        with pytest.raises(MCPCallError, match="WebSocket disconnected"):
            await inflight
        assert client.pending_count == 0

    asyncio.run(_run())


def test_ws_mcp_handshake_discovery_and_stm32_recovery() -> None:
    app = create_app()
    client = TestClient(app)

    with client.websocket_connect(
        "/datalogger-host/v1/", headers={"Device-Id": "AA:BB:CC:DD:EE:FF"}
    ) as ws:
        ws.send_json(
            {
                "type": "hello",
                "version": 1,
                "features": {"mcp": True},
                "transport": "websocket",
                "audio_params": {
                    "format": "opus",
                    "sample_rate": 16000,
                    "channels": 1,
                    "frame_duration": 60,
                },
            }
        )

        # 1. Receive hello ACK
        ack = ws.receive_json()
        assert ack["type"] == "hello"
        session_id = ack["session_id"]

        # 2. Server immediately sends MCP initialize (id=1)
        init_req = ws.receive_json()
        assert init_req["type"] == "mcp"
        assert init_req["session_id"] == session_id
        assert init_req["payload"]["method"] == "initialize"
        init_id = init_req["payload"]["id"]

        ws.send_json(
            {
                "session_id": session_id,
                "type": "mcp",
                "payload": {
                    "jsonrpc": "2.0",
                    "id": init_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "serverInfo": {"name": "esp32-datalogger", "version": "1.0"},
                    },
                },
            }
        )

        # 3. Server sends MCP tools/list (id=2)
        list_req = ws.receive_json()
        assert list_req["type"] == "mcp"
        assert list_req["payload"]["method"] == "tools/list"
        assert list_req["payload"]["params"]["withUserTools"] is False
        list_id = list_req["payload"]["id"]

        ws.send_json(
            {
                "session_id": session_id,
                "type": "mcp",
                "payload": {
                    "jsonrpc": "2.0",
                    "id": list_id,
                    "result": {
                        "tools": [
                            {
                                "name": "stm32_read_sensors",
                                "description": "Read STM32 sensors",
                                "inputSchema": {"type": "object", "properties": {}},
                            },
                            {
                                "name": "stm32_control_datalogger",
                                "description": "Control STM32 datalogger",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"action": {"type": "string"}},
                                },
                            },
                        ],
                        "nextCursor": "",
                    },
                },
            }
        )

        # 4. ESP32 sends proactive stm32_recovery notification -> WS must stay healthy
        ws.send_json(
            {
                "session_id": session_id,
                "type": "mcp",
                "payload": {"stm32_recovery": "STM32 khong phan hoi"},
            }
        )

        # 5. Ping confirms WebSocket receive loop is still alive
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert pong["session_id"] == session_id


def test_mcp_proposal_result_push_and_long_timeout() -> None:
    from unittest.mock import patch
    from app.mcp_client import DEFAULT_CALL_TIMEOUT_S, LONG_CALL_TIMEOUT_S

    async def _run() -> None:
        proposal_events: list[dict[str, Any]] = []
        recorded_timeouts: list[float] = []

        async def on_proposal(data: dict[str, Any]) -> None:
            proposal_events.append(data)

        async def fake_send(msg: dict[str, Any]) -> None:
            payload = msg["payload"]
            if payload["method"] == "tools/call":
                asyncio.create_task(
                    client.handle_incoming(
                        {
                            "jsonrpc": "2.0",
                            "id": payload["id"],
                            "result": {
                                "content": [{"type": "text", "text": json.dumps({"success": True})}],
                                "isError": False,
                            },
                        }
                    )
                )

        client = DeviceMCPClient(
            session_id="sess-proposal",
            send_json=fake_send,
            on_stm32_proposal_result=on_proposal,
        )
        client._register_tool(
            {
                "name": "stm32_config_channel",
                "description": "Config channel",
                "inputSchema": {"type": "object", "properties": {"channel_id": {"type": "integer"}}},
            }
        )
        client._register_tool(
            {
                "name": "self.board.get_status",
                "description": "Board status",
                "inputSchema": {"type": "object", "properties": {}},
            }
        )
        assert client.get_tool("self_board_get_status") is not None
        assert client.get_tool("stm32_config_channel") is not None

        orig_send_req = client._send_request

        async def spy_send_request(
            method: str,
            params: dict[str, Any] | None = None,
            timeout: float = DEFAULT_CALL_TIMEOUT_S,
        ) -> Any:
            recorded_timeouts.append(timeout)
            return await orig_send_req(method, params, timeout=timeout)

        with patch.object(client, "_send_request", side_effect=spy_send_request):
            await client.call_tool("stm32_config_channel", {"channel_id": 1})
            await client.call_tool("self_board_get_status", {})

        assert recorded_timeouts == [LONG_CALL_TIMEOUT_S, DEFAULT_CALL_TIMEOUT_S]

        await client.handle_incoming(
            {
                "stm32_proposal_result": {
                    "channel_id": 1,
                    "sequence_id": 20,
                    "accepted": True,
                    "status_code": 0,
                    "message": "ACCEPTED",
                }
            }
        )
        assert client.has_unseen_proposal_result is True
        assert client.last_proposal_result is not None
        assert client.last_proposal_result["accepted"] is True
        assert len(proposal_events) == 1 and proposal_events[0]["channel_id"] == 1

    asyncio.run(_run())


def test_gemini_schema_sanitization_strips_integer_enum() -> None:
    from app.mcp_client import MCPTool

    tool = MCPTool(
        original_name="stm32_config_channel",
        sanitized_name="stm32_config_channel",
        description="Configure channel",
        input_schema={
            "type": "object",
            "properties": {
                "apply_mode": {"type": "string", "enum": ["proposal", "direct"]},
                "modbus_fc": {"type": "integer", "enum": [3, 4]},
            },
        },
    )
    decl = tool.to_gemini_declaration()
    props = decl["parameters"]["properties"]
    assert props["apply_mode"]["enum"] == ["proposal", "direct"]
    assert "enum" not in props["modbus_fc"]
    assert "3, 4" in props["modbus_fc"]["description"]

