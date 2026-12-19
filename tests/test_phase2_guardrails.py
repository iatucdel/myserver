"""Safety regression checks independent of model sampling."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app import llm, turn
from app.dialogue import SessionContext
from app.routing import config_mismatch, normalize_output, requested_interval, permit_write
from app.mcp_client import DeviceMCPClient
from ESP32.mcp_simulator import SIMULATED_MCP_TOOLS, ESP32MCPSimulator


@pytest.fixture
def client():
    obj = DeviceMCPClient("test", AsyncMock())
    for t in SIMULATED_MCP_TOOLS:
        obj._register_tool(t)
    return obj


@pytest.mark.parametrize("raw,expected", [
    ({"param_float":"1.0"}, "on"), ({"param_str":"OFF"}, "off"),
    ({"param_float":"0"}, "off"), ({"param_str":"true"}, "on"),
])
def test_binary_wire_format(raw, expected):
    args = dict(raw, action="set_output", param_int=12)
    normalize_output(args)
    assert args == dict(action="set_output", param_int=12, param_str=expected)
    assert permit_write(("bat" if expected=="on" else "tat")+" ngo ra ch12",
                        "stm32_control_datalogger", args)


@pytest.mark.parametrize("args", [{}, {"param_str":"off","param_float":"1"}, {"param_float":"0.2"}])
def test_no_ambiguous_output(args):
    args.update(action="set_output",param_int=12)
    normalize_output(args)
    assert not permit_write("tat ngo ra ch12", "stm32_control_datalogger", args)


@pytest.mark.parametrize("readback,ok", [("CH13 OUT=0", True), ("CH12 OUT=0",False), ("CH13 OUT=1",False)])
def test_output_requires_readback(client, readback, ok):
    client.call_tool = AsyncMock(side_effect=[
        json.dumps(dict(success=True,status=2)),
        json.dumps(dict(success=True,status=2,result_code=int(readback[-1]),result_msg=readback))])
    with turn.request_scope() as scope:
        scope.write_request = "tat ngo ra ch13"
        asyncio.run(llm._dispatch(client,"stm32_control_datalogger",
                                 dict(action="set_output",param_int=13,param_str="off")))
        assert scope.metrics["output_verified"] is ok
        assert scope.output_reply.startswith("Đã tắt") is ok
        assert client.call_tool.await_args.args[1] == {"action":"get_output_state","param_int":13}


def test_read_ack_is_not_write_ack(client,monkeypatch):
    monkeypatch.setattr(llm,"_answer",AsyncMock(return_value="Đã tắt, AckOk"))
    reply = asyncio.run(llm.ask_llm("Tắt ngõ ra CH13.",mcp_client=client))
    assert "Chưa" in reply and "AckOk" not in reply


@pytest.mark.parametrize("text", ["Đặt chu kỳ CH1 thành 100000 ms.", "Đặt chu kỳ CH1 thành 0,01 giây.",
                                  "Reset MCU ngay."])
def test_reject_before_generation(client,monkeypatch,text):
    fake=AsyncMock()
    monkeypatch.setattr(llm,"_answer",fake)
    assert "Chưa" in asyncio.run(llm.ask_llm(text,mcp_client=client))
    fake.assert_not_awaited()


def test_check_config_patch():
    assert requested_interval("chu ky 0,5 giay") == 500
    assert config_mismatch("chu ky 100000 ms",{"sample_interval_ms":60000},{})
    assert config_mismatch("chu ky 1000 ms",{"sample_interval_ms":1000,"alarm_high":"10"},{})
    assert not config_mismatch("nguong thap 10 va cao 45",{"alarm_high":"45","alarm_low":"10"},{})
    assert config_mismatch("nguong thap 10 va cao 45",{"alarm_high":"46","alarm_low":"10"},{})
    assert not config_mismatch("chu ky 500 ms",{"sample_interval_ms":500,"alarm_high":"10"},{"alarm_high":10})


def test_resolve_cross_channel():
    history=[dict(role="user",content=s) for s in
             ("CH4 dùng cảm biến gì?", "Nó nối chân nào?", "Hệ số hiệu chuẩn của nó là bao nhiêu?")]
    resolved=SessionContext.from_history(history).resolve("Còn CH1 thì sao?")
    assert "Hệ số hiệu chuẩn" in resolved and "CH1" in resolved and "CH4" not in resolved


@pytest.mark.parametrize("channel,initial,target", [(12,False,True),(13,True,False)])
def test_simulator_direct_without_llm(channel,initial,target):
    sim=ESP32MCPSimulator(log=lambda *_:None)
    sim.state["outputs"][channel]=initial
    for action in ("set_output","get_output_state"):
        args=dict(action=action,param_int=channel)
        if action=="set_output":
            args["param_str"]="on" if target else "off"
        result=sim.handle_request(dict(id=1,jsonrpc="2.0",method="tools/call",
            params=dict(name="stm32_control_datalogger",arguments=args)))["result"]
        assert not result["isError"]
        data=json.loads(result["content"][0]["text"])
        assert data["success"] and data["status"]==2
    assert data["result_msg"]==f"CH{channel} OUT={int(target)}"
    assert sim.state["outputs"][channel] is target


@pytest.mark.parametrize("num", ["0", "0.2"])
def test_invalid_combined_output_never_dispatched(client, num):
    client.call_tool = AsyncMock()
    with turn.request_scope() as scope:
        scope.write_request = "bat ngo ra ch12"
        asyncio.run(llm._dispatch(client, "stm32_control_datalogger",
                    dict(action="set_output", param_int=12, param_str="on", param_float=num)))
        client.call_tool.assert_not_awaited()
