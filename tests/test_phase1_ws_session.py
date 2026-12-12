import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.llm import ConversationMemory
from app.main import create_app
from app.ws_server import TurnController, normalize_device_id


def test_normalize_device_id() -> None:
    assert normalize_device_id("AA:BB:CC:DD:EE:FF") == "aa:bb:cc:dd:ee:ff"
    assert normalize_device_id("  11:22:33:44:55:66  ") == "11:22:33:44:55:66"
    assert normalize_device_id("unknown") is None
    assert normalize_device_id("  UNKNOWN ") is None
    assert normalize_device_id("") is None
    assert normalize_device_id(None) is None


def test_turn_controller_monotonic_and_cancel_events() -> None:
    ctrl = TurnController()
    assert ctrl.current_turn_id == 0

    t1 = ctrl.bump()
    assert t1 == 1
    ev1 = ctrl.get_cancel_event(t1)
    assert not ev1.is_set()
    assert ctrl.is_current(t1)

    t2 = ctrl.bump()
    assert t2 == 2
    assert ev1.is_set()
    assert not ctrl.is_current(t1)
    assert ctrl.is_current(t2)

    # Requesting a cancel event for an already-stale turn returns a pre-set event
    stale_ev = ctrl.get_cancel_event(t1)
    assert stale_ev.is_set()

    ctrl.cleanup(t2)
    assert ctrl.is_current(t2)


def test_conversation_memory_concurrent_writes(tmp_path: Path) -> None:
    history_file = tmp_path / "history.json"
    mem = ConversationMemory(max_messages=40, file_path=history_file)

    def _worker(idx: int) -> None:
        mem.append_turn(f"dev-{idx % 4}", f"user-{idx}", f"assistant-{idx}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_worker, range(32)))

    reloaded = ConversationMemory(max_messages=40, file_path=history_file)
    total_msgs = sum(len(reloaded.get_history(f"dev-{i}")) for i in range(4))
    assert total_msgs == 64  # 32 turns * 2 messages


def test_ws_invalid_json_and_ping_keeps_connection_alive() -> None:
    app = create_app()
    client = TestClient(app)

    with client.websocket_connect(
        "/datalogger-host/v1/", headers={"Device-Id": "AA:BB:CC:DD:EE:FF"}
    ) as ws:
        # 1. Invalid JSON must NOT drop the WebSocket
        ws.send_text("{invalid json")
        err1 = ws.receive_json()
        assert err1["type"] == "error"
        assert "Invalid JSON" in err1["message"]

        # 2. Non-object JSON must NOT drop the WebSocket
        ws.send_text("[1, 2, 3]")
        err2 = ws.receive_json()
        assert err2["type"] == "error"

        # 3. Connection is still alive and responds to app-level ping
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert isinstance(pong["timestamp"], int)
        assert pong["session_id"] == err1["session_id"]


def test_ws_barge_in_during_llm_discards_stale_tts() -> None:
    app = create_app()
    client = TestClient(app)

    llm_started = asyncio.Event()
    release_llm = asyncio.Event()
    recorded_keys: list[str] = []

    async def fake_transcribe(pcm: bytes, sample_rate: int = 16000) -> str:
        return "đọc cảm biến"

    async def fake_chat_with_memory(key: str, text: str) -> tuple[str, int]:
        recorded_keys.append(key)
        llm_started.set()
        await asyncio.sleep(0.15)
        release_llm.set()
        return "Nhiệt độ là 29 độ", 2

    tts_mock = AsyncMock()

    with (
        patch("app.ws_server.transcribe_pcm16", side_effect=fake_transcribe),
        patch("app.ws_server.chat_with_memory", side_effect=fake_chat_with_memory),
        patch("app.ws_server.stream_reply_as_tts_sentences", tts_mock),
        patch("app.ws_server.OpusDecoder.decode_packet", return_value=b"\x01\x00" * 960),
    ):
        with client.websocket_connect(
            "/datalogger-host/v1/", headers={"Device-Id": "AA:BB:CC:DD:EE:FF"}
        ) as ws:
            ws.send_json({"type": "listen", "state": "start", "mode": "manual"})
            ws.send_bytes(b"\x00\x01\x02\x03")
            ws.send_json({"type": "listen", "state": "stop", "mode": "manual"})

            # Receive STT result, then immediately abort while LLM is still sleeping
            stt_msg = ws.receive_json()
            assert stt_msg["type"] == "stt"
            assert stt_msg["text"] == "đọc cảm biến"

            ws.send_json({"type": "abort"})

            # Ping after LLM finishes to ensure worker completed its loop
            ws.send_json({"type": "ping"})
            pong = ws.receive_json()
            assert pong["type"] == "pong"

    assert recorded_keys == ["aa:bb:cc:dd:ee:ff"]
    tts_mock.assert_not_called()


def test_ws_text_chat_and_config_toggle() -> None:
    app = create_app()
    client = TestClient(app)
    recorded_calls: list[tuple[str, str]] = []

    async def fake_chat_with_memory(key: str, text: str) -> tuple[str, int]:
        recorded_calls.append((key, text))
        return "Không có lỗi STM32", 2

    with patch("app.ws_server.chat_with_memory", side_effect=fake_chat_with_memory):
        with client.websocket_connect(
            "/datalogger-host/v1/", headers={"Device-Id": "AA:BB:CC:DD:EE:FF"}
        ) as ws:
            ws.send_json({"type": "config", "tts_enabled": False})
            ws.send_json(
                {
                    "type": "text",
                    "text": "Kiểm tra lỗi STM32",
                    "tts_enabled": False,
                }
            )

            msg_start = ws.receive_json()
            msg_sentence = ws.receive_json()
            msg_stop = ws.receive_json()

            assert msg_start["type"] == "tts"
            assert msg_start["state"] == "start"
            assert msg_sentence["type"] == "tts"
            assert msg_sentence["state"] == "sentence_start"
            assert msg_sentence["text"] == "Không có lỗi STM32"
            assert msg_stop["type"] == "tts"
            assert msg_stop["state"] == "stop"

    assert recorded_calls == [("aa:bb:cc:dd:ee:ff", "Kiểm tra lỗi STM32")]
