import asyncio
import json
from pathlib import Path
import threading
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx

from app.llm import ConversationMemory, ask_llm, call_gemini, call_groq
from app.main import create_app
from app.mcp_client import DeviceMCPClient, MCPTool


def _make_ready_mcp_client() -> tuple[DeviceMCPClient, list[dict[str, Any]]]:
    """Create a DeviceMCPClient with pre-registered ESP32/STM32 tools and fake transport."""
    sent_requests: list[dict[str, Any]] = []

    async def fake_send(envelope: dict[str, Any]) -> None:
        sent_requests.append(envelope)
        payload = envelope["payload"]
        req_id = payload["id"]
        method = payload["method"]
        params = payload["params"]

        if method == "tools/call":
            tool_name = params["name"]
            args = params.get("arguments", {})
            if tool_name == "stm32_read_sensors":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"temp": 29.5, "hum": 64.2, "status": "ok"}),
                            }
                        ],
                        "isError": False,
                    },
                }
            elif tool_name == "self.board.set_volume":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"volume": args.get("volume", 50)})}],
                        "isError": False,
                    },
                }
            else:
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}],
                        "isError": True,
                    },
                }
            asyncio.create_task(client.handle_incoming(resp))

    client = DeviceMCPClient(session_id="test-mcp-session", send_json=fake_send)
    client._register_tool(
        {
            "name": "stm32_read_sensors",
            "description": "Read STM32 temperature and humidity sensors",
            "inputSchema": {"type": "object", "properties": {}},
        }
    )
    client._register_tool(
        {
            "name": "self.board.set_volume",
            "description": "Set ESP32 speaker volume (0-100)",
            "inputSchema": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "SetVolumeParams",
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "volume": {
                        "type": "integer",
                        "description": "Volume level 0-100",
                        "minimum": 0,
                        "maximum": 100,
                        "default": 50,
                    }
                },
                "required": ["volume", "non_existent_field"],
            },
        }
    )
    client.is_ready = True
    return client, sent_requests


def test_gemini_declaration_sanitization_and_empty_properties() -> None:
    tool_empty = MCPTool(
        original_name="stm32_read_sensors",
        sanitized_name="stm32_read_sensors",
        description="Read sensors",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    )
    decl_empty = tool_empty.to_gemini_declaration()
    assert decl_empty == {"name": "stm32_read_sensors", "description": "Read sensors"}
    assert "parameters" not in decl_empty

    client, _ = _make_ready_mcp_client()
    gemini_decls = client.get_tools_for_gemini()
    vol_decl = next(d for d in gemini_decls if d["name"] == "self_board_set_volume")
    params = vol_decl["parameters"]
    assert "$schema" not in params
    assert "additionalProperties" not in params
    assert "title" not in params
    assert "default" not in params["properties"]["volume"]
    assert params["required"] == ["volume"]


def test_call_gemini_multi_round_tool_loop_and_thought_signature() -> None:
    async def _run() -> None:
        mcp_client, sent_requests = _make_ready_mcp_client()
        captured_payloads: list[dict[str, Any]] = []

        async def fake_post(
            self: httpx.AsyncClient,
            url: str,
            *,
            params: dict[str, Any] | None = None,
            json: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> httpx.Response:
            assert json is not None
            captured_payloads.append(json)
            req = httpx.Request("POST", url)
            if len(captured_payloads) == 1:
                body = {
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "self_board_set_volume",
                                            "args": {"volume": 75},
                                        },
                                        "thoughtSignature": "sig-gemini3-xyz",
                                    }
                                ],
                            }
                        }
                    ]
                }
            elif len(captured_payloads) == 2:
                body = {
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "unknown_tool",
                                            "args": {},
                                        }
                                    }
                                ],
                            }
                        }
                    ]
                }
            else:
                body = {
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [{"text": "Đã đặt âm lượng lên 75."}],
                            }
                        }
                    ]
                }
            return httpx.Response(200, request=req, json=body)

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            reply = await call_gemini(
                "Tăng âm lượng lên 75",
                api_key="fake-key",
                mcp_client=mcp_client,
            )

        assert reply == "Đã đặt âm lượng lên 75."
        assert len(captured_payloads) == 3
        assert "tools" in captured_payloads[0]
        assert len(captured_payloads[0]["tools"][0]["functionDeclarations"]) == 2

        # Verify original ESP32 name was sent over MCP JSON-RPC
        assert sent_requests[0]["payload"]["params"]["name"] == "self.board.set_volume"
        assert sent_requests[0]["payload"]["params"]["arguments"] == {"volume": 75}

        # Verify Gemini 3 thoughtSignature preserved verbatim and functionResponse appended
        second_contents = captured_payloads[1]["contents"]
        assert second_contents[1]["parts"][0]["thoughtSignature"] == "sig-gemini3-xyz"
        assert second_contents[2]["role"] == "user"
        assert second_contents[2]["parts"][0]["functionResponse"]["name"] == "self_board_set_volume"
        assert "75" in second_contents[2]["parts"][0]["functionResponse"]["response"]["result"]

        # Verify failing MCP call was passed back cleanly as {"error": ...}
        third_contents = captured_payloads[2]["contents"]
        err_resp = third_contents[4]["parts"][0]["functionResponse"]["response"]
        assert "error" in err_resp

    asyncio.run(_run())


def test_piper_length_scale_and_vietnamese_lexicon() -> None:
    import app.tts as tts_mod

    with patch.dict("os.environ", {"PIPER_LENGTH_SCALE": "0.85"}):
        assert tts_mod._get_piper_length_scale() == 0.85
    with patch.dict("os.environ", {"PIPER_LENGTH_SCALE": "invalid"}):
        assert tts_mod._get_piper_length_scale() == tts_mod.DEFAULT_PIPER_LENGTH_SCALE

    normalized = tts_mod._normalize_for_vietnamese_tts(
        "STM32 đo 28.4°C, độ ẩm 62.5%, kết nối RS485 và Wi-Fi."
    )
    assert "ét tê mờ ba hai" in normalized
    assert "28 phẩy 4 độ xê" in normalized
    assert "62 phẩy 5 phần trăm" in normalized
    assert "rờ ét bốn tám năm" in normalized
    assert "oai phai" in normalized


def test_esp32_mcp_simulator_tools_and_logs() -> None:
    from ESP32.mcp_simulator import ESP32MCPSimulator

    logs: list[str] = []
    sim = ESP32MCPSimulator(log=logs.append)

    init_resp = sim.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "esp32-s3-datalogger-sim"

    list_resp = sim.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {
        "self.get_device_status",
        "self.board.get_status",
        "self.board.set_volume",
        "self.board.set_brightness",
        "self.board.set_mute",
        "self.screen.set_theme",
        "self.board.set_sleep_mode",
        "self.system.reconfigure_wifi",
        "stm32_read_sensors",
        "stm32_get_faults",
        "stm32_control_datalogger",
    }.issubset(tool_names)

    vol_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "self.board.set_volume", "arguments": {"volume": 88}},
        }
    )
    assert vol_resp is not None and sim.state["volume"] == 88

    theme_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "self.screen.set_theme", "arguments": {"theme": "light"}},
        }
    )
    assert theme_resp is not None and sim.state["theme"] == "light"

    sens_resp = sim.handle_request(
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "stm32_read_sensors", "arguments": {}}}
    )
    assert sens_resp is not None
    sens_data = json.loads(sens_resp["result"]["content"][0]["text"])
    assert sens_data["temperature"] == sens_data["channels"][0]["value"]
    assert sens_data["active_channel_count"] == 1 and sens_data["link_state"] == 3

    active, recovery_payload = sim.toggle_simulated_fault()
    assert active is True and not recovery_payload

    faults_resp = sim.handle_request(
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "stm32_get_faults", "arguments": {}}}
    )
    assert faults_resp is not None
    faults_data = json.loads(faults_resp["result"]["content"][0]["text"])
    assert faults_data["fault_count"] == 1

    ctrl_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "stm32_control_datalogger",
                "arguments": {"action": "set_interval", "param_int": 10},
            },
        }
    )
    assert ctrl_resp["result"]["isError"] and sim.state["interval_s"] == 5

    sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "stm32_control_datalogger", "arguments": {"action": "clear_faults"}},
        }
    )
    assert sim.state["faults"] == [] and sim.state["rs485_ok"] is True

    sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "stm32_control_datalogger", "arguments": {"action": "reset_mcu"}},
        }
    )
    assert sim.state["mcu_reset_count"] == 1
    assert any("[ESP32 STATE] volume: 65% -> 88%" in line for line in logs)
    assert any("[ESP32 MCP ->] result (id=5, isError=False)" in line for line in logs)


def test_call_groq_tool_loop_and_invalid_json_arguments() -> None:
    async def _run() -> None:
        mcp_client, sent_requests = _make_ready_mcp_client()
        captured_payloads: list[dict[str, Any]] = []

        async def fake_post(
            self: httpx.AsyncClient,
            url: str,
            *,
            headers: dict[str, Any] | None = None,
            json: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> httpx.Response:
            assert json is not None
            captured_payloads.append(json)
            req = httpx.Request("POST", url)
            if len(captured_payloads) == 1:
                body = {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "stm32_read_sensors",
                                            "arguments": "{}",
                                        },
                                    },
                                    {
                                        "id": "call_2",
                                        "type": "function",
                                        "function": {
                                            "name": "self_board_set_volume",
                                            "arguments": "{not-valid-json",
                                        },
                                    },
                                ],
                            }
                        }
                    ]
                }
            else:
                body = {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "Nhiệt độ hiện tại là 29.5°C và độ ẩm 64.2%.",
                            }
                        }
                    ]
                }
            return httpx.Response(200, request=req, json=body)

        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            reply = await call_groq(
                "Đọc cảm biến STM32",
                api_key="fake-groq-key",
                mcp_client=mcp_client,
            )

        assert "29.5" in reply
        assert len(captured_payloads) == 2
        assert captured_payloads[0]["tool_choice"] == "auto"
        assert sent_requests[0]["payload"]["params"]["name"] == "stm32_read_sensors"

        tool_msgs = [m for m in captured_payloads[1]["messages"] if m.get("role") == "tool"]
        assert len(tool_msgs) == 2
        assert json.loads(tool_msgs[0]["content"])["result"]
        assert "error" in json.loads(tool_msgs[1]["content"])

    asyncio.run(_run())








def test_ask_llm_stm32_degraded_notice_does_not_pollute_memory(tmp_path: Path) -> None:
    async def _run() -> None:
        mcp_client, _ = _make_ready_mcp_client()
        mcp_client.stm32_degraded = True
        mcp_client.last_recovery_message = "UART timeout on STM32"

        captured_message: list[str] = []

        async def fake_call_gemini(
            message: str,
            api_key: str,
            history: list[dict[str, str]] | None = None,
            model: str | None = None,
            mcp_client: DeviceMCPClient | None = None,
        ) -> str:
            captured_message.append(message)
            return "STM32 đang phục hồi."

        mem = ConversationMemory(max_messages=20, file_path=tmp_path / "hist.json")
        with (
            patch.dict("os.environ", {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "fake"}),
            patch("app.llm.RAG_ENABLED", False),
            patch("app.llm.call_gemini", side_effect=fake_call_gemini),
            patch("app.llm.memory", mem),
        ):
            from app.llm import chat_with_memory

            reply, hist_len = await chat_with_memory(
                "dev-degraded", "Đọc cảm biến", mcp_client=mcp_client
            )

        assert reply == "STM32 đang phục hồi."
        assert hist_len == 2
        assert "UART timeout on STM32" in captured_message[0]
        saved = mem.get_history("dev-degraded")
        assert saved[0]["content"] == "Đọc cảm biến"

    asyncio.run(_run())








def test_ws_full_turn_with_mcp_tool_call() -> None:
    app = create_app()
    client = TestClient(app)
    test_device_id = "DE:AD:BE:EF:00:99"
    memory_key = test_device_id.lower()

    async def fake_transcribe(pcm: bytes, sample_rate: int = 16000) -> str:
        return "Nhiệt độ hiện tại là bao nhiêu?"

    tts_done = threading.Event()
    tts_replies: list[str] = []

    async def fake_tts_stream(**kwargs: Any) -> None:
        tts_replies.append(str(kwargs.get("reply", "")))
        tts_done.set()

    tts_mock = AsyncMock(side_effect=fake_tts_stream)
    gemini_round = 0

    async def fake_gemini_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        nonlocal gemini_round
        assert ":generateContent" in url, f"Unexpected HTTP POST to {url}"
        gemini_round += 1
        req = httpx.Request("POST", url)
        if gemini_round == 1:
            body = {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "stm32_read_sensors",
                                        "args": {},
                                    }
                                }
                            ],
                        }
                    }
                ]
            }
        else:
            body = {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "Nhiệt độ hiện tại là 30.2 độ C, độ ẩm 61%."}
                            ],
                        }
                    }
                ]
            }
        return httpx.Response(200, request=req, json=body)

    from app.llm import memory as global_memory

    try:
        with (
            patch.dict("os.environ", {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "fake"}),
            patch("app.llm.RAG_ENABLED", False),
            patch("app.ws_server.transcribe_pcm16", side_effect=fake_transcribe),
            patch("app.ws_server.stream_reply_as_tts_sentences", tts_mock),
            patch("app.ws_server.OpusDecoder.decode_packet", return_value=b"\x01\x00" * 960),
            patch.object(httpx.AsyncClient, "post", new=fake_gemini_post),
        ):
            with client.websocket_connect(
                "/datalogger-host/v1/", headers={"Device-Id": test_device_id}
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
                ack = ws.receive_json()
                assert ack["type"] == "hello"
                session_id = ack["session_id"]

                # Handle MCP initialize
                init_req = ws.receive_json()
                assert init_req["payload"]["method"] == "initialize"
                ws.send_json(
                    {
                        "session_id": session_id,
                        "type": "mcp",
                        "payload": {
                            "jsonrpc": "2.0",
                            "id": init_req["payload"]["id"],
                            "result": {
                                "protocolVersion": "2024-11-05",
                                "serverInfo": {"name": "esp32-s3", "version": "1.0"},
                            },
                        },
                    }
                )

                # Handle MCP tools/list
                list_req = ws.receive_json()
                assert list_req["payload"]["method"] == "tools/list"
                ws.send_json(
                    {
                        "session_id": session_id,
                        "type": "mcp",
                        "payload": {
                            "jsonrpc": "2.0",
                            "id": list_req["payload"]["id"],
                            "result": {
                                "tools": [
                                    {
                                        "name": "stm32_read_sensors",
                                        "description": "Read STM32 temperature and humidity",
                                        "inputSchema": {"type": "object", "properties": {}},
                                    }
                                ],
                                "nextCursor": "",
                            },
                        },
                    }
                )

                # Trigger one manual voice turn
                ws.send_json({"type": "listen", "state": "start", "mode": "manual"})
                ws.send_bytes(b"\x00\x01\x02\x03")
                ws.send_json({"type": "listen", "state": "stop", "mode": "manual"})

                stt_msg = ws.receive_json()
                assert stt_msg["type"] == "stt"

                # Expect server to invoke tools/call over WebSocket during LLM turn!
                call_req = ws.receive_json()
                assert call_req["type"] == "mcp"
                assert call_req["payload"]["method"] == "tools/call"
                assert call_req["payload"]["params"]["name"] == "stm32_read_sensors"

                ws.send_json(
                    {
                        "session_id": session_id,
                        "type": "mcp",
                        "payload": {
                            "jsonrpc": "2.0",
                            "id": call_req["payload"]["id"],
                            "result": {
                                "content": [
                                    {"type": "text", "text": json.dumps({"temp": 30.2, "hum": 61.0})}
                                ],
                                "isError": False,
                            },
                        },
                    }
                )

                assert tts_done.wait(timeout=5.0), "Timed out waiting for TTS reply"

                # Sync via ping after TTS finishes
                ws.send_json({"type": "ping"})
                pong = ws.receive_json()
                assert pong["type"] == "pong"

        assert tts_mock.await_count == 1
        assert tts_replies and "30.2" in tts_replies[0]
    finally:
        global_memory.clear(memory_key)


def test_gemini_generation_config_and_rag_gating() -> None:
    from app.llm import _gemini_generation_config
    from eval_scripts.legacy_gate import _should_use_rag

    assert _gemini_generation_config("gemini-3-flash-preview") == {
        "thinkingConfig": {"thinkingLevel": "minimal"}
    }
    assert _gemini_generation_config("gemini-2.5-flash") == {
        "thinkingConfig": {"thinkingBudget": 0}
    }
    assert _gemini_generation_config("gemini-2.0-flash") is None

    async def _run() -> None:
        mcp_client, _ = _make_ready_mcp_client()
        # Short greeting -> skip RAG
        assert await _should_use_rag("ok", mcp_client) is False
        # Pure sensor/control query with MCP tools -> skip RAG
        with patch("app.llm.rag_store.max_lexical_score", AsyncMock(return_value=0.05)):
            assert await _should_use_rag("Tăng âm lượng lên 80", mcp_client) is False
        # Technical/manual query -> use RAG
        assert await _should_use_rag("Sơ đồ chân RS485 của Datalogger Zephyr STM32F407", mcp_client) is True
        # Device-control hint overriding accidental lexical hits (e.g. "âm lượng", "loa")
        assert await _should_use_rag("Đặt âm lượng loa lên 80 phần trăm giúp tôi.", mcp_client) is False
        # Hybrid fault/troubleshooting query -> still use RAG
        assert await _should_use_rag("Kiểm tra lỗi phần cứng STM32 hiện tại.", mcp_client) is True

    asyncio.run(_run())








def test_tts_model_and_google_fallback() -> None:
    import app.tts as tts_mod

    assert tts_mod.DEFAULT_TTS_MODEL == "gemini-2.5-flash-preview-tts"

    async def _run() -> None:
        tts_mod._edge_cooldown_until = 0.0
        edge_mock = AsyncMock(side_effect=RuntimeError("NoAudioReceived"))
        google_mock = AsyncMock(return_value=(b"\x01\x00" * 400, 24000))
        with (
            patch.dict("os.environ", {"TTS_PROVIDER": "edge"}),
            patch.object(tts_mod, "synthesize_with_edge_tts", edge_mock),
            patch.object(tts_mod, "synthesize_with_google_tts", google_mock),
        ):
            pcm1, sr1 = await tts_mod.text_to_pcm16("Câu một.")
            pcm2, sr2 = await tts_mod.text_to_pcm16("Câu hai.")

        assert sr1 == 24000 and len(pcm1) == 800
        assert sr2 == 24000 and len(pcm2) == 800
        # Circuit breaker should skip EdgeTTS on 2nd call during cooldown
        assert edge_mock.await_count == 1
        assert google_mock.await_count == 2
        tts_mod._edge_cooldown_until = 0.0

    asyncio.run(_run())








def test_esp32_ws_client_mcp_feature_flag() -> None:
    from ESP32.ws_client import ESP32WSClient

    c_default = ESP32WSClient()
    assert c_default.enable_mcp is True
    c_no_mcp = ESP32WSClient(enable_mcp=False)
    assert c_no_mcp.enable_mcp is False


def test_rag_query_embedding_lru_cache(tmp_path: Path) -> None:
    import numpy as np
    from app.rag import EMBED_DIM, RAGStore

    store = RAGStore(
        md_dir=tmp_path / "md",
        chunks_file=tmp_path / "chunks.json",
        embeddings_file=tmp_path / "emb.npy",
    )
    store._loaded = True
    store._chunks = [{"source": "doc.md", "heading": "RS485", "text": "RS485 baud 9600"}]
    vec = np.zeros((1, EMBED_DIM), dtype=np.float32)
    vec[0, 0] = 1.0
    store._embeddings = vec
    store.ensure_indexed = AsyncMock(return_value={"status": "cached"})  # type: ignore[method-assign]

    embed_mock = AsyncMock(return_value=vec)

    async def _run() -> None:
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "fake"}),
            patch("app.rag._embed_batch", embed_mock),
        ):
            res1 = await store.search("RS485 baud")
            res2 = await store.search("  rs485 baud  ")

        assert len(res1) == 1
        assert len(res2) == 1
        assert embed_mock.await_count == 1

    asyncio.run(_run())








def test_full_context_static_docs_when_rag_disabled(tmp_path: Path) -> None:
    import app.llm as llm_mod


    md_dir = tmp_path / "md_files"
    md_dir.mkdir()
    (md_dir / "manual.md").write_text("# Datalogger Zephyr\nPC10 = RS485 TX, PC11 = RS485 RX.", encoding="utf-8")

    with (
        patch.object(llm_mod, "DATASHEET_MD_DIR", md_dir),
        patch.object(llm_mod, "_STATIC_DOCS_CACHE", None),
    ):
        with (
            patch.object(llm_mod, "RAG_ENABLED", False),
            patch.object(llm_mod, "FULL_CONTEXT_DOCS_ENABLED", True),
        ):
            prompt_full = llm_mod._build_system_prompt()
            assert "PC10 = RS485 TX" in prompt_full

        with (
            patch.object(llm_mod, "RAG_ENABLED", False),
            patch.object(llm_mod, "FULL_CONTEXT_DOCS_ENABLED", False),
        ):
            assert llm_mod._build_system_prompt() == llm_mod.SYSTEM_PROMPT

        with (
            patch.object(llm_mod, "RAG_ENABLED", True),
            patch.object(llm_mod, "FULL_CONTEXT_DOCS_ENABLED", True),
        ):
            assert llm_mod._build_system_prompt() == llm_mod.SYSTEM_PROMPT


def test_gemini_fallback_on_429_and_cooldown() -> None:
    import app.llm as llm_mod

    called_models: list[str] = []

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        req = httpx.Request("POST", url)
        called_models.append(url)
        if "gemini-3-flash-preview" in url:
            return httpx.Response(
                429,
                request=req,
                json={"error": {"code": 429, "message": "PerDay quota exceeded"}},
            )
        if "gemini-3.5-flash-lite" in url:
            return httpx.Response(
                503,
                request=req,
                json={"error": {"code": 503, "status": "UNAVAILABLE"}},
            )
        return httpx.Response(
            200,
            request=req,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "Fallback OK"}],
                        }
                    }
                ]
            },
        )

    async def _run() -> None:
        llm_mod._MODEL_COOLDOWNS.clear()
        with (
            patch.dict(
                "os.environ",
                {
                    "LLM_PROVIDER": "gemini",
                    "GEMINI_API_KEY": "fake-key-123456",
                    "GEMINI_FALLBACK_MODELS": "gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite-preview",
                },
            ),
            patch.object(httpx.AsyncClient, "post", new=fake_post),
        ):
            r1 = await llm_mod.ask_llm("Xin chào", use_rag=False)
            r2 = await llm_mod.ask_llm("Xin chào lần hai", use_rag=False)

        assert r1 == "Fallback OK"
        assert r2 == "Fallback OK"
        # First call hits 3-flash (429) -> 3.5-flash-lite (503) -> 3.1-flash-lite (200);
        # second call skips both cooled-down models
        assert len(called_models) == 4
        assert "gemini-3-flash-preview" in called_models[0]
        assert "gemini-3.5-flash-lite" in called_models[1]
        assert "gemini-3.1-flash-lite-preview" in called_models[2]
        assert "gemini-3.1-flash-lite-preview" in called_models[3]
        llm_mod._MODEL_COOLDOWNS.clear()

    asyncio.run(_run())








def test_piper_offline_tts_produces_24k_pcm() -> None:
    import app.tts as tts_mod

    if not tts_mod.DEFAULT_PIPER_MODEL_PATH.exists():
        return

    async def _run() -> None:
        with patch.dict("os.environ", {"TTS_PROVIDER": "piper"}):
            pcm, sr = await tts_mod.text_to_pcm16("Nhiệt độ hiện tại là 28.4 độ C.")
        assert sr == 24000
        assert len(pcm) > 8000
        assert len(pcm) % 2 == 0

    asyncio.run(_run())


def test_tts_gain_boosts_rms_without_clipping() -> None:
    import numpy as np
    import app.tts as tts_mod

    with patch.dict("os.environ", {"TTS_GAIN": "2.2"}):
        assert tts_mod._get_tts_gain() == 2.2
    with patch.dict("os.environ", {"TTS_GAIN": "bad"}):
        assert tts_mod._get_tts_gain() == tts_mod.DEFAULT_TTS_GAIN

    t = np.linspace(0, 1, 2400, endpoint=False)
    tone = (np.sin(2 * np.pi * 440 * t) * 5000).astype(np.int16).tobytes()
    assert tts_mod._apply_pcm16_gain(tone, 1.0) == tone

    boosted = tts_mod._apply_pcm16_gain(tone, 1.8)
    orig_arr = np.frombuffer(tone, dtype=np.int16).astype(np.float32)
    boost_arr = np.frombuffer(boosted, dtype=np.int16).astype(np.float32)
    assert np.sqrt(np.mean(boost_arr ** 2)) > np.sqrt(np.mean(orig_arr ** 2)) * 1.4
    assert np.max(np.abs(boost_arr)) <= 32767.0


def test_gemini_timeout_fallback_and_header_auth() -> None:
    import app.llm as llm_mod

    captured: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = []

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        headers: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        captured.append((url, headers, params))
        req = httpx.Request("POST", url)
        if "gemini-3-flash-preview" in url:
            raise httpx.ReadTimeout("")
        return httpx.Response(
            200,
            request=req,
            json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Timeout recovered"}]}}]},
        )

    async def _run() -> None:
        llm_mod._MODEL_COOLDOWNS.clear()
        with (
            patch.dict(
                "os.environ",
                {
                    "LLM_PROVIDER": "gemini",
                    "GEMINI_API_KEY": "secret-header-key-999",
                    "GEMINI_FALLBACK_MODELS": "gemini-3-flash-preview,gemini-3.1-flash-lite-preview",
                },
            ),
            patch.object(httpx.AsyncClient, "post", new=fake_post),
        ):
            out = await llm_mod.ask_llm("Xin chào", use_rag=False)

        assert out == "Timeout recovered"
        assert len(captured) == 2
        for _, hdrs, prms in captured:
            assert prms is None
            assert hdrs is not None and hdrs.get("x-goog-api-key") == "secret-header-key-999"
        llm_mod._MODEL_COOLDOWNS.clear()

    asyncio.run(_run())


def test_stt_prompt_and_network_retry() -> None:
    import app.stt as stt_mod

    attempts = 0
    captured_data: list[dict[str, Any]] = []

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        data: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if data:
            captured_data.append(data)
        if attempts == 1:
            raise httpx.ConnectError("DNS glitch")
        req = httpx.Request("POST", url)
        return httpx.Response(
            200,
            request=req,
            json={"text": "Tăng âm lượng ESP32", "segments": [{"no_speech_prob": 0.05}]},
        )

    async def _run() -> None:
        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            text = await stt_mod._upload_wav_to_groq("s.wav", b"RIFF0000", "groq-secret")
        assert text == "Tăng âm lượng ESP32"
        assert attempts == 2
        assert "STM32" in captured_data[0]["prompt"]

    asyncio.run(_run())


def test_execute_mcp_tool_guardrails_and_string_coercion() -> None:
    import app.llm as llm_mod

    called_tools: list[tuple[str, dict[str, Any]]] = []

    async def fake_send(envelope: dict[str, Any]) -> None:
        payload = envelope["payload"]
        if payload["method"] == "tools/call":
            params = payload["params"]
            called_tools.append((params["name"], params.get("arguments", {})))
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

    client = DeviceMCPClient(session_id="guardrail-sess", send_json=fake_send)
    client._register_tool(
        {
            "name": "stm32_config_channel",
            "description": "Configure channel",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "channel_id": {"type": "integer"},
                    "sample_interval_ms": {"type": "integer"},
                    "apply_mode": {"type": "string"},
                    "scale_a": {"type": "string"},
                    "alarm_high": {"type": "string"},
                },
                "required": ["channel_id"],
            },
        }
    )
    client._register_tool(
        {
            "name": "stm32_set_pin",
            "description": "Change PIN",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "current_pin": {"type": "string"},
                    "new_pin": {"type": "string"},
                },
            },
        }
    )
    client._register_tool(
        {
            "name": "stm32_control_datalogger",
            "description": "Control datalogger",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "param_int": {"type": "integer"},
                    "param_float": {"type": "string"},
                },
            },
        }
    )

    async def _run() -> None:
        # CH18 blocked
        res = await llm_mod._execute_mcp_tool(client, "stm32_config_channel", {"channel_id": 18})
        assert "error" in res and "CH18" in res["error"]

        # sample_interval_ms < 50 blocked
        res = await llm_mod._execute_mcp_tool(
            client, "stm32_config_channel", {"channel_id": 1, "sample_interval_ms": 10}
        )
        assert "error" in res

        # invalid new_pin blocked
        res = await llm_mod._execute_mcp_tool(
            client, "stm32_set_pin", {"current_pin": "0000", "new_pin": "12a"}
        )
        assert "error" in res

        # disable_channel 18 blocked
        res = await llm_mod._execute_mcp_tool(
            client, "stm32_control_datalogger", {"action": "disable_channel", "param_int": 18}
        )
        assert "error" in res and "CH18" in res["error"]

        # set_output CH11 blocked
        res = await llm_mod._execute_mcp_tool(
            client, "stm32_control_datalogger", {"action": "set_output", "param_int": 11}
        )
        assert "error" in res

        assert len(called_tools) == 0

        # Valid call coerces numeric scale_a & alarm_high to strings per schema
        ok_res = await llm_mod._execute_mcp_tool(
            client,
            "stm32_config_channel",
            {"channel_id": 1, "scale_a": 100.0, "alarm_high": 50, "apply_mode": "proposal"},
        )
        assert "result" in ok_res
        assert called_tools[-1] == (
            "stm32_config_channel",
            {"channel_id": 1, "scale_a": "100.0", "alarm_high": "50", "apply_mode": "proposal"},
        )

    asyncio.run(_run())


def test_ask_llm_proposal_result_injection_and_prompt_sanitization() -> None:
    import app.llm as llm_mod

    llm_mod.invalidate_static_docs_cache()
    with patch.object(llm_mod, "RAG_ENABLED", False), patch.object(llm_mod, "FULL_CONTEXT_DOCS_ENABLED", True):
        prompt_text = llm_mod._build_system_prompt()
    assert "0xC0C1" not in prompt_text
    assert "stm32_config_channel" in prompt_text
    assert "NHẮC LẠI QUY TẮC BẮT BUỘC" in prompt_text

    async def _run() -> None:
        mcp_client, _ = _make_ready_mcp_client()
        mcp_client.last_proposal_result = {
            "channel_id": 1,
            "sequence_id": 20,
            "accepted": True,
            "status_code": 0,
            "message": "ACCEPTED",
        }
        mcp_client.has_unseen_proposal_result = True

        captured: list[str] = []

        async def fake_call_gemini(
            message: str,
            api_key: str,
            history: list[dict[str, str]] | None = None,
            model: str | None = None,
            mcp_client: DeviceMCPClient | None = None,
        ) -> str:
            captured.append(message)
            return "Đã nhận xác nhận từ STM32."

        with (
            patch.dict("os.environ", {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "fake"}),
            patch("app.llm.RAG_ENABLED", False),
            patch("app.llm.call_gemini", side_effect=fake_call_gemini),
        ):
            out = await ask_llm("Kiểm tra giúp tôi", use_rag=False, mcp_client=mcp_client)

        assert out == "Đã nhận xác nhận từ STM32."
        assert len(captured) == 1
        assert "0x93" in captured[0] and "ACCEPTED" in captured[0]
        assert mcp_client.has_unseen_proposal_result is False

    asyncio.run(_run())


def test_esp32_mcp_simulator_channel_config_and_pin() -> None:
    from ESP32.mcp_simulator import ESP32MCPSimulator

    sim = ESP32MCPSimulator(log=lambda _: None)

    prop_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "stm32_config_channel",
                "arguments": {"channel_id": 6, "sample_interval_ms": 2000, "scale_a": "100.0"},
            },
        }
    )
    assert prop_resp is not None
    prop_data = json.loads(prop_resp["result"]["content"][0]["text"])
    assert prop_data["success"] is True
    assert prop_data["applied"] is False
    assert prop_data["pending_confirmation"] is True

    assert sim.resolve_pending_proposal(False)["stm32_proposal_result"]["status_code"] == 0x15
    direct_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "stm32_config_channel",
                "arguments": {"channel_id": 6, "apply_mode": "direct", "sample_interval_ms": 2000},
            },
        }
    )
    assert direct_resp is not None
    direct_data = json.loads(direct_resp["result"]["content"][0]["text"])
    assert direct_data["applied"] is True and direct_data["pending_confirmation"] is False

    get_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "stm32_get_channel_config", "arguments": {"channel_id": 6}},
        }
    )
    assert get_resp is not None
    get_data = json.loads(get_resp["result"]["content"][0]["text"])
    assert get_data["sample_interval_ms"] == 2000

    out_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {
                "name": "stm32_control_datalogger",
                "arguments": {"action": "set_output", "param_int": 12, "param_str": "on"},
            },
        }
    )
    assert out_resp is not None
    out_data = json.loads(out_resp["result"]["content"][0]["text"])
    assert out_data["success"] and sim.state["outputs"][12] is True

    pin_resp = sim.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {
                "name": "stm32_set_pin",
                "arguments": {"current_pin": "0000", "new_pin": "1234"},
            },
        }
    )
    assert pin_resp is not None and sim.state["pin"] == "1234"









