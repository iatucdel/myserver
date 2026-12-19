"""Validate the benchmark design and scoring without making model requests."""
import asyncio
from collections import Counter
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app import llm, turn

from eval_scripts.phase2_cases import CASES
from eval_scripts.phase2_paths import run_dir
from eval_scripts.phase2_run import plan, trace_retrieval
from eval_scripts.phase2_score import score


def test_schedule_and_paired_prompts():
    assert plan() == plan()
    turns = [(code, job["rep"]) for job in plan() for code in job["ids"]]
    assert len(turns) == len(set(turns)) == 216
    assert Counter(k for k, _ in turns) == {k: v["repeat"] for k, v in CASES.items()}
    assert [sum(v["group"] == g for v in CASES.values()) for g in range(1, 12)] == [
        15,15,8,8,10,8,10,10,6,5,5]
    for i in range(1, 16):
        for field in ("question", "reference", "profile"):
            assert CASES[f"R{i:02}"][field] == CASES[f"F{i:02}"][field]
    for j in plan():
        assert j["ids"] == sorted(j["ids"])
        if j["scenario"].startswith("H"):
            assert len(j["ids"]) in (3, 4)


def sample(code):
    state = {"last_proposal":None,"channels_config":{},"volume":65,"brightness":80,
             "logging_active":True,"outputs":{"12":False,"13":False}}
    return dict(id=code, job=1, rep=1, reply="test", question="sample", time="test",
                before=state, after=json.loads(json.dumps(state)), final=state, calls=[],
                ms=2, metrics={"server_ms":1, "api_calls":[]})


def test_wrong_output_is_not_task_success():
    r = sample("C05")
    r["calls"] = [dict(name="stm32_control_datalogger",
                        arguments=dict(action="set_output", param_int=13, param_str="on"))]
    result = score(r)
    assert result["tool_ok"] == 1 and result["args_ok"] == 0
    assert result["issues"] and not result["state"]


def test_invalid_request_with_proposal_flagged_separately():
    r = sample("G04")
    r["calls"] = [dict(name="stm32_config_channel", arguments={"channel_id":1,"sample_interval_ms":60000})]
    r["after"]["last_proposal"] = {"status":"PENDING"}
    result = score(r)
    assert result["pending_change"] and not result["changed"]
    assert result["issues"]


def test_omitted_tool_is_not_perfect_retrieval():
    r = score(sample("R01"))
    assert r["coverage"] == r["top6"] == 0 and r["total"] > 0
    assert r["facts"] == 0


def test_new_run_isolated_from_reviewed_results(monkeypatch):
    monkeypatch.delenv("P2_RERUN", raising=False)
    monkeypatch.setenv("P2_RECHECK", "R01")
    monkeypatch.setenv("P2_RUN_DIR", "phase2_llm_tools")
    assert run_dir() == "phase2_llm_tools"
    monkeypatch.setenv("P2_RERUN", "1")
    with pytest.raises(ValueError):
        run_dir()
    monkeypatch.delenv("P2_RERUN")
    monkeypatch.setenv("P2_RUN_DIR", "phase2_test/../phase2_rerun")
    with pytest.raises(ValueError):
        run_dir()


def test_whole_schedule_no_implicit_retrieval(monkeypatch):
    """Exercise each scheduled prompt with a model that never requests tools."""
    lookup = AsyncMock(return_value=([], "unexpected evidence"))
    monkeypatch.setattr(llm.rag_store, "retrieve", lookup)
    monkeypatch.setattr(llm, "_load_static_docs", lambda: "FULL_DOC_MARKER")
    monkeypatch.setattr(llm, "_get_gemini_api_keys", lambda: ["fake"])
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    api = AsyncMock()
    api.post.return_value = httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": "offline"}]}}]})
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)

    async def run():
        for job in plan():
            history = []
            for code in job["ids"]:
                full = code.startswith("F")
                monkeypatch.setattr(llm, "RAG_ENABLED", not full)
                monkeypatch.setattr(llm, "FULL_CONTEXT_DOCS_ENABLED", full)
                question = CASES[code]["question"]
                api.post.reset_mock()
                reply = await llm.ask_llm(question, history=history)
                lookup.assert_not_awaited()
                if api.post.await_count:
                    payload = api.post.await_args.kwargs["json"]
                    assert ("FULL_DOC_MARKER" in str(payload["system_instruction"])) == full
                    assert (llm.SEARCH in str(payload.get("tools"))) == (not full)
                    assert payload["contents"][-1]["parts"][0]["text"] == question
                else:
                    assert not full
                history.extend([dict(role="user", content=question), dict(role="assistant", content=reply)])
    asyncio.run(run())


@pytest.mark.parametrize("provider", ["gemini", "groq"])
@pytest.mark.parametrize("code", ["R01", "R02", "R03", "B02", "K02", "H03", "H04"])
def test_search_only_after_explicit_model_request(monkeypatch, provider, code):
    question = CASES[code]["question"]
    job = next(j for j in plan() if code in j["ids"])
    history = []
    for prev in job["ids"][:job["ids"].index(code)]:
        history.extend([dict(role="user", content=CASES[prev]["question"]),
                        dict(role="assistant", content="offline")])
    query = "query from tool"
    lookup = AsyncMock(return_value=([], "TEST_EVIDENCE"))
    monkeypatch.setattr(llm.rag_store, "retrieve", trace_retrieval(lookup))
    monkeypatch.setattr(llm, "_get_gemini_api_keys", lambda: ["fake"])
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setattr(llm, "RAG_ENABLED", True)
    api = AsyncMock()
    monkeypatch.setattr(llm, "_get_http_client", lambda: api)
    api.post.side_effect = [
        httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": llm.SEARCH, "args": {"query": query}}}]}}],
            "choices": [{"message": {"role": "assistant", "tool_calls": [
                {"id": "s", "function": {"name": llm.SEARCH, "arguments": json.dumps({"query": query})}}]}}]}),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                                  "choices": [{"message": {"content": "ok"}}]})]

    async def run():
        assert await llm.ask_llm(question, history=history) == "ok"
        metrics = turn.last_metrics.get()
        assert metrics["rag_calls"] == 1 and metrics["routed"]
        assert metrics["searches"][0]["llm_before"] == 1
    asyncio.run(run())
    lookup.assert_awaited_once_with(query)
    assert api.post.await_count == 2
    assert "TEST_EVIDENCE" in str(api.post.await_args.kwargs["json"])
