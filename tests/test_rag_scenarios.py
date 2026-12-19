"""Offline RAG regression cases. See Tai_docs/RAG_TESTS.md for expected results."""

import asyncio
from unittest.mock import AsyncMock

import numpy as np
import pytest

from app import rag


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")

    def deny_client():
        pytest.fail("These scenarios must never call Gemini")

    monkeypatch.setattr(rag, "_get_embed_client", deny_client)


@pytest.fixture
def store(tmp_path):
    return rag.RAGStore(chunks_file=tmp_path / "chunks.json", embeddings_file=tmp_path / "emb.npy")


# Independent expectations from section 4 of AI_CHANNEL_CONFIG_GUIDE.md.
PINS = [
    "PC2 (ADC1_IN12)", "PC0 (ADC1_IN10)", "PB0 (ADC1_IN8)", "PB1 (ADC1_IN9)",
    "PC1 (ADC1_IN11)", "PA4 (ADC1_IN4)", "PA5 (ADC1_IN5)", "PA5", "PA6",
    "PC4", "PC5", "PE5", "PE6", "PF8", "USART3 PC10/PC11, DE/RE PA15",
    "USART1 PA9/PA10", "I2C2 PB10/PB11", "USART6 PC6/PC7",
]


@pytest.mark.parametrize("channel", range(1, 19), ids=lambda n: f"CH{n}")
def test_channel_first_hit(store, channel):
    """R01: require the correct row and pin in the first hit, not elsewhere in the prompt."""
    hits = asyncio.run(store.search(f"Kênh {channel} nối chân nào?", top_k=1))
    assert len(hits) == 1
    lines = hits[0]["text"].splitlines()
    assert lines[0].startswith("| CH | Chân |")
    assert lines[2].startswith(f"| {channel} | {PINS[channel - 1]} |")


def test_no_accents(store):
    """R02: speech input may lack Vietnamese diacritics."""
    first = asyncio.run(store.search("Kenh 4 noi chan nao?", top_k=1))[0]
    assert "| 4 | PB1 (ADC1_IN9) |" in first["text"]


def test_shared_pin(store):
    """R03: a conflict needs evidence about both channels and the error code."""
    _, ctx = asyncio.run(store.retrieve("CH7 và CH8 có xung đột không?"))
    assert "| 7 | PA5 " in ctx and "| 8 | PA5 " in ctx
    assert "0x10" in ctx and "PIN_CONFLICT" in ctx


def test_compare_interfaces(store):
    """R04: do not confuse the Modbus port with the link to the ESP32."""
    hits = asyncio.run(store.search("Kênh 15 và kênh 18 dùng ngoại vi gì?", top_k=2))
    rows = [h["text"] for h in hits]
    assert any("| 15 | USART3" in r and "RS485" in r for r in rows)
    assert any("| 18 | USART6" in r and "KHÔNG BẬT" in r for r in rows)


def test_table_isolation(store, tmp_path):
    """R05: adjacent tables under one heading must keep distinct parents."""
    store.md_dir = tmp_path
    (tmp_path / "example.md").write_text(
        "# Board\n| CH | Pin |\n|---|---|\n| 1 | PA1 |\n| 2 | PA2 |\n\n"
        "| Code | Meaning |\n|---|---|\n| 99 | unrelated |", encoding="utf8"
    )
    first = asyncio.run(store.search("Liệt kê tất cả kênh", top_k=1))[0]["text"]
    assert first.count("| CH |") == 1
    assert first.index("PA1") < first.index("PA2")
    assert "unrelated" not in first


def test_context_exact_boundary():
    """R06: count separators and never truncate the last row."""
    hits = [dict(source="S", heading="H", text=t) for t in ("one", "| 4 | PB1 |")]
    both = "[S | H]\none\n\n---\n\n[S | H]\n| 4 | PB1 |"
    assert rag.RAGStore.format_context(hits, len(both)) == both
    assert rag.RAGStore.format_context(hits, len(both) - 1) == "[S | H]\none"


@pytest.mark.parametrize("previous", [
    "So sánh CH7 và CH8", "Tắt kênh 4", "Hôm nay thời tiết thế nào?",
], ids=["ambiguous", "control", "topic-change"])
def test_no_stale_channel(previous):
    """R07: do not infer a single channel from an ambiguous or unrelated prior turn."""
    history = [{"role": "user", "content": "Kênh 2 dùng chân nào?"},
               {"role": "user", "content": previous},
               {"role": "assistant", "content": "CH5"}]
    assert rag.contextual_query("Nó nối chân nào?", history) == "Nó nối chân nào?"


def test_three_turns(store):
    """R08: carry the latest topic to a different channel."""
    history = [{"role": "user", "content": "Kênh 4 dùng cảm biến gì?"},
               {"role": "user", "content": "Nó nối chân nào?"}]
    query = rag.contextual_query("Còn kênh 5?", history)
    assert "nối chân" in query and "CH5" in query and "CH4" not in query
    assert "| 5 | PC1 " in asyncio.run(store.search(query, top_k=1))[0]["text"]


@pytest.fixture
def simulated(store, tmp_path, monkeypatch):
    """Keep fake vectors and all cache writes inside this test's directory."""
    store.md_dir = tmp_path
    (tmp_path / "manual.md").write_text("# Test\nAlpha PB1", encoding="utf8")
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    vector = np.zeros((1, rag.EMBED_DIM), dtype=np.float32)
    vector[0, 0] = 1
    embed = AsyncMock(return_value=vector)
    monkeypatch.setattr(rag, "_embed_batch", embed)
    return store, embed


def test_document_outage(simulated):
    """R09: fall back immediately and avoid another embedding attempt during cooldown."""
    store, embed = simulated
    embed.side_effect = RuntimeError("simulated outage")
    for _ in range(2):
        assert asyncio.run(store.search("PB1"))[0]["text"] == "Alpha PB1"
    assert embed.await_count == 1
    assert not store.chunks_file.exists() and not store.embeddings_file.exists()


def test_second_search_does_not_inherit_cache_status(simulated):
    from app import turn
    store, embed = simulated
    with turn.request_scope() as scope:
        asyncio.run(store.search("PB1"))
        assert scope.metrics["query_cache"] == "miss"
        embed.side_effect = RuntimeError("offline")
        asyncio.run(store.search("another query"))
        assert scope.metrics["retrieval_mode"] == "lexical"
        assert scope.metrics["query_cache"] is None


def test_query_outage(simulated):
    """R10: a failed query embedding should not poison future requests."""
    store, embed = simulated
    asyncio.run(store.ensure_indexed())
    embed.side_effect = RuntimeError("query unavailable")
    assert asyncio.run(store.search("PB1"))[0]["text"] == "Alpha PB1"
    embed.side_effect = None
    asyncio.run(store.search("PB1"))
    assert [call.kwargs["task_type"] for call in embed.await_args_list] == [
        "RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY", "RETRIEVAL_QUERY"
    ]


def test_failed_reindex_preserves_cache(simulated):
    """R11: an explicit rebuild must report failure and keep both good files."""
    store, embed = simulated
    asyncio.run(store.ensure_indexed())
    paths = [store.chunks_file, store.embeddings_file]
    before = [p.read_bytes() for p in paths]
    embed.side_effect = RuntimeError("rebuild failed")
    with pytest.raises(RuntimeError, match="rebuild failed"):
        asyncio.run(store.ensure_indexed(force=True))
    assert [p.read_bytes() for p in paths] == before


def test_edit_invalidates_cache(simulated):
    """R12: changing the document must invalidate its vectors and cached query."""
    store, embed = simulated
    asyncio.run(store.search("PB1"))
    (store.md_dir / "manual.md").write_text("# Test\nNew connector PB1", encoding="utf8")
    assert asyncio.run(store.search("PB1"))[0]["text"] == "New connector PB1"
    assert [call.kwargs["task_type"] for call in embed.await_args_list] == [
        "RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"
    ] * 2


@pytest.mark.parametrize("query,limit", [("  ", 6), ("PB1", 0), ("PB1", -1)])
def test_skip_empty_request(simulated, query, limit):
    """R13: reject empty or zero-result requests before indexing."""
    store, embed = simulated
    assert asyncio.run(store.search(query, top_k=limit)) == []
    embed.assert_not_awaited()


def test_hybrid_ranking(simulated):
    """R14: controlled cosine scores must affect ranking and threshold filtering."""
    store, embed = simulated
    (store.md_dir / "manual.md").write_text("# A\nalpha\n# B\nbeta", encoding="utf8")
    basis = np.eye(2, rag.EMBED_DIM, dtype=np.float32)
    embed.side_effect = [basis, basis[1:]]
    hits = asyncio.run(store.search("alpha"))
    assert [(h["text"], h["score"]) for h in hits] == [("beta", 0.75), ("alpha", 0.25)]
    filtered = asyncio.run(store.search("alpha", min_score=0.26))
    assert [h["text"] for h in filtered] == ["beta"]
    assert embed.await_count == 2


@pytest.mark.parametrize("query,limit", [
    ("Kênh 4 nối chân nào?", 6), ("Liệt kê tất cả các kênh", 10)
], ids=["single", "listing"])
def test_adaptive_context(store, monkeypatch, query, limit):
    """R15: a list can include a larger table than a single-channel question."""
    hits = [dict(source="S", heading="H", text=str(i) * 950) for i in range(limit)]
    search = AsyncMock(return_value=hits)
    monkeypatch.setattr(store, "search", search)
    _, ctx = asyncio.run(store.retrieve(query))
    search.assert_awaited_once_with(query, top_k=limit)
    assert ctx.count("[S | H]") == limit
    if limit == 10:
        assert 6000 < len(ctx) <= 12000
    else:
        assert len(ctx) <= 6000
