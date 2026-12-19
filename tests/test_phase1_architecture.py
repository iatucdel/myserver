"""Phase 1 integration checks. All vectors, HTTP responses and devices are local fakes."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest

from app import llm, rag, turn
from app.dialogue import SessionContext, requests_direct
from app.mcp_client import DeviceMCPClient, MCPCallError


def test_manual_scope_and_adjacent_tables():
    source = "AI_CHANNEL_CONFIG_GUIDE.md"
    text = ("## 4. Pins\n| CH | Pin |\n\n|---|---|\n\n| 1 | PB1 |\n\n"
            "| Name | Code |\n\n|---|---|\n\n| X | Y |\n"
            "## 8. Biểu diễn cấu hình thành frame\nsecret-frame\n## 10. Limits\nkeep")
    prepared = rag.prepare_manual(text, source)
    assert "secret-frame" not in prepared and "keep" in prepared
    parts = rag.chunk_markdown(text, source)
    assert parts[0]["table_id"] != parts[1]["table_id"]
    assert "PB1" in parts[0]["text"] and "Y" in parts[1]["text"]
    assert "secret-frame" not in str(parts)


@pytest.mark.parametrize("prior,question,expected", [
    ("Mã lỗi 0x1001 là gì?", "Khắc phục thế nào?", "0X1001"),
    ("Giao thức Modbus RTU", "Tốc độ của nó?", "MODBUS RTU"),
    ("Cảm biến LM35", "Công thức tính nhiệt độ?", "LM35"),
    ("So sánh CH4 và CH5", "Nó nối chân nào?", "Nó nối chân nào?"),
])
def test_references(prior, question, expected):
    history = [{"role": "user", "content": prior}]
    assert rag.contextual_query(question, history).endswith(expected)
    assert rag.contextual_query(question, []) == question


def test_ambiguous_control_never_calls_provider(monkeypatch):
    generate = AsyncMock()
    monkeypatch.setattr(llm, "_answer", generate)
    history = [{"role": "user", "content": "So sánh kênh 1 và 4"}]
    answer = asyncio.run(llm.ask_llm("Đặt chu kỳ của nó thành 2 giây", history))
    assert "kênh nào" in answer
    generate.assert_not_awaited()
    assert SessionContext.from_history(history).targets == ("CH1", "CH4")


def test_direct_requires_command():
    assert requests_direct("Áp dụng ngay cấu hình CH1 dùng LM35")
    assert not requests_direct("Không cấu hình trực tiếp CH4")
    assert not requests_direct("Có thể ghi trực tiếp được không?")
    assert not requests_direct("Giải thích lệnh ghi trực tiếp")


def test_double_cr_is_normalized_before_parsing(tmp_path):
    path = tmp_path / "export.md"
    path.write_bytes(b"Title\r\r\n\r\r\n| CH | Pin |\r\r\n|---|---|\r\r\n| 1 | PA1 |")
    text = rag.read_manual(path)
    assert text.startswith("Title\n\n| CH | Pin |\n|---")
    assert "table_id" in rag.chunk_markdown(text, path.name)[1]


def test_vector_restart_model_change_and_bypass(tmp_path, monkeypatch):
    (tmp_path / "notes.md").write_text("# Input\nPB1", encoding="utf8")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("RAG_DISK_CACHE", "true")
    mock = AsyncMock(return_value=np.eye(1, rag.EMBED_DIM, dtype=np.float32))
    monkeypatch.setattr(rag, "_embed_batch", mock)

    def search(expected):
        store = rag.RAGStore(tmp_path, tmp_path / "index.json", tmp_path / "emb.npy")
        with turn.request_scope() as scoped:
            assert asyncio.run(store.search("private channel PB1"))
        assert scoped.metrics["query_cache"] == expected
        assert b"private channel" not in store.query_file.read_bytes()

    search("miss")
    search("disk")
    assert mock.await_count == 2
    monkeypatch.setenv("GEMINI_EMBED_MODEL", "changed")
    search("miss")
    assert mock.await_count == 4
    monkeypatch.setenv("RAG_DISK_CACHE", "false")
    search("miss")
    assert mock.await_count == 5


def test_fallback_does_not_repeat_writes(monkeypatch):
    device = DeviceMCPClient("sim", AsyncMock())
    device.call_tool = AsyncMock(return_value='{"ok":true}')
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(llm, "_get_gemini_api_keys", lambda: ["fake"])
    monkeypatch.setattr(llm, "_get_gemini_model_chain", lambda: ["first", "second"])
    monkeypatch.setattr(llm, "_MODEL_COOLDOWNS", {})

    async def generate(*args, model, **kwargs):
        await llm._execute_mcp_tool(device, "self.board.set_volume", {"volume": 31})
        if model == "first":
            raise llm._GeminiRetryableError("transient", cooldown_s=1)
        return "ok"

    monkeypatch.setattr(llm, "call_gemini", generate)

    async def run():
        for _ in range(2):
            assert await llm.ask_llm("Âm lượng 31", use_rag=False, mcp_client=device) == "ok"
        assert device.call_tool.await_count == 2
    asyncio.run(run())


def test_proposal_identity_and_direct_guard():
    device = DeviceMCPClient("sim", AsyncMock())
    device._call_tool = AsyncMock(return_value=json.dumps({"sequence_id": 50, "pending_confirmation": True}))

    async def run():
        with turn.request_scope():
            blocked = await llm._execute_mcp_tool(device, "stm32_config_channel",
                                                   {"channel_id": 1, "apply_mode": "direct"})
            assert "error" in blocked
        await device.call_tool("stm32_config_channel", {"channel_id": 1})
        assert device.proposal_pending
        with pytest.raises(MCPCallError):
            await device.call_tool("stm32_config_channel", {"channel_id": 2})
        for channel, seq in [(1, 49), (2, 50), (1, 50)]:
            await device.handle_incoming({"stm32_proposal_result": {
                "channel_id": channel, "sequence_id": seq, "accepted": False}})
            assert device.proposal_pending == ((channel, seq) != (1, 50))
        assert device.has_unseen_proposal_result
        device._call_tool.assert_awaited_once()
    asyncio.run(run())


def test_usage_accumulates_per_turn():
    api = AsyncMock()
    api.post.side_effect = [
        httpx.Response(429),
        httpx.Response(200, json={"usageMetadata": {"promptTokenCount": 10, "totalTokenCount": 13}}),
        httpx.Response(200, json={"usage": {"prompt_tokens": 2, "total_tokens": 4}}),
    ]
    with turn.request_scope() as scope:
        for _ in range(3):
            asyncio.run(turn.post(api, "local", kind="llm", model="test"))
    assert scope.metrics["input_tokens"] == 12 and scope.metrics["total_tokens"] == 17
    assert [a["status"] for a in scope.metrics["api_calls"]] == [429, 200, 200]
    assert turn.current.get() is None
