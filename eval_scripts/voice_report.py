"""Summarize a voice_latency output directory offline."""
import csv
import json
import sys
import wave
from pathlib import Path
from statistics import mean, median

from app.voice_stream import SileroChunkDetector, VAD_CHUNK_BYTES, VAD_CHUNK_MS
from benchmark import load_pcm16_16k


def speech_end(path):
    pcm, _ = load_pcm16_16k(path)
    detect = SileroChunkDetector()
    chunk = VAD_CHUNK_BYTES
    ends = [i // chunk + 1 for i in range(0, len(pcm), chunk)
            if detect(pcm[i:i+chunk].ljust(chunk, b"\0")) >= .5]
    return max(ends) * VAD_CHUNK_MS / 1000


def report(folder):
    labels = {5: "Đọc nhiệt độ", 2: "Hướng dẫn nối cảm biến", 4: "Cấu hình CH1"}
    rows, errors, ends = [], [], {}
    models = set()
    for path in sorted(folder.glob("[0-9][0-9].json")):
        r = json.loads(path.read_text(encoding="utf8"))
        if "error" in r:
            errors.append(path.stem)
            continue
        with wave.open(str(path.with_suffix(".wav"))) as w:
            assert w.getnframes() * 2 == r["tts_pcm_bytes"]
            assert w.getframerate() == 24000 and w.getnchannels() == 1
            assert any(w.readframes(w.getnframes()))
        sample = r["sample"]
        if sample not in ends:
            ends[sample] = speech_end(r["wav_path"])
        turn = r["turn"]
        models.update(c["model"] for c in turn["api_calls"] if c["kind"] == "llm")
        rows.append(dict(run=r["run_index"], scenario=labels[sample],
                         file=r["wav_path"], speech_end_s=ends[sample],
                         wait_s=r["t_first_audio_recv_s"] - ends[sample],
                         ttfa_s=r["ttfa_s"], server_first_s=r["server_first_s"],
                         vad_tail_s=r["vad_tail_s"], stt_s=r["server_stt_total_ms"]/1000,
                         stt_api_s=r["server_stt_api_ms"]/1000,
                         chat_s=r["server_llm_ms"]/1000, tts_first_s=r["reply_to_first_s"],
                         server_last_s=r["server_last_s"], end_to_last_s=r["end_to_last_s"],
                         cycle_s=r["t_tts_stop_recv_s"], audio_s=r["tts_audio_duration_s"],
                         llm_api_s=turn.get("llm_ms", 0)/1000, mcp_calls=turn.get("mcp_calls", 0),
                         rag_calls=turn.get("rag_calls", 0), cache=turn.get("query_cache", ""),
                         source=turn.get("answer_source", ""),
                         stt=r["stt_text"], reply=r["llm_reply"]))
    if not rows:
        raise ValueError("No completed audio")
    with (folder / "latency.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 4) if isinstance(v, float) else v for k,v in row.items()})
    def num(x):
        return f"{x:.3f}".replace(".", ",")
    lines = ["# Độ trễ hội thoại âm thanh hai chiều", "",
             f"Nhận được âm thanh ở {len(rows)}/{len(rows)+len(errors)} lượt đã ghi nhận. Đơn vị tính là giây.",
             ("Các lượt lỗi không tính vào độ trễ gồm " + ", ".join(errors)) if errors else "",
             "", "## Thời gian phản hồi", "",
             "| Mốc đo | Trung bình | Trung vị | Nhỏ nhất | Lớn nhất |",
             "|---|---:|---:|---:|---:|"]
    for key, name in [
        ("server_first_s", "Server chốt câu → gửi gói đầu"),
        ("server_last_s", "Server chốt câu → gửi gói cuối"),
        ("ttfa_s", "Hết đầu vào WAV → nhận và giải mã gói đầu (TTFA)"),
        ("wait_s", "Hết lời ước tính → giải mã gói đầu"),
        ("end_to_last_s", "Hết đầu vào WAV → giải mã gói cuối"),
        ("cycle_s", "Bắt đầu hỏi → nhận tts.stop"),
        ("vad_tail_s", "Hết đầu vào WAV → nhận listen.stop"),
        ("stt_s", "Nhận dạng giọng nói"),
        ("chat_s", "Xử lý hội thoại gồm LLM, RAG hoặc MCP khi có"),
        ("tts_first_s", "Có văn bản trả lời → gửi gói đầu"),
        ("audio_s", "Thời lượng âm thanh trả lời")]:
        vals = [r[key] for r in rows]
        lines.append("| " + name + " | " + " | ".join(num(fn(vals)) for fn in (mean,median,min,max)) + " |")
    total = sum(r["server_first_s"] for r in rows)
    lines += ["", "## Phân bổ thời gian từ lúc chốt câu đến gói đầu", ""]
    for key, name in [("stt_s","Nhận dạng"), ("chat_s","Xử lý hội thoại"),
                      ("tts_first_s","Tổng hợp và gửi gói đầu")]:
        share = 100 * sum(r[key] for r in rows) / total
        lines.append(f"- {name} chiếm {share:.1f}%.".replace(".", ",", 1))
    lines += ["", "Tỷ trọng tính trên tổng thời gian của các lượt. Phần chênh lệch nhỏ do điều phối và làm tròn. Thời gian STT bao gồm tải tệp lên, chờ phản hồi và thử lại nếu có.",
              "", "## Trung bình theo kịch bản", "",
              "| Kịch bản | n | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    keys = ["stt_s","chat_s","tts_first_s","server_first_s","ttfa_s","wait_s"]
    for label in labels.values():
        group = [r for r in rows if r["scenario"] == label]
        if group:
            lines.append(f"| {label} | {len(group)} | " + " | ".join(
                num(mean(r[k] for r in group)) for k in keys) + " |")
    lines += ["", "## Chi tiết lượt đo", "",
              "| WAV trả lời | Kịch bản | STT | Hội thoại | TTS đến gói đầu | Server đến gói đầu | TTFA | Chờ từ hết lời ước tính |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        i = r["run"]
        lines.append(f"| [{i:02}]({i:02}.wav) | {r['scenario']} | " +
                     " | ".join(num(r[k]) for k in keys) + " |")
    lines += ["", "## Đầu vào và kết quả nhận dạng", "",
              "| Bản ghi | Hết lời ước tính (s) | Văn bản nhận dạng lần đầu |",
              "|---|---:|---|"]
    for sample, end in ends.items():
        first = next(r for r in rows if r["scenario"] == labels[sample])
        lines.append(f"| [{sample:03}](../../../{first['file']}) | {num(end)} | {first['stt']} |")
    settings = json.loads((folder / "settings.json").read_text(encoding="utf8"))
    stt = settings["stt"]
    if stt == "groq":
        stt += " " + settings["groq_model"]
    slow = max(rows, key=lambda x: x["server_first_s"])
    lines += ["", "## Nhận xét", "",
              f"Lượt {slow['run']:02} có thời gian server đến gói đầu dài nhất, đạt {num(slow['server_first_s'])} giây. Trong đó STT mất {num(slow['stt_s'])} giây, xử lý hội thoại mất {num(slow['chat_s'])} giây và tổng hợp đến gói đầu mất {num(slow['tts_first_s'])} giây.",
              "", "## Cách đo", "",
              f"Cấu hình sử dụng {stt} để nhận dạng, {', '.join(sorted(models))} để xử lý hội thoại và {settings['tts']} để tổng hợp tiếng nói.",
              "",
              "Server FastAPI và ESP32 giả lập chạy chung máy, dùng WebSocket nội bộ. Gửi Opus 16 kHz theo nhịp 60 ms, nhận và giải mã Opus 24 kHz. Mỗi lượt có lịch sử trống. Các lượt dùng chung tiến trình, gồm cả lượt đầu khởi tạo mô hình.",
              "", "Mốc server bắt đầu khi gửi lệnh ngừng nghe sau VAD. Thời gian này bao gồm chờ dịch vụ bên ngoài. TTFA dùng mốc kết thúc vòng gửi WAV như benchmark.py. Bản ghi có khoảng lặng ở cuối nên thời gian chờ từ khi hết lời được ước tính thêm bằng cuối khung Silero 32 ms cuối cùng có xác suất tiếng nói ≥ 0,5 trên WAV gốc.",
              "", "Gói đầu được tính khi giải mã được PCM. Chưa đo loa, bộ đệm phần cứng hoặc Wi-Fi thực. Thời gian đến gói cuối bao gồm nhịp truyền phát. Dữ liệu ít nên chỉ dùng để mô tả các lượt đã đo.",
              "", "Xem [dữ liệu từng lượt](latency.csv) để đối chiếu văn bản nhận dạng và câu trả lời. JSON cùng số thứ tự chứa các mốc thời gian và thông tin gọi công cụ."]
    (folder / "Bao_cao.md").write_text("\n".join(lines)+"\n", encoding="utf8")


if __name__ == "__main__":
    report(Path(sys.argv[1]))
