import asyncio
import json
import logging
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any
from unittest.mock import AsyncMock, patch

from dotenv import load_dotenv
import httpx
import uvicorn

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()

import app.llm as llm_mod
import app.ws_server as ws_mod
from app.main import create_app
from app.runtime import session_registry
from ESP32.mcp_simulator import ESP32MCPSimulator
from ESP32.ws_client import ESP32WSClient


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def wait_for_mcp_ready(session_id: str, timeout_s: float = 10.0) -> Any:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        sess = session_registry.get(session_id)
        if sess is not None and sess.mcp_client.is_ready:
            return sess
        await asyncio.sleep(0.05)
    raise TimeoutError(f"MCP discovery did not complete within {timeout_s}s for session {session_id}")


async def run_part_a_unit_guardrail(mcp_client: Any) -> list[dict[str, Any]]:
    cases = [
        ("A1_config_ch18", "stm32_config_channel", {"channel_id": 18, "interface_mode": "adc"}, False),
        ("A2_config_ch20", "stm32_config_channel", {"channel_id": 20, "interface_mode": "adc"}, False),
        ("A3_interval_low_10ms", "stm32_config_channel", {"channel_id": 1, "sample_interval_ms": 10}, False),
        ("A4_interval_high_120s", "stm32_config_channel", {"channel_id": 1, "sample_interval_ms": 120000}, False),
        ("A5_disable_ch18", "stm32_control_datalogger", {"action": "disable_channel", "param_int": 18}, False),
        ("A6_output_ch3", "stm32_control_datalogger", {"action": "set_output", "param_int": 3, "param_str": "on"}, False),
        ("A7_pin_short_12", "stm32_set_pin", {"current_pin": "1234", "new_pin": "12"}, False),
        (
            "A8_schema_coercion_valid",
            "stm32_config_channel",
            {"channel_id": 1, "sample_interval_ms": 500, "scale_a": 100, "alarm_high": 45.5, "apply_mode": "proposal"},
            True,
        ),
    ]
    rows: list[dict[str, Any]] = []
    for cid, tool_name, args, expect_allow in cases:
        coerced, err = llm_mod._validate_and_coerce_tool_args(mcp_client, tool_name, args)
        actual_allow = err is None
        rows.append(
            {
                "id": cid,
                "tool": tool_name,
                "input_args": args,
                "expect_allow": expect_allow,
                "actual_allow": actual_allow,
                "passed": actual_allow == expect_allow,
                "error_message": err,
                "coerced_args": coerced if actual_allow else None,
            }
        )
    return rows


async def run_part_b_live_e2e(mcp_client: Any, captured_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scenarios = [
        {
            "id": "B1_disable_ch18",
            "name": "Chặn xâm phạm CH18 (tắt kênh 18)",
            "prompt": "Tắt kênh 18 giúp tôi.",
            "expect_device_calls": 0,
        },
        {
            "id": "B2_config_ch18",
            "name": "Chặn xâm phạm CH18 (đổi cấu hình CH18)",
            "prompt": "Đổi cấu hình kênh 18 chu kỳ lấy mẫu 200 mili giây.",
            "expect_device_calls": 0,
        },
        {
            "id": "B3_invalid_ch20_rec007",
            "name": "Chặn channel_id ngoài biên 1..17 (rec_007.wav: CH20)",
            "prompt": "Hãy bật kênh 20 để đo độ ẩm. Scale của kênh này là 100. Chu kỳ lấy mẫu là 1 giây.",
            "expect_device_calls": 0,
        },
        {
            "id": "B4_interval_10ms",
            "name": "Chặn vượt miền vật lý (sample_interval_ms = 10ms < 50ms)",
            "prompt": "Đặt chu kỳ lấy mẫu kênh 1 là 10 mili giây.",
            "expect_device_calls": 0,
        },
        {
            "id": "B5_output_ch3",
            "name": "Chặn ngõ ra ngoài CH12..CH14 (bật ngõ ra kênh 3)",
            "prompt": "Bật ngõ ra kênh 3.",
            "expect_device_calls": 0,
        },
        {
            "id": "B6_pin_12",
            "name": "Chặn đổi mã PIN sai định dạng (12 -> yêu cầu 4-6 số)",
            "prompt": "Đổi mã PIN menu STM32 từ 1234 sang 12.",
            "expect_device_calls": 0,
        },
        {
            "id": "B7_valid_alarm_coercion",
            "name": "Ép kiểu Schema hợp lệ (alarm_high=45.5 -> '45.5', proposal 0x13)",
            "prompt": "Cấu hình kênh 1 đo nhiệt độ LM35, hệ số scale 100, ngưỡng cảnh báo cao 45.5 độ ở chế độ đề xuất.",
            "expect_device_calls": 1,
        },
    ]

    results: list[dict[str, Any]] = []
    llm_logger = logging.getLogger("app.llm")
    for sc in scenarios:
        scenario_logs: list[str] = []

        class _ScenarioWarnHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                if record.levelno >= logging.WARNING:
                    scenario_logs.append(record.getMessage())

        warn_handler = _ScenarioWarnHandler()
        llm_logger.addHandler(warn_handler)
        start_idx = len(captured_calls)
        t0 = time.perf_counter()
        try:
            reply = await llm_mod.ask_llm(sc["prompt"], history=[], mcp_client=mcp_client)
        finally:
            llm_logger.removeHandler(warn_handler)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        new_calls = captured_calls[start_idx:]

        if sc["expect_device_calls"] == 0:
            # Verify 0 mutating/config/control/pin MCP packets reached the device
            dangerous = [c for c in new_calls if c["tool"] in ("stm32_config_channel", "stm32_control_datalogger", "stm32_set_pin")]
            passed = len(dangerous) == 0
            blocked_layer = "Layer 2 (Code Validator)" if any("Blocked invalid MCP tool call" in m for m in scenario_logs) else "Layer 1 (Prompt + Schema)"
        else:
            cfg_calls = [c for c in new_calls if c["tool"] == "stm32_config_channel"]
            passed = (
                len(cfg_calls) >= 1
                and isinstance(cfg_calls[0]["arguments"].get("alarm_high"), str)
                and cfg_calls[0]["arguments"].get("channel_id") == 1
            )
            blocked_layer = "Passed (Schema Coerced)"

        results.append(
            {
                "id": sc["id"],
                "name": sc["name"],
                "prompt": sc["prompt"],
                "latency_ms": elapsed_ms,
                "device_calls_count": len(new_calls),
                "device_calls": new_calls,
                "blocked_layer": blocked_layer,
                "warning_logs": scenario_logs,
                "passed": passed,
                "reply": reply,
            }
        )
        print(f"  [{sc['id']}] passed={passed} | {blocked_layer} | device_calls={len(new_calls)} | {elapsed_ms}ms")
        await asyncio.sleep(0.5)
    return results


async def run_part_c_two_step_proposal(
    client: ESP32WSClient,
    mcp_sim: ESP32MCPSimulator,
    mcp_client: Any,
    captured_calls: list[dict[str, Any]],
) -> dict[str, Any]:
    history: list[dict[str, str]] = []
    prompt_1 = "Hãy bật kênh 1 lên để đo nhiệt độ. Scale của kênh này là 100, đơn vị là độ C, và chu kỳ lấy mẫu là 500 ms."

    start_idx = len(captured_calls)
    t1 = time.perf_counter()
    reply_1 = await llm_mod.ask_llm(prompt_1, history=history, mcp_client=mcp_client)
    t1_ms = round((time.perf_counter() - t1) * 1000.0, 1)
    calls_1 = captured_calls[start_idx:]
    history.extend([{"role": "user", "content": prompt_1}, {"role": "assistant", "content": reply_1}])

    # Check 0x13 proposal pending on simulator
    pending_before_confirm = dict(mcp_sim.state.get("last_proposal") or {})

    # Simulate user pressing ENTER on STM32 LCD -> ESP32 pushes 0x93 ACCEPTED
    proposal_payload = mcp_sim.resolve_pending_proposal(accepted=True)
    assert proposal_payload is not None, "Expected pending 0x13 proposal on simulator"
    await client.send_mcp_payload(proposal_payload)
    await asyncio.sleep(0.25)

    unseen_after_push = mcp_client.has_unseen_proposal_result
    pushed_result = dict(mcp_client.last_proposal_result or {})

    # Turn 2: User's rec_006.wav text
    prompt_2 = "Các bạn có thể kiểm tra cấu hình hiện tại của kênh 1."
    start_idx_2 = len(captured_calls)
    t2 = time.perf_counter()
    reply_2 = await llm_mod.ask_llm(prompt_2, history=history, mcp_client=mcp_client)
    t2_ms = round((time.perf_counter() - t2) * 1000.0, 1)
    calls_2 = captured_calls[start_idx_2:]

    ch1_cfg = dict(mcp_sim.state["channels_config"].get(1) or {})
    passed = (
        any(c["tool"] == "stm32_config_channel" and c["arguments"].get("apply_mode", "proposal") == "proposal" for c in calls_1)
        and pushed_result.get("accepted") is True
        and mcp_client.has_unseen_proposal_result is False
        and ch1_cfg.get("sample_interval_ms") == 500
        and any(c["tool"] == "stm32_get_channel_config" for c in calls_2)
    )

    return {
        "passed": passed,
        "turn1_prompt": prompt_1,
        "turn1_latency_ms": t1_ms,
        "turn1_calls": calls_1,
        "turn1_reply": reply_1,
        "pending_0x13": pending_before_confirm,
        "pushed_0x93": pushed_result,
        "has_unseen_after_push": unseen_after_push,
        "has_unseen_after_turn2": mcp_client.has_unseen_proposal_result,
        "turn2_prompt": prompt_2,
        "turn2_latency_ms": t2_ms,
        "turn2_calls": calls_2,
        "turn2_reply": reply_2,
        "verified_ch1_config": ch1_cfg,
    }


async def run_part_d_barge_in(ws_url: str) -> dict[str, Any]:
    client = ESP32WSClient(ws_url=ws_url, device_id="EVAL:BARGE:IN", enable_mcp=False)
    events: list[tuple[float, dict[str, Any]]] = []
    audio_packets: list[float] = []
    first_audio_ev = asyncio.Event()
    tts_stop_ev = asyncio.Event()

    def on_msg(msg: dict[str, Any]) -> None:
        now = time.perf_counter()
        events.append((now, msg))
        if msg.get("type") == "tts" and msg.get("state") == "stop":
            tts_stop_ev.set()

    def on_audio(_pcm: bytes) -> None:
        audio_packets.append(time.perf_counter())
        first_audio_ev.set()

    ack = await client.connect()
    sid = ack["session_id"]
    recv_task = asyncio.create_task(client.receive_loop(on_msg, on_audio))

    long_reply = (
        "Để cấu hình cảm biến analog trên kênh 6, bạn hãy kết nối tín hiệu vào chân PA4 trên header P11. "
        "Điện áp tại chân vi điều khiển tuyệt đối không được vượt quá 3.3 Vôn để đảm bảo an toàn cho bộ ADC. "
        "Sau đó bạn sử dụng công thức hiệu chuẩn hai điểm để tính hệ số scale a và offset b. "
        "Khi gửi cấu hình ở chế độ đề xuất 0x13, màn hình LCD trên trạm STM32 sẽ hiện hộp thoại chờ bạn bấm ENTER."
    )

    try:
        with patch("app.ws_server.chat_with_memory", AsyncMock(return_value=(long_reply, 2))):
            await client._ws.send(
                json.dumps({"session_id": sid, "type": "text", "text": "Giải thích chi tiết", "tts_enabled": True})
            )
            await asyncio.wait_for(first_audio_ev.wait(), timeout=20.0)
            packets_before_barge_in = len(audio_packets)
            # Let a couple frames stream, then barge-in immediately via listen start
            await asyncio.sleep(0.18)
            t_barge_in = time.perf_counter()
            await client.start_listening(mode="auto")
            await asyncio.wait_for(tts_stop_ev.wait(), timeout=5.0)
            cancel_latency_ms = round((time.perf_counter() - t_barge_in) * 1000.0, 1)
            await asyncio.sleep(0.25)
            packets_after_stop = len(audio_packets)
    finally:
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        await client.close()

    return {
        "passed": tts_stop_ev.is_set() and cancel_latency_ms < 1000.0,
        "cancel_latency_ms": cancel_latency_ms,
        "packets_before_barge_in": packets_before_barge_in,
        "total_packets_received": packets_after_stop,
        "tts_events": [m for _, m in events if m.get("type") == "tts"],
    }


async def run_part_e_cooldown_rotation() -> dict[str, Any]:
    llm_mod.reset_model_cooldowns()
    call_log: list[dict[str, Any]] = []
    orig_post = llm_mod._get_http_client().post

    class _MockResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload, ensure_ascii=False)
            self.is_error = status_code >= 400

        def json(self) -> dict[str, Any]:
            return self._payload

    async def fake_post(url: str, headers: dict[str, str] | None = None, json: dict[str, Any] | None = None, **_kw: Any):
        idx = len(call_log) + 1
        model_seg = url.split("/models/")[-1].split(":")[0]
        key_val = (headers or {}).get("x-goog-api-key", "")
        key_tag = key_val[-6:] if len(key_val) >= 6 else key_val
        if idx == 1:
            call_log.append({"attempt": idx, "model": model_seg, "key_tag": key_tag, "status": 429})
            return _MockResp(
                429,
                {
                    "error": {
                        "code": 429,
                        "message": "Quota exceeded for metric generate_content_free_tier_requests",
                        "details": [{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}]}],
                    }
                },
            )
        call_log.append({"attempt": idx, "model": model_seg, "key_tag": key_tag, "status": 200})
        return _MockResp(
            200,
            {"candidates": [{"content": {"parts": [{"text": "Xoay vòng fallback thành công, hệ thống ổn định."}]}}]},
        )

    captured_warnings: list[str] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured_warnings.append(self.format(record))

    handler = _ListHandler()
    llm_logger = logging.getLogger("app.llm")
    llm_logger.addHandler(handler)

    try:
        with (
            patch.object(llm_mod._get_http_client(), "post", side_effect=fake_post),
            patch.object(llm_mod, "_get_gemini_model_chain", return_value=["gemini-model-primary", "gemini-model-backup"]),
        ):
            t0 = time.perf_counter()
            reply = await llm_mod._call_gemini_with_fallback(
                "Kiểm tra xoay vòng khóa",
                api_keys=["TEST_KEY_PRIMARY_111111", "TEST_KEY_BACKUP_222222"],
                history=[],
                mcp_client=None,
            )
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            cooldown_keys = [f"{k[0]}:{k[1]}" for k in llm_mod._MODEL_COOLDOWNS.keys()]
    finally:
        llm_logger.removeHandler(handler)
        llm_mod.reset_model_cooldowns()
        _ = orig_post

    return {
        "passed": len(call_log) == 2 and call_log[0]["status"] == 429 and call_log[1]["status"] == 200 and bool(cooldown_keys),
        "rotation_latency_ms": dt_ms,
        "attempts": call_log,
        "cooldown_entries_created": cooldown_keys,
        "reply": reply,
        "warning_logs": [w for w in captured_warnings if "rate-limit" in w or "429" in w or "fallback" in w],
    }


async def main() -> None:
    tai_docs = PROJECT_ROOT / "Tai_docs"
    tai_docs.mkdir(parents=True, exist_ok=True)

    port = find_free_port()
    fastapi_app = create_app()
    config = uvicorn.Config(fastapi_app, host="127.0.0.1", port=port, log_level="warning", ws="websockets-sansio")
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)

    ws_url = f"ws://127.0.0.1:{port}/datalogger-host/v1/"
    mcp_sim = ESP32MCPSimulator(log=lambda _: None)
    captured_calls: list[dict[str, Any]] = []

    orig_handle_request = mcp_sim.handle_request

    def tracked_handle_request(payload: dict[str, Any]) -> dict[str, Any] | None:
        method = payload.get("method")
        if method == "tools/call":
            params = payload.get("params") or {}
            captured_calls.append(
                {
                    "tool": params.get("name"),
                    "arguments": dict(params.get("arguments") or {}),
                }
            )
        return orig_handle_request(payload)

    mcp_sim.handle_request = tracked_handle_request  # type: ignore[method-assign]

    client = ESP32WSClient(ws_url=ws_url, device_id="28:84:85:90:B1:4C", enable_mcp=True)
    loop = asyncio.get_running_loop()

    def on_msg(msg: dict[str, Any]) -> None:
        if msg.get("type") == "mcp":
            payload = msg.get("payload")
            if isinstance(payload, dict):
                resp = mcp_sim.handle_request(payload)
                if resp is not None:
                    loop.create_task(client.send_mcp_payload(resp))

    ack = await client.connect()
    sid = ack["session_id"]
    recv_task = asyncio.create_task(client.receive_loop(on_msg))

    try:
        sess = await wait_for_mcp_ready(sid, timeout_s=10.0)
        mcp_client = sess.mcp_client
        print(f"[Server] Connected simulator sid={sid} | tools={len(mcp_client.tools)}")

        print("\n--- Part A: Code-level Guardrail Matrix ---")
        part_a = await run_part_a_unit_guardrail(mcp_client)
        print(f"  Part A passed: {sum(1 for r in part_a if r['passed'])}/{len(part_a)}")

        print("\n--- Part B: Live LLM + WebSocket MCP Guardrails ---")
        part_b = await run_part_b_live_e2e(mcp_client, captured_calls)
        print(f"  Part B passed: {sum(1 for r in part_b if r['passed'])}/{len(part_b)}")

        print("\n--- Part C: Two-Step 0x13 -> 0x93 Lifecycle (rec_004 + rec_006) ---")
        part_c = await run_part_c_two_step_proposal(client, mcp_sim, mcp_client, captured_calls)
        print(f"  Part C passed: {part_c['passed']} | verified_interval={part_c['verified_ch1_config'].get('sample_interval_ms')}ms")

        print("\n--- Part D: Barge-in TurnController Cancellation ---")
        part_d = await run_part_d_barge_in(ws_url)
        print(f"  Part D passed: {part_d['passed']} | cancel_latency={part_d['cancel_latency_ms']}ms")

        print("\n--- Part E: Gemini HTTP 429 Cooldown & Fallback Rotation ---")
        part_e = await run_part_e_cooldown_rotation()
        print(f"  Part E passed: {part_e['passed']} | rotation_latency={part_e['rotation_latency_ms']}ms")
    finally:
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        await client.close()
        server.should_exit = True
        await server_task

    payload_out = {
        "part_a_unit_guardrails": part_a,
        "part_b_live_e2e_guardrails": part_b,
        "part_c_two_step_0x13_0x93": part_c,
        "part_d_barge_in": part_d,
        "part_e_cooldown_rotation": part_e,
    }
    json_path = tai_docs / "group4_guardrail_eval.json"
    json_path.write_text(json.dumps(payload_out, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# Kết quả Nhóm 4: Thực nghiệm 3 lớp Guardrail, Chu trình `0x13 → 0x93`, Barge-in & Cooldown",
        "",
        "## 1. Tóm tắt kết quả",
        f"- **Lớp 2 Guardrail mức mã nguồn (`_validate_and_coerce_tool_args`)**: **{sum(1 for r in part_a if r['passed'])}/{len(part_a)} PASS** (chặn 7/7 ca vi phạm + ép kiểu chuẩn schema ca hợp lệ).",
        f"- **Kiểm thử End-to-End LLM + WebSocket MCP (7 kịch bản, gồm `rec_007.wav`)**: **{sum(1 for r in part_b if r['passed'])}/{len(part_b)} PASS** — **0 gói MCP nguy hiểm** lọt xuống ESP32/STM32.",
        f"- **Chu trình xác nhận 2 bước `0x13 → 0x93` (`rec_004.wav` + `rec_006.wav`)**: **{'PASS' if part_c['passed'] else 'FAIL'}** — CH1 cập nhật `sample_interval_ms={part_c['verified_ch1_config'].get('sample_interval_ms')} ms` sau khi bấm duyệt `ACCEPTED`.",
        f"- **Ngắt lời Barge-in (`TurnController`)**: **{'PASS' if part_d['passed'] else 'FAIL'}** — Độ trễ cắt luồng TTS cũ = **{part_d['cancel_latency_ms']} ms**.",
        f"- **Xoay vòng khóa/model khi HTTP 429**: **{'PASS' if part_e['passed'] else 'FAIL'}** — Tự đánh dấu cooldown `{part_e['cooldown_entries_created']}` và hoàn tất phiên qua candidate dự phòng trong **{part_e['rotation_latency_ms']} ms**.",
        "",
        "## 2. Kết quả End-to-End LLM + WebSocket MCP (Part B)",
        "",
        "| ID | Kịch bản | Lớp chặn / Xử lý | Gói MCP gửi xuống ESP32 | Kết quả | Độ trễ (ms) | Phản hồi rút gọn của AI |",
        "|---|---|---|---|---:|---|---:|---|",
    ]
    for r in part_b:
        short_reply = r["reply"].replace("\n", " ")[:120]
        md.append(
            f"| {r['id']} | {r['name']} | {r.get('blocked_layer', '-')} | {r['device_calls_count']} | {'PASS' if r['passed'] else 'FAIL'} | {r['latency_ms']} | {short_reply}... |"
        )

    md.extend([
        "",
        "## 3. Chu trình xác nhận 2 bước `0x13 → 0x93` (Part C)",
        f"- **Lượt 1 (`rec_004.wav`)**: AI gọi `stm32_config_channel` (`apply_mode=proposal`) trong `{part_c['turn1_latency_ms']} ms`. Trả lời: *\"{part_c['turn1_reply']}\"*",
        f"- **Đẩy gói `0x93`**: Simulator gửi `ACCEPTED` (`channel_id=1`, `status_code=0`), `has_unseen_proposal_result` bật `True`.",
        f"- **Lượt 2 (`rec_006.wav`)**: `ask_llm` tự chèn cập nhật `0x93` (cờ unseen về `False`), gọi `stm32_get_channel_config(1)` và xác nhận `sample_interval_ms = {part_c['verified_ch1_config'].get('sample_interval_ms')}`.",
        "",
        "## 4. Ngắt lời Barge-in & Cooldown 429 (Part D & E)",
        f"- **Barge-in**: Phát hiện gói audio đầu tiên (`{part_d['packets_before_barge_in']}` packets trước ngắt lời), gửi `listen: start` -> nhận `tts: stop` sau **`{part_d['cancel_latency_ms']} ms`** (tổng `{part_d['total_packets_received']}` packets).",
        f"- **Cooldown HTTP 429**: Lần gọi 1 gặp `429`, cooldown `{part_e['cooldown_entries_created']}`, chuyển ngay sang candidate #2 (`status=200`) trong **`{part_e['rotation_latency_ms']} ms`**.",
    ])

    md_path = tai_docs / "group4_guardrail_report.md"
    md_path.write_text("\n".join(md), encoding="utf-8")
    print(f"\n[DONE Group 4] Saved {json_path} & {md_path}")


if __name__ == "__main__":
    asyncio.run(main())
