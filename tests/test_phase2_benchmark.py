"""Validate the benchmark design and scoring without making model requests."""
from collections import Counter
import json

from eval_scripts.phase2_cases import CASES
from eval_scripts.phase2_run import plan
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
