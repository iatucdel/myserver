import argparse
import asyncio
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import os
import socket
import time
import wave
import httpx
import numpy as np
import uvicorn

import app.opus_codec as codec_mod
import app.stt as stt_mod
import app.tts as tts_mod
import app.ws_server as ws_mod
from app.main import create_app
from app.opus_codec import resample_pcm16
from ESP32.mcp_simulator import ESP32MCPSimulator
from ESP32.ws_client import ESP32WSClient


@dataclass
class RunMetrics:
    run_index: int
    wav_path: str
    wav_duration_s: float
    speech_frames_sent: int
    tail_silence_frames_sent: int
    stt_text: str
    llm_reply: str
    tts_opus_packets: int
    tts_pcm_bytes: int
    tts_audio_duration_s: float

    # Client wall-clock milestones relative to t0 (listen start)
    t_speech_end_s: float
    t_vad_stop_s: float
    t_stt_recv_s: float
    t_tts_start_recv_s: float
    t_llm_recv_s: float
    t_first_audio_recv_s: float | None
    t_last_audio_recv_s: float | None
    t_tts_stop_recv_s: float

    # Client CPU timings
    client_opus_encode_ms: float
    client_opus_decode_ms: float

    # Server instrumented timings
    server_opus_decode_ms: float
    server_vad_cpu_ms: float
    server_stt_gate_ms: float
    server_stt_api_ms: float
    server_stt_total_ms: float
    server_llm_ms: float
    server_tts_api_ms: float
    server_tts_opus_encode_ms: float
    server_tts_total_synth_ms: float
    server_tts_stream_ms: float

    @property
    def vad_tail_wait_s(self) -> float:
        return self.t_vad_stop_s - self.t_speech_end_s

    @property
    def post_vad_to_first_audio_s(self) -> float | None:
        if self.t_first_audio_recv_s is None:
            return None
        return self.t_first_audio_recv_s - self.t_vad_stop_s

    @property
    def post_speech_to_first_audio_s(self) -> float | None:
        if self.t_first_audio_recv_s is None:
            return None
        return self.t_first_audio_recv_s - self.t_speech_end_s

    @property
    def post_speech_to_text_s(self) -> float:
        return self.t_llm_recv_s - self.t_speech_end_s


def load_pcm16_16k(wav_path: str) -> tuple[bytes, float]:
    """Load WAV file, downmix to mono if needed, and resample to 16kHz PCM16."""
    with wave.open(wav_path, "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sampwidth != 2:
        raise ValueError(f"Unsupported sample width {sampwidth * 8}-bit (expected 16-bit PCM)")

    if channels > 1:
        arr = np.frombuffer(raw, dtype=np.int16).reshape(-1, channels)
        raw = arr.mean(axis=1).astype(np.int16).tobytes()

    pcm_16k = resample_pcm16(raw, sample_rate, 16000)
    duration_s = len(pcm_16k) / (16000 * 2)
    return pcm_16k, duration_s


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def instrument_server_pipeline():
    """Wrap real server pipeline functions cleanly to accumulate stage timings per turn."""
    stats: dict[str, float] = {}

    def reset_stats() -> None:
        stats.clear()
        for key in (
            "server_opus_decode_ms",
            "server_vad_cpu_ms",
            "server_stt_gate_ms",
            "server_stt_api_ms",
            "server_stt_total_ms",
            "server_llm_ms",
            "server_tts_api_ms",
            "server_tts_opus_encode_ms",
            "server_tts_total_synth_ms",
            "server_tts_stream_ms",
        ):
            stats[key] = 0.0

    reset_stats()

    orig_dec = ws_mod.OpusDecoder.decode_packet
    orig_vad = ws_mod.DataloggerHostVADSegmenter.process_frame
    orig_gate = stt_mod.has_human_speech
    orig_groq = stt_mod._upload_wav_to_groq
    orig_pho = stt_mod.transcribe_with_phowhisper_sync
    orig_stt = ws_mod.transcribe_pcm16
    orig_llm = ws_mod.chat_with_memory
    orig_tts_pcm = tts_mod.text_to_pcm16
    orig_tts_enc = tts_mod.encode_pcm16_to_opus_packets
    orig_tts_pkts = ws_mod.text_to_opus_packets
    orig_tts_stream = ws_mod.send_opus_audio_stream

    def timed_dec(self, opus_bytes: bytes) -> bytes:
        t0 = time.perf_counter()
        try:
            return orig_dec(self, opus_bytes)
        finally:
            stats["server_opus_decode_ms"] += (time.perf_counter() - t0) * 1000

    def timed_vad(self, frame_pcm: bytes):
        t0 = time.perf_counter()
        try:
            return orig_vad(self, frame_pcm)
        finally:
            stats["server_vad_cpu_ms"] += (time.perf_counter() - t0) * 1000

    def timed_gate(pcm_bytes: bytes) -> bool:
        t0 = time.perf_counter()
        try:
            return orig_gate(pcm_bytes)
        finally:
            stats["server_stt_gate_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_groq(*args, **kwargs) -> str:
        t0 = time.perf_counter()
        try:
            return await orig_groq(*args, **kwargs)
        finally:
            stats["server_stt_api_ms"] += (time.perf_counter() - t0) * 1000

    def timed_pho(*args, **kwargs) -> str:
        t0 = time.perf_counter()
        try:
            return orig_pho(*args, **kwargs)
        finally:
            stats["server_stt_api_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_stt(*args, **kwargs) -> str:
        t0 = time.perf_counter()
        try:
            return await orig_stt(*args, **kwargs)
        finally:
            stats["server_stt_total_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_llm(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return await orig_llm(*args, **kwargs)
        finally:
            stats["server_llm_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_tts_pcm(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return await orig_tts_pcm(*args, **kwargs)
        finally:
            stats["server_tts_api_ms"] += (time.perf_counter() - t0) * 1000

    def timed_tts_enc(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return orig_tts_enc(*args, **kwargs)
        finally:
            stats["server_tts_opus_encode_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_tts_pkts(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return await orig_tts_pkts(*args, **kwargs)
        finally:
            stats["server_tts_total_synth_ms"] += (time.perf_counter() - t0) * 1000

    async def timed_tts_stream(*args, **kwargs) -> bool:
        t0 = time.perf_counter()
        try:
            return await orig_tts_stream(*args, **kwargs)
        finally:
            stats["server_tts_stream_ms"] += (time.perf_counter() - t0) * 1000

    ws_mod.OpusDecoder.decode_packet = timed_dec
    ws_mod.DataloggerHostVADSegmenter.process_frame = timed_vad
    stt_mod.has_human_speech = timed_gate
    stt_mod._upload_wav_to_groq = timed_groq
    stt_mod.transcribe_with_phowhisper_sync = timed_pho
    ws_mod.transcribe_pcm16 = timed_stt
    ws_mod.chat_with_memory = timed_llm
    tts_mod.text_to_pcm16 = timed_tts_pcm
    tts_mod.encode_pcm16_to_opus_packets = timed_tts_enc
    ws_mod.text_to_opus_packets = timed_tts_pkts
    ws_mod.send_opus_audio_stream = timed_tts_stream

    try:
        yield stats, reset_stats
    finally:
        ws_mod.OpusDecoder.decode_packet = orig_dec
        ws_mod.DataloggerHostVADSegmenter.process_frame = orig_vad
        stt_mod.has_human_speech = orig_gate
        stt_mod._upload_wav_to_groq = orig_groq
        stt_mod.transcribe_with_phowhisper_sync = orig_pho
        ws_mod.transcribe_pcm16 = orig_stt
        ws_mod.chat_with_memory = orig_llm
        tts_mod.text_to_pcm16 = orig_tts_pcm
        tts_mod.encode_pcm16_to_opus_packets = orig_tts_enc
        ws_mod.text_to_opus_packets = orig_tts_pkts
        ws_mod.send_opus_audio_stream = orig_tts_stream


async def benchmark_single_run(
    run_idx: int,
    wav_path: str,
    pcm_16k: bytes,
    wav_duration_s: float,
    ws_url: str,
    http_url: str,
    stats: dict[str, float],
    reset_stats,
    realtime: bool = True,
) -> RunMetrics:
    reset_stats()
    client = ESP32WSClient(ws_url=ws_url, device_id=f"BENCH:RUN:{run_idx:02d}")
    mcp_sim = ESP32MCPSimulator(log=lambda _: None)
    loop = asyncio.get_running_loop()
    session_id = None

    client_encode_ms = 0.0
    client_decode_ms = 0.0
    orig_enc = client._encoder.encode_frame
    orig_dec = codec_mod.OpusDecoder.decode_packet

    def timed_client_enc(frame: bytes) -> list[bytes]:
        nonlocal client_encode_ms
        t0 = time.perf_counter()
        try:
            return orig_enc(frame)
        finally:
            client_encode_ms += (time.perf_counter() - t0) * 1000

    client._encoder.encode_frame = timed_client_enc

    orig_client_dec = client._decoder.decode_packet

    def timed_client_dec(pkt: bytes) -> bytes:
        nonlocal client_decode_ms
        t0 = time.perf_counter()
        try:
            return orig_client_dec(pkt)
        finally:
            client_decode_ms += (time.perf_counter() - t0) * 1000

    orig_reset_dec = client.reset_decoder

    def wrapped_reset_dec() -> None:
        nonlocal orig_client_dec
        orig_reset_dec()
        orig_client_dec = client._decoder.decode_packet
        client._decoder.decode_packet = timed_client_dec

    client.reset_decoder = wrapped_reset_dec

    listen_stopped = asyncio.Event()
    turn_done = asyncio.Event()
    timestamps: dict[str, float] = {}
    stt_text = ""
    llm_sentences: list[str] = []
    llm_reply = ""
    listen_reason = ""
    error_msg = ""
    tts_opus_packets = 0
    tts_pcm_bytes = 0
    t0 = 0.0

    def on_msg(msg: dict) -> None:
        nonlocal stt_text, llm_reply, listen_reason, error_msg
        now = time.perf_counter()
        mtype = msg.get("type")
        if mtype == "listen" and msg.get("state") == "stop":
            listen_reason = msg.get("reason", "")
            timestamps["vad_stop"] = now
            listen_stopped.set()
            if listen_reason != "utterance_completed":
                turn_done.set()
        elif mtype == "stt":
            stt_text = msg.get("text", "")
            timestamps["stt"] = now
            if not stt_text:
                turn_done.set()
        elif mtype == "tts":
            st = msg.get("state")
            if st == "start":
                timestamps["tts_start"] = now
            elif st == "sentence_start":
                sent_text = msg.get("text", "")
                if sent_text:
                    llm_sentences.append(sent_text)
                    llm_reply = " ".join(llm_sentences)
                if "llm" not in timestamps:
                    timestamps["llm"] = now
            elif st == "stop":
                timestamps["tts_stop"] = now
                turn_done.set()
        elif mtype == "mcp":
            payload = msg.get("payload")
            if isinstance(payload, dict):
                resp_payload = mcp_sim.handle_request(payload)
                if resp_payload is not None:
                    loop.create_task(client.send_mcp_payload(resp_payload))
        elif mtype == "error":
            error_msg = msg.get("message", "Unknown server error")
            timestamps["tts_stop"] = now
            turn_done.set()

    def on_audio(pcm_bytes: bytes) -> None:
        nonlocal tts_opus_packets, tts_pcm_bytes
        now = time.perf_counter()
        tts_opus_packets += 1
        tts_pcm_bytes += len(pcm_bytes)
        if "first_audio" not in timestamps:
            timestamps["first_audio"] = now
        timestamps["last_audio"] = now

    try:
        ack = await client.connect()
        session_id = ack["session_id"]
        recv_task = asyncio.create_task(client.receive_loop(on_msg, on_audio))

        frame_bytes = 960 * 2  # 60ms @ 16kHz mono
        speech_frames = [
            pcm_16k[off : off + frame_bytes]
            for off in range(0, len(pcm_16k), frame_bytes)
        ]
        silent_frame = b"\x00\x00" * 960

        t0 = time.perf_counter()
        await client.start_listening(mode="auto")

        frame_idx = 0
        speech_sent = 0
        for frame in speech_frames:
            if listen_stopped.is_set():
                break
            await client.send_pcm_frame(frame)
            speech_sent += 1
            frame_idx += 1
            if realtime:
                sleep_s = (t0 + frame_idx * 0.06) - time.perf_counter()
                if sleep_s > 0:
                    await asyncio.sleep(sleep_s)

        timestamps["speech_end"] = time.perf_counter()

        tail_sent = 0
        max_tail_frames = 100  # up to 6s safety cap
        while not listen_stopped.is_set() and tail_sent < max_tail_frames:
            await client.send_pcm_frame(silent_frame)
            tail_sent += 1
            frame_idx += 1
            if realtime:
                sleep_s = (t0 + frame_idx * 0.06) - time.perf_counter()
                if sleep_s > 0:
                    await asyncio.sleep(sleep_s)
            else:
                await asyncio.sleep(0.002)

        await asyncio.wait_for(turn_done.wait(), timeout=180.0)
        if error_msg:
            raise RuntimeError(f"Server pipeline error: {error_msg}")
        if listen_reason != "utterance_completed":
            raise RuntimeError(
                f"Expected utterance_completed, got listen_reason={listen_reason!r}"
            )
        if not stt_text:
            raise RuntimeError("STT returned empty text (no speech detected)")

        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass

        tts_dur_s = tts_pcm_bytes / (client.server_sample_rate * 2)
        return RunMetrics(
            run_index=run_idx,
            wav_path=wav_path,
            wav_duration_s=wav_duration_s,
            speech_frames_sent=speech_sent,
            tail_silence_frames_sent=tail_sent,
            stt_text=stt_text,
            llm_reply=llm_reply,
            tts_opus_packets=tts_opus_packets,
            tts_pcm_bytes=tts_pcm_bytes,
            tts_audio_duration_s=tts_dur_s,
            t_speech_end_s=timestamps["speech_end"] - t0,
            t_vad_stop_s=timestamps["vad_stop"] - t0,
            t_stt_recv_s=timestamps["stt"] - t0,
            t_tts_start_recv_s=timestamps.get("tts_start", timestamps["llm"]) - t0,
            t_llm_recv_s=timestamps["llm"] - t0,
            t_first_audio_recv_s=(
                timestamps["first_audio"] - t0 if "first_audio" in timestamps else None
            ),
            t_last_audio_recv_s=(
                timestamps["last_audio"] - t0 if "last_audio" in timestamps else None
            ),
            t_tts_stop_recv_s=timestamps["tts_stop"] - t0,
            client_opus_encode_ms=client_encode_ms,
            client_opus_decode_ms=client_decode_ms,
            server_opus_decode_ms=stats["server_opus_decode_ms"],
            server_vad_cpu_ms=stats["server_vad_cpu_ms"],
            server_stt_gate_ms=stats["server_stt_gate_ms"],
            server_stt_api_ms=stats["server_stt_api_ms"],
            server_stt_total_ms=stats["server_stt_total_ms"],
            server_llm_ms=stats["server_llm_ms"],
            server_tts_api_ms=stats["server_tts_api_ms"],
            server_tts_opus_encode_ms=stats["server_tts_opus_encode_ms"],
            server_tts_total_synth_ms=stats["server_tts_total_synth_ms"],
            server_tts_stream_ms=stats["server_tts_stream_ms"],
        )
    finally:
        await client.close()
        if session_id:
            async with httpx.AsyncClient() as hc:
                await hc.delete(f"{http_url}/chat/{session_id}")


def print_run_report(m: RunMetrics) -> None:
    print("\n" + "=" * 76)
    print(f"BENCHMARK RUN #{m.run_index} | Audio: {m.wav_path} ({m.wav_duration_s:.2f}s)")
    print("=" * 76)
    print(f"[STT] : {m.stt_text}")
    print(f"[LLM] : {m.llm_reply}")
    print(
        f"[TTS] : {m.tts_opus_packets} Opus frames | {m.tts_audio_duration_s:.2f}s audio "
        f"({m.tts_pcm_bytes} PCM bytes @ 24kHz)"
    )

    server_proc_ms = m.server_stt_total_ms + m.server_llm_ms + m.server_tts_total_synth_ms
    vad_tail_ms = m.vad_tail_wait_s * 1000
    ttfa_s = m.post_speech_to_first_audio_s
    post_vad_s = m.post_vad_to_first_audio_s

    print("\n--- TỔNG HỢP THỜI GIAN TỪNG GIAI ĐOẠN ---")
    print(f"{'Giai đoạn':<44} | {'Thời gian':>10} | {'Tỉ trọng':>8}")
    print("-" * 76)

    def row(label: str, ms: float, base_ms: float | None = None) -> None:
        pct = f"{(ms / base_ms * 100):5.1f}%" if base_ms and base_ms > 0 else "   -  "
        print(f"{label:<44} | {ms:8.1f}ms | {pct:>8}")

    ttfa_ms = (ttfa_s * 1000) if ttfa_s is not None else None
    row("1. Truyền câu hỏi (audio WAV 60ms/frame)", m.t_speech_end_s * 1000)
    row("   ├─ CPU ESP32 Opus Encode (16kHz)", m.client_opus_encode_ms)
    row("   ├─ CPU Server Opus Decode (16kHz)", m.server_opus_decode_ms)
    row("   └─ CPU Server Silero VAD (32ms/chunk)", m.server_vad_cpu_ms)
    row(f"2. Chờ im lặng cuối câu (VAD tail, +{m.tail_silence_frames_sent}f)", vad_tail_ms, ttfa_ms)
    row("3. STT tổng (Groq Whisper)", m.server_stt_total_ms, ttfa_ms)
    row("   ├─ Silero VAD gate pre-check", m.server_stt_gate_ms, ttfa_ms)
    row("   └─ Groq Whisper API + WAV upload", m.server_stt_api_ms, ttfa_ms)
    row("4. LLM suy luận (Gemini)", m.server_llm_ms, ttfa_ms)
    row("5. TTS tổng hợp + nén Opus 24kHz", m.server_tts_total_synth_ms, ttfa_ms)
    tts_provider = os.getenv("TTS_PROVIDER", tts_mod.DEFAULT_TTS_PROVIDER).strip().lower()
    row(f"   ├─ TTS API ({tts_provider})", m.server_tts_api_ms, ttfa_ms)
    row("   └─ Resample + Opus Encode (24kHz)", m.server_tts_opus_encode_ms, ttfa_ms)
    row("6. Truyền phát TTS (Server -> ESP32 60ms)", m.server_tts_stream_ms)
    row("   └─ CPU ESP32 Opus Decode (24kHz)", m.client_opus_decode_ms)

    print("-" * 76)
    print("MỐC THỜI GIAN TỪ ĐẦU PHIÊN (t0 = listen start):")
    print(
        f"  t_speech_end={m.t_speech_end_s:.3f}s -> t_vad_stop={m.t_vad_stop_s:.3f}s "
        f"-> t_stt={m.t_stt_recv_s:.3f}s -> t_llm={m.t_llm_recv_s:.3f}s "
        f"-> t_first_audio={(f'{m.t_first_audio_recv_s:.3f}s' if m.t_first_audio_recv_s is not None else 'N/A')} "
        f"-> t_tts_stop={m.t_tts_stop_recv_s:.3f}s"
    )
    print("MỐC TỔNG HỢP QUAN TRỌNG (CLIENT WALL-CLOCK):")
    print(f"  • Dứt câu hỏi -> Hiện chữ AI (Text Latency)  : {m.post_speech_to_text_s:.3f}s")
    if post_vad_s is not None:
        print(f"  • Server xử lý (VAD chốt -> Phát tiếng đầu)   : {post_vad_s:.3f}s ({server_proc_ms/1000:.3f}s nội bộ)")
    if ttfa_s is not None:
        print(f"  • Dứt câu hỏi -> Bắt đầu phát tiếng (TTFA)     : {ttfa_s:.3f}s")
    print(f"  • Toàn chu trình (Bắt đầu hỏi -> Phát hết câu) : {m.t_tts_stop_recv_s:.3f}s")


def print_summary(runs: list[RunMetrics]) -> None:
    if len(runs) <= 1:
        return
    print("\n" + "=" * 76)
    print(f"TRUNG BÌNH QUA {len(runs)} LẦN CHẠY")
    print("=" * 76)

    def summarize(name: str, values: list[float]) -> None:
        avg = sum(values) / len(values)
        print(f"{name:<44} | avg={avg:6.3f}s | min={min(values):6.3f}s | max={max(values):6.3f}s")

    summarize("VAD tail wait", [r.vad_tail_wait_s for r in runs])
    summarize("STT (Groq Whisper)", [r.server_stt_total_ms / 1000 for r in runs])
    summarize("LLM (Gemini)", [r.server_llm_ms / 1000 for r in runs])
    summarize("TTS synthesis + Opus 24k", [r.server_tts_total_synth_ms / 1000 for r in runs])
    summarize("Dứt câu -> Hiện chữ AI", [r.post_speech_to_text_s for r in runs])
    ttfa_vals = [r.post_speech_to_first_audio_s for r in runs if r.post_speech_to_first_audio_s is not None]
    if ttfa_vals:
        summarize("Dứt câu -> Bắt đầu phát tiếng (TTFA)", ttfa_vals)
    summarize("Toàn chu trình (t0 -> tts stop)", [r.t_tts_stop_recv_s for r in runs])


async def run_benchmark(wav_path: str, runs: int, realtime: bool, json_out: str | None) -> None:
    pcm_16k, wav_dur = load_pcm16_16k(wav_path)

    port = find_free_port()
    fastapi_app = create_app()
    config = uvicorn.Config(
        fastapi_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        ws="websockets-sansio",
    )
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)

    ws_url = f"ws://127.0.0.1:{port}/datalogger-host/v1/"
    http_url = f"http://127.0.0.1:{port}"
    all_runs: list[RunMetrics] = []

    try:
        with instrument_server_pipeline() as (stats, reset_stats):
            for idx in range(1, runs + 1):
                metrics = await benchmark_single_run(
                    run_idx=idx,
                    wav_path=wav_path,
                    pcm_16k=pcm_16k,
                    wav_duration_s=wav_dur,
                    ws_url=ws_url,
                    http_url=http_url,
                    stats=stats,
                    reset_stats=reset_stats,
                    realtime=realtime,
                )
                all_runs.append(metrics)
                print_run_report(metrics)

        print_summary(all_runs)
        if json_out:
            payload = [
                {
                    **asdict(r),
                    "vad_tail_wait_s": r.vad_tail_wait_s,
                    "post_vad_to_first_audio_s": r.post_vad_to_first_audio_s,
                    "post_speech_to_first_audio_s": r.post_speech_to_first_audio_s,
                    "post_speech_to_text_s": r.post_speech_to_text_s,
                }
                for r in all_runs
            ]
            with open(json_out, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print(f"\nĐã lưu kết quả JSON vào: {json_out}")
    finally:
        server.should_exit = True
        await server_task


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Voice Pipeline Latency (ESP32 -> VAD -> STT -> LLM -> TTS)")
    parser.add_argument("wav", nargs="?", default="data/recorded.wav", help="Path to question WAV file")
    parser.add_argument("--runs", type=int, default=1, help="Number of benchmark iterations (default: 1)")
    parser.add_argument("--fast", action="store_true", help="Send audio frames without 60ms real-time pacing")
    parser.add_argument("--json", default=None, help="Optional output path to save raw JSON metrics")
    args = parser.parse_args()

    asyncio.run(run_benchmark(args.wav, runs=args.runs, realtime=not args.fast, json_out=args.json))


if __name__ == "__main__":
    main()
