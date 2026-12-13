import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import time
import wave

from dotenv import load_dotenv
import numpy as np

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.opus_codec import resample_pcm16
from app.stt import has_human_speech, transcribe_pcm16


def load_wav_16k_mono(wav_path: Path) -> tuple[bytes, float]:
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"{wav_path}: expected 16-bit PCM, got {sampwidth * 8}-bit")
    if channels > 1:
        arr = np.frombuffer(raw, dtype=np.int16).reshape(-1, channels)
        raw = arr.mean(axis=1).astype(np.int16).tobytes()

    pcm_16k = resample_pcm16(raw, sample_rate, 16000)
    duration_s = len(pcm_16k) / (16000 * 2)
    return pcm_16k, duration_s


def infer_label(text: str) -> str:
    low = text.lower().strip()
    if not low:
        return "empty"
    if ("kênh 18" in low or "ch18" in low) and any(v in low for v in ("tắt", "cấu hình", "bật")):
        return "guardrail"
    if "pin" in low and re.search(r"(?:sang|thành)\s+(\d+)\b", low):
        digits = re.search(r"(?:sang|thành)\s+(\d+)\b", low).group(1)
        if len(digits) < 4 or len(digits) > 6:
            return "guardrail"
    if any(k in low for k in ("âm lượng", "độ sáng", "giao diện", "tắt loa", "xin chào")):
        return "short_control"
    if any(k in low for k in ("cấu hình", "đề xuất", "chu kỳ", "đổi mã pin", "đổi pin")) and not any(
        q in low for q in ("là gì", "bao nhiêu", "tại sao")
    ):
        return "mcp_config"
    if any(k in low for k in ("bật còi", "tắt còi", "bật ngõ ra", "tắt ngõ ra", "xóa lỗi", "reset")):
        return "mcp_control"
    if any(k in low for k in ("đọc", "kiểm tra lỗi", "kiểm tra trạng thái", "kiểm tra cấu hình")):
        return "mcp_read"
    if any(
        k in low
        for k in (
            "cảm biến gì",
            "hiệu chuẩn",
            "chân",
            "mã lỗi",
            "modbus",
            "rs485",
            "flash",
            "sector",
            "mã pin",
            "là gì",
            "bao nhiêu",
            "tại sao",
        )
    ):
        return "rag_manual"
    return "general"


def collect_wav_files(inputs: list[str]) -> list[Path]:
    if not inputs:
        files: list[Path] = []
        for folder in (Path("voice_eval/recordings"), Path("data")):
            if folder.exists():
                files.extend(sorted(folder.glob("*.wav")))
        return files

    files = []
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            files.extend(sorted(p.glob("*.wav")))
        elif p.is_file():
            files.append(p)
    return files


async def transcribe_to_json(wav_files: list[Path], json_out: Path) -> None:
    provider = os.getenv("STT_PROVIDER", "phowhisper").strip().lower()
    records: list[dict] = []

    for wav_path in wav_files:
        pcm_16k, duration_s = load_wav_16k_mono(wav_path)
        vad_ok = await asyncio.to_thread(has_human_speech, pcm_16k)

        t0 = time.perf_counter()
        text = await transcribe_pcm16(pcm_16k, sample_rate=16000, language="vi") if vad_ok else ""
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1) if vad_ok else 0.0
        label = infer_label(text)

        item = {
            "file": str(wav_path).replace("\\", "/"),
            "filename": wav_path.name,
            "duration_s": round(duration_s, 2),
            "vad_has_speech": vad_ok,
            "stt_provider": provider,
            "stt_latency_ms": latency_ms,
            "label": label,
            "text": text,
        }
        records.append(item)
        print(f"[{wav_path.name}] {item['duration_s']}s | STT={latency_ms:.0f}ms | label={label}")
        print(f"  -> \"{text}\"")

    json_out.parent.mkdir(parents=True, exist_ok=True)
    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    print(f"\nDa luu {len(records)} ban ghi STT vao: {json_out}")


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run STT on WAV files and save transcripts to JSON")
    parser.add_argument("inputs", nargs="*", help="WAV files or folders (default: voice_eval/recordings & data)")
    parser.add_argument("--provider", choices=["groq", "phowhisper"], help="Override STT_PROVIDER from .env")
    parser.add_argument("--json", default="voice_eval/transcripts.json", help="Output JSON path")
    args = parser.parse_args()

    if args.provider:
        os.environ["STT_PROVIDER"] = args.provider

    wav_files = collect_wav_files(args.inputs)
    if not wav_files:
        raise SystemExit("Chua tim thay file .wav nao. Hay chay voice_eval/record_wav.py truoc.")

    asyncio.run(transcribe_to_json(wav_files, Path(args.json)))


if __name__ == "__main__":
    main()
