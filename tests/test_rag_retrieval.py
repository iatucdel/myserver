import asyncio
from unittest.mock import AsyncMock

import numpy as np
import pytest

from app import llm, rag
from eval_scripts.eval_group3_rag import TECHNICAL_QUESTIONS, check_facts


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    return rag.RAGStore(chunks_file=tmp_path / "chunks.json", embeddings_file=tmp_path / "vectors.npy")


def test_row_boundaries():
    header = "| Code | Note |\n|---|---|"
    rows = ["| A | " + "x" * 80 + " |", "| B | two |"]
    chunks = rag.chunk_markdown("# Test\n" + header + "\n" + "\n".join(rows) + "\nNote", "x", 40)
    assert [c["text"] for c in chunks] == [header + "\n" + row for row in rows] + ["Note"]
    assert chunks[0]["table_id"] == chunks[1]["table_id"]


def test_channel_and_section_note(store):
    hits = asyncio.run(store.search(TECHNICAL_QUESTIONS[2]["question"], top_k=1))
    assert all(key in hits[0]["text"] for key in ("PB1", "ACS712-5B", 'scale_a="1.0"', 'offset_b="0.0"'))
    assert not store.chunks_file.exists()


def test_listing_expands_once(store):
    hits = asyncio.run(store.search("Liệt kê tất cả các kênh phần cứng"))
    ctx = store.format_context(hits)
    assert ctx.count("| CH | Chân |") == 1
    assert all(f"| {n} |" in hits[0]["text"] for n in range(1, 19))
    assert len(store.format_context(hits, 300)) <= 300


def test_formula_and_limit(store):
    hits = asyncio.run(store.search(TECHNICAL_QUESTIONS[14]["question"]))
    ctx = store.format_context(hits)
    assert "chưa đếm xung" in ctx and "(X2 − X1) / (V2 − V1)" in ctx


def test_history():
    history = [{"role": "user", "content": "Kênh 4 dùng cảm biến gì?"}]
    assert "CH4" in rag.contextual_query("Nó nối chân nào?", history)
    assert "CH5" in rag.contextual_query("Còn kênh 5?", history)
    assert rag.contextual_query("Đặt âm lượng 80", history) == "Đặt âm lượng 80"
    assert rag.contextual_query("Nó nối chân nào?", []) == "Nó nối chân nào?"
    from eval_scripts.legacy_gate import _should_use_rag
    assert asyncio.run(_should_use_rag("PB1?", None))


def test_dense_reindex_and_cache(store, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    store.chunks_file.write_text('{"chunks":[]}', encoding="utf-8")
    np.save(store.embeddings_file, np.empty((0, rag.EMBED_DIM)))

    async def embed(texts, **kwargs):
        matrix = np.zeros((len(texts), rag.EMBED_DIM), dtype=np.float32)
        matrix[:, 0] = 1
        return matrix

    mock = AsyncMock(side_effect=embed)
    monkeypatch.setattr(rag, "_embed_batch", mock)
    hits = asyncio.run(store.search("Kênh 4 dùng cảm biến gì?"))
    assert "ACS712" in hits[0]["text"]
    assert mock.await_count == 2
    fresh = rag.RAGStore(store.md_dir, store.chunks_file, store.embeddings_file)
    assert asyncio.run(fresh.ensure_indexed())["status"] == "cached"
    assert mock.await_count == 2


def test_grading():
    t03 = TECHNICAL_QUESTIONS[2]["fact_groups"]
    assert check_facts("ACS712 PB1 op-amp", t03)[0] == 1
    assert check_facts("ACS712 Volt thô scale_a=1.0 offset_b=0.0", t03)[0] == 3
    t15 = TECHNICAL_QUESTIONS[14]["fact_groups"]
    for formula in ("(X2 trừ X1) chia cho (V2 trừ V1)", "(X2 − X1) / (V2 − V1)"):
        assert check_facts("Chưa đếm xung. " + formula, t15)[0] == 2
    assert check_facts("Chưa đếm xung. X2 - X1", t15)[0] == 1


def test_external_sensor_wiring(store):
    _, ctx = asyncio.run(store.retrieve(TECHNICAL_QUESTIONS[0]["question"]))
    assert "PA4" in ctx and "P11" in ctx


def test_chat_retrieves_with_history_but_preserves_question(monkeypatch):
    history = [{"role": "user", "content": "Kênh 4 dùng cảm biến gì?"}]
    retrieve = AsyncMock(return_value=([], "CH4 PB1"))
    async def generate(message, keys, **kwargs):
        assert message == "Nó nối chân nào?"
        assert kwargs["history"] == history
        retrieve.assert_not_awaited()
        result = await llm._dispatch(None, llm.SEARCH, {"query": "CH4 nối chân nào?"})
        assert "CH4 PB1" in result["context"]
        return "PB1"
    monkeypatch.setattr(llm, "RAG_ENABLED", True)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(llm.rag_store, "retrieve", retrieve)
    monkeypatch.setattr(llm, "_call_gemini_with_fallback", generate)
    assert asyncio.run(llm.ask_llm("Nó nối chân nào?", history)) == "PB1"
    retrieve.assert_awaited_once_with("CH4 nối chân nào?")
