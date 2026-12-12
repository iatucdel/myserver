import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app.doc_converter as doc_converter
import app.llm as llm_mod
import app.tts as tts_mod
from app.main import create_app


def test_dashboard_static_health_and_overview_without_key_leak() -> None:
    app = create_app()
    with TestClient(app) as client:
        r_html = client.get("/")
        assert r_html.status_code == 200
        assert "Datalogger Hub" in r_html.text

        r_css = client.get("/static/styles.css")
        assert r_css.status_code == 200

        r_js = client.get("/static/app.js")
        assert r_js.status_code == 200

        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_ov = client.get("/api/overview")
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert "ws_url" in ov and "ota_url" in ov
        assert isinstance(ov["llm"]["model_chain"], list)
        assert isinstance(ov["llm"]["api_key_count"], int)
        # Ensure raw secrets are never serialized in overview
        serialized = json.dumps(ov)
        gemini_key = __import__("os").getenv("GEMINI_API_KEY", "").strip()
        if len(gemini_key) > 8:
            assert gemini_key not in serialized


def test_dashboard_tracks_live_ws_device_and_executes_mcp_call() -> None:
    app = create_app()
    with TestClient(app) as client:
        with client.websocket_connect(
            "/datalogger-host/v1/", headers={"Device-Id": "AA:11:22:33:44:55"}
        ) as ws:
            ws.send_json(
                {
                    "type": "hello",
                    "version": 3,
                    "features": {"mcp": True},
                    "audio_params": {
                        "format": "opus",
                        "sample_rate": 16000,
                        "channels": 1,
                        "frame_duration": 60,
                    },
                }
            )
            ack = ws.receive_json()
            sid = ack["session_id"]

            # Respond to MCP initialize + tools/list
            init_req = ws.receive_json()
            assert init_req["payload"]["method"] == "initialize"
            ws.send_json(
                {
                    "session_id": sid,
                    "type": "mcp",
                    "payload": {
                        "jsonrpc": "2.0",
                        "id": init_req["payload"]["id"],
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "serverInfo": {"name": "esp32-test", "version": "1.0"},
                        },
                    },
                }
            )

            list_req = ws.receive_json()
            assert list_req["payload"]["method"] == "tools/list"
            ws.send_json(
                {
                    "session_id": sid,
                    "type": "mcp",
                    "payload": {
                        "jsonrpc": "2.0",
                        "id": list_req["payload"]["id"],
                        "result": {
                            "tools": [
                                {
                                    "name": "stm32_read_sensors",
                                    "description": "Read STM32 sensors",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ],
                            "nextCursor": "",
                        },
                    },
                }
            )

            # Poll GET /api/devices until discovery finishes
            devs = client.get("/api/devices").json()["devices"]
            assert len(devs) == 1
            assert devs[0]["session_id"] == sid
            assert devs[0]["device_id"] == "aa:11:22:33:44:55"
            assert devs[0]["tool_count"] == 1

            # Trigger POST /api/devices/{sid}/mcp/call from a worker thread while WS answers it
            import threading

            api_result: dict[str, object] = {}

            def _call_api() -> None:
                resp = client.post(
                    f"/api/devices/{sid}/mcp/call",
                    json={"tool_name": "stm32_read_sensors", "arguments": {}},
                )
                api_result["status"] = resp.status_code
                api_result["body"] = resp.json()

            t = threading.Thread(target=_call_api)
            t.start()

            call_req = ws.receive_json()
            assert call_req["type"] == "mcp"
            assert call_req["payload"]["method"] == "tools/call"
            ws.send_json(
                {
                    "session_id": sid,
                    "type": "mcp",
                    "payload": {
                        "jsonrpc": "2.0",
                        "id": call_req["payload"]["id"],
                        "result": {
                            "content": [
                                {"type": "text", "text": json.dumps({"temperature_c": 29.1, "humidity_pct": 63.0})}
                            ],
                            "isError": False,
                        },
                    },
                }
            )
            t.join(timeout=5.0)
            assert api_result["status"] == 200
            body = api_result["body"]
            assert body["ok"] is True  # type: ignore[index]
            assert body["parsed"]["temperature_c"] == 29.1  # type: ignore[index]

        # After WS closes, device list must be empty again
        devs_after = client.get("/api/devices").json()["devices"]
        assert devs_after == []


def test_dashboard_settings_chat_history_events_and_upload(tmp_path: Path) -> None:
    app = create_app()
    orig_tts_provider = tts_mod.os.environ.get("TTS_PROVIDER")
    orig_tts_gain = tts_mod.os.environ.get("TTS_GAIN")
    orig_piper_scale = tts_mod.os.environ.get("PIPER_LENGTH_SCALE")
    orig_rag = llm_mod.RAG_ENABLED
    orig_full = llm_mod.FULL_CONTEXT_DOCS_ENABLED
    test_chat_key = "web-phase4-test"

    try:
        with TestClient(app) as client:
            # 1. Settings patch & reset cooldowns
            r_patch = client.patch(
                "/api/settings",
                json={
                    "tts_provider": "google",
                    "tts_gain": 2.1,
                    "piper_length_scale": 0.95,
                    "rag_enabled": True,
                    "full_context_docs_enabled": False,
                },
            )
            assert r_patch.status_code == 200
            s_data = r_patch.json()
            assert s_data["tts"]["provider"] == "google"
            assert s_data["tts"]["gain"] == 2.1
            assert s_data["tts"]["piper_length_scale"] == 0.95
            assert s_data["llm"]["rag_enabled"] is True
            assert s_data["llm"]["full_context_docs_enabled"] is False

            llm_mod._MODEL_COOLDOWNS[("abc123", "gemini-3-flash-preview")] = 9999999999.0
            r_reset = client.post("/api/llm/reset-cooldowns")
            assert r_reset.status_code == 200
            assert r_reset.json()["cleared"] >= 1

            # 2. Web chat + history endpoints (mock ask_llm so no network call is made)
            with patch("app.llm.ask_llm", AsyncMock(return_value="Phản hồi thử nghiệm")):
                r_chat = client.post(
                    "/api/chat",
                    json={"session_id": test_chat_key, "message": "Xin chào"},
                )
            assert r_chat.status_code == 200
            assert r_chat.json()["reply"] == "Phản hồi thử nghiệm"

            r_hist_list = client.get("/api/history")
            assert any(s["session_id"] == test_chat_key for s in r_hist_list.json()["sessions"])

            r_hist = client.get(f"/api/history/{test_chat_key}")
            assert len(r_hist.json()["messages"]) == 2

            r_del = client.delete(f"/api/history/{test_chat_key}")
            assert r_del.status_code == 200 and r_del.json()["cleared"] is True

            # 3. Events ring buffer
            r_ev = client.get("/api/events/recent?limit=20")
            assert r_ev.status_code == 200
            assert len(r_ev.json()["events"]) >= 1

            # 4. Markdown file upload into tmp_path
            with patch.object(doc_converter, "DATASHEET_MD_DIR", tmp_path):
                r_up = client.post(
                    "/api/docs/upload",
                    files={"file": ("sensor_note.md", b"# Test Doc\nRS485 A=43, B=44", "text/markdown")},
                    data={"auto_convert": "true", "overwrite": "true"},
                )
            assert r_up.status_code == 200
            assert r_up.json()["status"] == "uploaded_md"
            assert (tmp_path / "sensor_note.md").exists()
    finally:
        llm_mod.memory.clear(test_chat_key)
        llm_mod.set_runtime_doc_mode(rag_enabled=orig_rag, full_context_docs=orig_full)
        llm_mod._MODEL_COOLDOWNS.clear()
        for key, val in (
            ("TTS_PROVIDER", orig_tts_provider),
            ("TTS_GAIN", orig_tts_gain),
            ("PIPER_LENGTH_SCALE", orig_piper_scale),
        ):
            if val is None:
                tts_mod.os.environ.pop(key, None)
            else:
                tts_mod.os.environ[key] = val
