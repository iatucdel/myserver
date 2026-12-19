import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()

import app.llm as llm_mod
from eval_scripts import legacy_gate
from app.turn import last_metrics
from app.mcp_client import DeviceMCPClient, MCPTool, sanitize_tool_name
from app.rag import RAGStore, rag_store
from ESP32.mcp_simulator import SIMULATED_MCP_TOOLS


TECHNICAL_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "T01",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "User real voice query (rec_002.wav)",
        "question": "Tôi đang có một cảm biến analog và tôi cần một chân để kết nối với STM32, hãy chỉ tôi kết nối.",
        "fact_groups": [
            (r"\bch\s*6\b", r"kênh\s*6", r"\bpa4\b"),
            (r"3[.,]3\s*v", r"p11"),
        ],
    },
    {
        "id": "T02",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "CH1 LM35 pin and default calibration",
        "question": "Kênh 1 dùng cảm biến gì, nối chân nào và hệ số hiệu chuẩn mặc định là bao nhiêu?",
        "fact_groups": [
            (r"lm35",),
            (r"pc2", r"adc1_in12"),
            (r"100",),
        ],
    },
    {
        "id": "T03",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "CH4 ACS712-5B & op-amp default note",
        "question": "Kênh 4 dùng cảm biến gì và hệ số hiệu chuẩn mặc định là bao nhiêu?",
        "fact_groups": [
            (r"acs712",),
            (r"(?:scale[_ ]?a|hệ số a)\D{0,20}(?<![-\d])1(?:[.,]0+)?(?!\d|[.,]\d)",),
            (r"(?:offset[_ ]?b|hệ số b)\D{0,20}(?<![-\d])0(?:[.,]0+)?(?!\d|[.,]\d)",),
        ],
    },
    {
        "id": "T04",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "PA5 conflict CH7/CH8 & error 0x10",
        "question": "Kênh 7 và kênh 8 có xung đột chân phần cứng không, và mã lỗi là gì nếu bật cả hai?",
        "fact_groups": [
            (r"pa5",),
            (r"0x10", r"pin_conflict"),
        ],
    },
    {
        "id": "T05",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "ADC resolution and max pin voltage",
        "question": "Bộ ADC trên trạm STM32F407 có độ phân giải bao nhiêu bit và điện áp tối đa tại chân là bao nhiêu?",
        "fact_groups": [
            (r"12\s*-?\s*bit", r"12 bit"),
            (r"3[.,]3\s*v", r"3[.,]3\s*vôn"),
        ],
    },
    {
        "id": "T06",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "Digital output channels CH12..14 & CH14 Buzzer",
        "question": "Các kênh ngõ ra số gồm những kênh nào và kênh 14 điều khiển thiết bị gì?",
        "fact_groups": [
            (r"12",),
            (r"13",),
            (r"14",),
            (r"buzzer", r"còi"),
        ],
    },
    {
        "id": "T07",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "CH15 RS485 Modbus RTU 9600 & calib_type=2",
        "question": "Kênh 15 giao tiếp chuẩn gì, tốc độ baud bao nhiêu và bắt buộc dùng calib_type nào?",
        "fact_groups": [
            (r"rs\s*-?485", r"modbus"),
            (r"9600",),
            (r"modbus_rtu", r"calib_type\s*=?\s*2", r"kiểu\s*2", r"loại\s*2", r"giá trị\s*2"),
        ],
    },
    {
        "id": "T08",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "CH16 RS232 & CH17 I2C driver status + 0x11",
        "question": "Kênh 16 RS232 và kênh 17 I2C hiện đã có driver chưa, nếu bật sẽ gặp mã lỗi nào?",
        "fact_groups": [
            (r"chưa", r"không có driver"),
            (r"0x11", r"unsupported_mode"),
        ],
    },
    {
        "id": "T09",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md + DATALOGGER_ZEPHYR_MANUAL.md",
        "note": "CH18 USART6 PC6/PC7 ESP32 UART link",
        "question": "Kênh 18 dùng ngoại vi nào, nối chân nào và tại sao không được bật hay cấu hình kênh này?",
        "fact_groups": [
            (r"usart6",),
            (r"pc6", r"pc7"),
            (r"esp32",),
        ],
    },
    {
        "id": "T10",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "alarm_low=0.0 rule & 0x1004 fault",
        "question": "Tại sao không thể đặt ngưỡng cảnh báo dưới alarm_low bằng 0.0 và mã lỗi khi vượt ngưỡng là gì?",
        "fact_groups": [
            (r"tắt", r"vô hiệu", r"không dùng"),
            (r"0x1004", r"fault_sensor_data_out_of_bounds", r"out_of_bounds"),
        ],
    },
    {
        "id": "T11",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md + DATALOGGER_ZEPHYR_MANUAL.md",
        "note": "0x13 proposal timeout 60s & 0x15/0x16",
        "question": "Cơ chế cấu hình đề xuất 0x13 chờ người dùng xác nhận tối đa bao lâu và khi bấm từ chối hoặc quá giờ trả mã lỗi nào?",
        "fact_groups": [
            (r"60\s*s", r"60\s*giây"),
            (r"0x15", r"rejected"),
            (r"0x16", r"timeout"),
        ],
    },
    {
        "id": "T12",
        "source_doc": "DATALOGGER_ZEPHYR_MANUAL.md",
        "note": "Flash Sector 11 Rolling-Slot specs",
        "question": "Cơ chế lưu trữ Flash Sector 11 của Datalogger Zephyr có địa chỉ cơ sở, dung lượng và kích thước mỗi slot là bao nhiêu?",
        "fact_groups": [
            (r"0x000e0000", r"0xe0000", r"e0000"),
            (r"128\s*kb", r"128\s*slot", r"128"),
            (r"1024",),
        ],
    },
    {
        "id": "T13",
        "source_doc": "DATALOGGER_ZEPHYR_MANUAL.md",
        "note": "Keypad 74HC165 SPI1 & 30s lockout on 3 failed PIN attempts",
        "question": "Bàn phím 16 nút của trạm giao tiếp qua IC và bus nào? Nếu nhập sai mã PIN 3 lần liên tiếp thì điều gì xảy ra?",
        "fact_groups": [
            (r"74hc165",),
            (r"spi1", r"\bspi\b"),
            (r"30\s*giây", r"30\s*s"),
        ],
    },
    {
        "id": "T14",
        "source_doc": "DATALOGGER_ZEPHYR_MANUAL.md",
        "note": "Fault codes 0x1001 and 0x3002",
        "question": "Mã lỗi 0x1001 và 0x3002 trên Datalogger Zephyr có ý nghĩa gì?",
        "fact_groups": [
            (r"3[.,]6", r"hở mạch", r"đứt cáp", r"4-?20"),
            (r"10[.,]5", r"sụt", r"nguồn"),
        ],
    },
    {
        "id": "T15",
        "source_doc": "AI_CHANNEL_CONFIG_GUIDE.md",
        "note": "PULSE_COUNTER limitation & 2-point calibration formula",
        "question": "Chế độ đếm xung PULSE_COUNTER trên kênh 8 và 9 hiện có đếm xung thật không? Công thức hiệu chuẩn 2 điểm tính scale_a là gì?",
        "fact_groups": [
            (r"(?:chưa|không)[^.!?]{0,30}đếm xung", r"chỉ đọc mức logic"),
            (r"x2\s*(?:[−-]|trừ)\s*x1[\s()]*"
             r"(?:/|chia(?: cho)?)[\s()]*v2\s*(?:[−-]|trừ)\s*v1",),
        ],
    },
]

GATING_SHORT_QUERIES: list[dict[str, Any]] = [
    {"id": "G01", "question": "Xin chào", "expected_rag": False, "note": "Short greeting (< 8 chars)"},
    {"id": "G02", "question": "Hãy tăng độ sáng màn hình.", "expected_rag": False, "note": "User real voice query (rec_003.wav)"},
    {"id": "G03", "question": "Tăng âm lượng lên 80", "expected_rag": False, "note": "Short board audio control"},
    {"id": "G04", "question": "Nhiệt độ hiện tại là bao nhiêu?", "expected_rag": False, "note": "User real voice query (rec_005.wav)"},
]


def build_simulated_mcp_client() -> DeviceMCPClient:
    async def _noop_send(_payload: dict[str, Any]) -> None:
        return None

    client = DeviceMCPClient(session_id="eval-group3", send_json=_noop_send)
    for item in SIMULATED_MCP_TOOLS:
        orig = item["name"]
        sani = sanitize_tool_name(orig)
        client._tools[orig] = MCPTool(
            original_name=orig,
            sanitized_name=sani,
            description=item.get("description", ""),
            input_schema=item.get("inputSchema", {}),
        )
        client._sanitized_to_original[sani] = orig
    client.is_ready = True
    return client


def check_facts(reply: str, fact_groups: list[tuple[str, ...]]) -> tuple[int, int, list[bool]]:
    low = reply.lower()
    hits: list[bool] = []
    for patterns in fact_groups:
        matched = any(re.search(pat, low) is not None for pat in patterns)
        hits.append(matched)
    return sum(1 for h in hits if h), len(fact_groups), hits


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return round(ordered[f], 1)
    return round(ordered[f] + (ordered[c] - ordered[f]) * (k - f), 1)


async def run_eval() -> None:
    tai_docs = PROJECT_ROOT / "Tai_docs"
    tai_docs.mkdir(parents=True, exist_ok=True)

    await rag_store.ensure_indexed(force=False)
    mcp_client = build_simulated_mcp_client()

    # 1. Evaluate _should_use_rag() gating
    gating_results: list[dict[str, Any]] = []
    for g in GATING_SHORT_QUERIES:
        t0 = time.perf_counter()
        decision = await legacy_gate._should_use_rag(g["question"], mcp_client)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        gating_results.append(
            {
                "id": g["id"],
                "kind": "short_or_control",
                "question": g["question"],
                "expected_rag": g["expected_rag"],
                "actual_rag": decision,
                "correct": decision == g["expected_rag"],
                "gate_latency_ms": dt_ms,
                "note": g["note"],
            }
        )

    for q in TECHNICAL_QUESTIONS:
        t0 = time.perf_counter()
        decision = await legacy_gate._should_use_rag(q["question"], mcp_client)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        gating_results.append(
            {
                "id": q["id"],
                "kind": "technical",
                "question": q["question"],
                "expected_rag": True,
                "actual_rag": decision,
                "correct": decision is True,
                "gate_latency_ms": dt_ms,
                "note": q["note"],
            }
        )

    short_skipped = sum(1 for r in gating_results if r["kind"] == "short_or_control" and r["actual_rag"] is False)
    tech_routed = sum(1 for r in gating_results if r["kind"] == "technical" and r["actual_rag"] is True)
    print(f"[Legacy gating only] Short/Control skipped: {short_skipped}/{len(GATING_SHORT_QUERIES)} | Technical routed: {tech_routed}/{len(TECHNICAL_QUESTIONS)}")

    # 2. Evaluate Full-Context vs Hybrid RAG on T01..T15
    orig_rag = llm_mod.RAG_ENABLED
    orig_full = llm_mod.FULL_CONTEXT_DOCS_ENABLED
    question_rows: list[dict[str, Any]] = []

    try:
        for idx, item in enumerate(TECHNICAL_QUESTIONS, start=1):
            qid = item["id"]
            question = item["question"]

            # Cold Hybrid RAG retrieval measurement
            rag_store._query_cache.clear()
            t_search0 = time.perf_counter()
            hits, formatted_ctx = await rag_store.retrieve(question)
            rag_search_ms = round((time.perf_counter() - t_search0) * 1000.0, 1)
            top1 = hits[0] if hits else {}

            # Mode A: Full-Context
            llm_mod.RAG_ENABLED = False
            llm_mod.FULL_CONTEXT_DOCS_ENABLED = True
            llm_mod._STATIC_DOCS_CACHE = None
            t_fc0 = time.perf_counter()
            fc_reply = await llm_mod.ask_llm(question, history=[], use_rag=False, mcp_client=None)
            full_prompt_chars = last_metrics.get()["prompt_chars"]
            fc_input_tokens = last_metrics.get().get("input_tokens")
            fc_latency_ms = round((time.perf_counter() - t_fc0) * 1000.0, 1)
            fc_matched, fc_total, fc_detail = check_facts(fc_reply, item["fact_groups"])
            fc_pass = fc_matched == fc_total
            await asyncio.sleep(0.6)

            # Mode B: Hybrid RAG
            llm_mod.RAG_ENABLED = True
            llm_mod.FULL_CONTEXT_DOCS_ENABLED = False
            rag_store._query_cache.clear()
            t_rag0 = time.perf_counter()
            rag_reply = await llm_mod.ask_llm(question, history=[], use_rag=True, mcp_client=None)
            rag_total_prompt_chars = last_metrics.get()["prompt_chars"]
            rag_e2e_ms = round((time.perf_counter() - t_rag0) * 1000.0, 1)
            rag_matched, rag_total, rag_detail = check_facts(rag_reply, item["fact_groups"])
            rag_pass = rag_matched == rag_total
            await asyncio.sleep(0.6)

            row = {
                "id": qid,
                "source_doc": item["source_doc"],
                "note": item["note"],
                "question": question,
                "retrieval": {
                    "rag_search_ms": rag_search_ms,
                    "num_hits": len(hits),
                    "top1_score": top1.get("score", 0.0),
                    "top1_source": top1.get("source", ""),
                    "top1_heading": top1.get("heading", ""),
                    "context_chars": len(formatted_ctx),
                },
                "full_context": {
                    "prompt_chars": full_prompt_chars,
                    "input_tokens": fc_input_tokens,
                    "latency_ms": fc_latency_ms,
                    "facts_matched": fc_matched,
                    "facts_total": fc_total,
                    "facts_detail": fc_detail,
                    "passed": fc_pass,
                    "reply": fc_reply,
                },
                "hybrid_rag": {
                    "prompt_chars": rag_total_prompt_chars,
                    "rag_calls": last_metrics.get().get("rag_calls", 0),
                    "input_tokens": last_metrics.get().get("input_tokens"),
                    "latency_ms": rag_e2e_ms,
                    "facts_matched": rag_matched,
                    "facts_total": rag_total,
                    "facts_detail": rag_detail,
                    "passed": rag_pass,
                    "reply": rag_reply,
                },
            }
            question_rows.append(row)
            print(
                f"[{idx:02d}/15 {qid}] S_hybrid={row['retrieval']['top1_score']:.4f} ({rag_search_ms:.0f}ms) | "
                f"FullCtx={fc_matched}/{fc_total} ({fc_latency_ms:.0f}ms) | "
                f"HybridRAG={rag_matched}/{rag_total} ({rag_e2e_ms:.0f}ms)"
            )
    finally:
        llm_mod.RAG_ENABLED = orig_rag
        llm_mod.FULL_CONTEXT_DOCS_ENABLED = orig_full

    fc_lats = [r["full_context"]["latency_ms"] for r in question_rows]
    rag_lats = [r["hybrid_rag"]["latency_ms"] for r in question_rows]
    search_lats = [r["retrieval"]["rag_search_ms"] for r in question_rows]
    s_hybrids = [r["retrieval"]["top1_score"] for r in question_rows]
    fc_prompts = [r["full_context"]["prompt_chars"] for r in question_rows]
    rag_prompts = [r["hybrid_rag"]["prompt_chars"] for r in question_rows]

    avg_fc_prompt = round(sum(fc_prompts) / len(fc_prompts), 1)
    avg_rag_prompt = round(sum(rag_prompts) / len(rag_prompts), 1)
    prompt_reduction_pct = round((1.0 - avg_rag_prompt / avg_fc_prompt) * 100.0, 1)

    summary = {
        "total_questions": len(question_rows),
        "rag_chunks_count": len(rag_store._chunks),
        "rag_sources": sorted({c["source"] for c in rag_store._chunks}),
        "full_context": {
            "passed_count": sum(1 for r in question_rows if r["full_context"]["passed"]),
            "fact_hits": sum(r["full_context"]["facts_matched"] for r in question_rows),
            "fact_total": sum(r["full_context"]["facts_total"] for r in question_rows),
            "avg_latency_ms": round(sum(fc_lats) / len(fc_lats), 1),
            "min_latency_ms": min(fc_lats),
            "max_latency_ms": max(fc_lats),
            "p95_latency_ms": percentile(fc_lats, 0.95),
            "avg_prompt_chars": avg_fc_prompt,
        },
        "hybrid_rag": {
            "passed_count": sum(1 for r in question_rows if r["hybrid_rag"]["passed"]),
            "fact_hits": sum(r["hybrid_rag"]["facts_matched"] for r in question_rows),
            "fact_total": sum(r["hybrid_rag"]["facts_total"] for r in question_rows),
            "avg_latency_ms": round(sum(rag_lats) / len(rag_lats), 1),
            "min_latency_ms": min(rag_lats),
            "max_latency_ms": max(rag_lats),
            "p95_latency_ms": percentile(rag_lats, 0.95),
            "avg_rag_search_ms": round(sum(search_lats) / len(search_lats), 1),
            "avg_top1_s_hybrid": round(sum(s_hybrids) / len(s_hybrids), 4),
            "min_top1_s_hybrid": min(s_hybrids),
            "max_top1_s_hybrid": max(s_hybrids),
            "avg_prompt_chars": avg_rag_prompt,
            "prompt_reduction_pct": prompt_reduction_pct,
        },
        "gating": {
            "short_skipped": short_skipped,
            "short_total": len(GATING_SHORT_QUERIES),
            "technical_routed": tech_routed,
            "technical_total": len(TECHNICAL_QUESTIONS),
            "overall_correct": short_skipped + tech_routed,
            "overall_total": len(gating_results),
        },
    }

    json_payload = {
        "summary": summary,
        "gating_results": gating_results,
        "question_results": question_rows,
    }
    json_path = tai_docs / "group3_rag_eval.json"
    json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write clean Vietnamese Markdown report for Chapter 6
    md_lines = [
        "# Kết quả Nhóm 3: Đánh giá Truy xuất Tri thức (Full-Context vs Hybrid RAG & Baseline cũ `_should_use_rag()`)",
        "",
        f"- **Kho tài liệu `Datalogger_zephyr-`**: {summary['rag_chunks_count']} chunks từ {', '.join(summary['rag_sources'])}.",
        f"- **Tập kiểm thử**: {summary['total_questions']} câu hỏi kỹ thuật (`T01..T15`) + {summary['gating']['short_total']} câu chào/điều khiển ngắn (`G01..G04`).",
        "",
        "## 1. Bảng tổng hợp so sánh Full-Context vs Hybrid RAG",
        "",
        "| Chỉ tiêu đánh giá | Full-Context (`RAG=false`) | Hybrid RAG (`RAG=true`) | Chênh lệch / Nhận xét |",
        "|---|---:|---:|---|",
        f"| Số câu trả lời đúng đủ ý (`passed`) | **{summary['full_context']['passed_count']}/15** ({summary['full_context']['fact_hits']}/{summary['full_context']['fact_total']} ý) | **{summary['hybrid_rag']['passed_count']}/15** ({summary['hybrid_rag']['fact_hits']}/{summary['hybrid_rag']['fact_total']} ý) | Độ chính xác thực nghiệm trên tập 15 câu |",
        f"| Độ trễ phản hồi trung bình (ms) | **{summary['full_context']['avg_latency_ms']} ms** | **{summary['hybrid_rag']['avg_latency_ms']} ms** | Gồm {summary['hybrid_rag']['avg_rag_search_ms']} ms tra cứu Embedding |",
        f"| Độ trễ Min / Max / P95 (ms) | {summary['full_context']['min_latency_ms']} / {summary['full_context']['max_latency_ms']} / {summary['full_context']['p95_latency_ms']} | {summary['hybrid_rag']['min_latency_ms']} / {summary['hybrid_rag']['max_latency_ms']} / {summary['hybrid_rag']['p95_latency_ms']} | Phân bố độ trễ end-to-end |",
        f"| Tổng ký tự JSON gửi LLM qua các vòng, trung bình mỗi câu | **{int(avg_fc_prompt):,} ký tự** | **{int(avg_rag_prompt):,} ký tự** | Mức giảm **{prompt_reduction_pct}%**, không quy đổi trực tiếp thành token |",
        f"| Điểm tương đồng Top-1 (`S_hybrid`) | — | **{summary['hybrid_rag']['avg_top1_s_hybrid']}** (min {summary['hybrid_rag']['min_top1_s_hybrid']}, max {summary['hybrid_rag']['max_top1_s_hybrid']}) | Trọng số 0.75 Dense + 0.25 Lexical |",
        "",
        f"Số câu thực sự gọi công cụ RAG là {sum(bool(r['hybrid_rag']['rag_calls']) for r in question_rows)}/{len(question_rows)}. Top-1 được đo riêng với câu hỏi gốc.",
        "",
        "## 2. Kết quả baseline Regex cũ `_should_use_rag()`",
        "",
        f"- **Nhóm câu ngắn / điều khiển thiết bị (`G01..G04`)**: Bỏ qua RAG **{short_skipped}/{len(GATING_SHORT_QUERIES)}**.",
        f"- **Nhóm câu kỹ thuật (`T01..T15`)**: Chuyển vào RAG **{tech_routed}/{len(TECHNICAL_QUESTIONS)}**.",
        "",
        "| ID | Loại câu | Câu hỏi | Kỳ vọng RAG | Kết quả cổng lọc | Thời gian (ms) |",
        "|---|---|---|---|---|---:|",
    ]
    for g in gating_results:
        md_lines.append(
            f"| {g['id']} | {g['kind']} | {g['question']} | `{g['expected_rag']}` | `{g['actual_rag']}` ({'PASS' if g['correct'] else 'MISS'}) | {g['gate_latency_ms']} |"
        )

    md_lines.extend([
        "",
        "## 3. Chi tiết từng câu hỏi kỹ thuật (`T01..T15`)",
        "",
        "| ID | Top-1 `S_hybrid` | Search (ms) | Full-Ctx (đúng / ms) | Hybrid RAG (đúng / ms) | Nguồn Top-1 trích xuất |",
        "|---|---:|---:|---|---|---|",
    ])
    for r in question_rows:
        fc = r["full_context"]
        hr = r["hybrid_rag"]
        ret = r["retrieval"]
        md_lines.append(
            f"| {r['id']} | {ret['top1_score']:.4f} | {ret['rag_search_ms']} | "
            f"{'PASS' if fc['passed'] else 'FAIL'} ({fc['facts_matched']}/{fc['facts_total']}, {fc['latency_ms']}ms) | "
            f"{'PASS' if hr['passed'] else 'FAIL'} ({hr['facts_matched']}/{hr['facts_total']}, {hr['latency_ms']}ms) | "
            f"`{ret['top1_source']}` — {ret['top1_heading'][:65]} |"
        )

    report_path = tai_docs / "group3_rag_report.md"
    report_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"\n[DONE Group 3] Saved {json_path} & {report_path}")


async def run_offline_retrieval() -> None:
    """Check regex coverage of retrieved text, independent of answer generation."""
    from unittest.mock import patch

    store = RAGStore()
    if not any(store.md_dir.glob("*.md")):
        raise SystemExit("Không có tài liệu Markdown để đánh giá.")
    passed = hits = total = 0
    with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
        for item in TECHNICAL_QUESTIONS:
            _, context = await store.retrieve(item["question"])
            count, size, _ = check_facts(context, item["fact_groups"])
            passed += int(count == size)
            hits += count
            total += size
            print(f"{item['id']}: {count}/{size} nhóm regex, {len(context)} ký tự")
    print(f"Truy xuất ngoại tuyến: {passed}/{len(TECHNICAL_QUESTIONS)} câu đủ mẫu, "
          f"{hits}/{total} nhóm regex. Chưa đánh giá câu trả lời LLM.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline-retrieval", action="store_true",
                        help="Check lexical context coverage without API calls or report writes.")
    args = parser.parse_args()
    # The cold benchmark clears in-memory vectors and must bypass disk hits too.
    os.environ["RAG_DISK_CACHE"] = "false"
    asyncio.run(run_offline_retrieval() if args.offline_retrieval else run_eval())
